import copy
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core.logger import get_logger
from core.png_io import (
    extract_workflow_from_png,
    find_local_workflow_dir,
    is_comfy_png,
    load_workflow_data,
)
from core.prompt_transform import (
    EXTRA_CLOTHING_OPTIONS,
    EXTRA_CLOTHING_SET,
    detect_bra_color,
    extract_candidate_traits,
    extract_pose_signature,
    split_tags,
    strip_tag_weight,
    transform_prompt,
)

logger = get_logger("ComfyBatchEditor.Processor")

KNOWN_WIDGET_SCHEMAS: Dict[str, List[str]] = {
    "LoraLoaderModelOnly": ["lora_name", "strength_model"],
    "LoraLoader": ["lora_name", "strength_model", "strength_clip"],
    "UNETLoader": ["unet_name", "weight_dtype"],
    "CLIPLoader": ["clip_name", "type", "device"],
    "VAELoader": ["vae_name"],
    "CLIPTextEncode": ["text"],
    "KSampler": ["seed", "control_after_generate", "steps", "cfg", "sampler_name", "scheduler", "denoise"],
    "EmptyLatentImage": ["width", "height", "batch_size"],
    "ResolutionSelector": ["aspect_ratio", "megapixels", "multiple"],
    "SaveImage": ["filename_prefix"],
}

_SINGLE_INSTANCE_NODE_TYPES = {
    "UNETLoader",
    "CLIPLoader",
    "VAELoader",
    "KSampler",
    "EmptyLatentImage",
    "ResolutionSelector",
    "SaveImage",
}


@dataclass
class LoraSlotInfo:
    node_id: int
    lora_name: str
    strength: float
    is_character: bool = False


@dataclass
class EditableNodeInfo:
    node_id: int
    node_type: str
    title: str
    widgets: Dict[str, Any] = field(default_factory=dict)
    is_positive_prompt: bool = False
    is_character_lora: bool = False


@dataclass
class NodeOverride:
    node_id: int
    node_type: str
    widget_updates: Dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkflowInfo:
    path: Path
    filename: str
    positive_prompt: str
    positive_node_id: Optional[int]
    lora_name: str
    lora_strength: float
    lora_node_id: Optional[int]
    has_bra: bool
    has_underwear: bool
    bra_color: str  # "black", "white", "nude", "unknown"
    current_extra_clothing: List[str] = field(default_factory=list)
    lora_slots: List[LoraSlotInfo] = field(default_factory=list)
    source_type: str = "json"  # "json" or "png"
    output_filename: str = ""
    parse_error: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.output_filename:
            self.output_filename = Path(self.filename).with_suffix(".json").name


@dataclass
class ScanSummary:
    workflows: List[WorkflowInfo]
    detected_traits: str
    detected_lora: str
    detected_lora_strength: float
    detected_bra_color: str
    detected_lora_slots: List[LoraSlotInfo] = field(default_factory=list)
    detected_nodes: List[EditableNodeInfo] = field(default_factory=list)
    source_kind: str = "json"  # "json" or "png"
    errors: List[str] = field(default_factory=list)


@dataclass
class BatchOptions:
    old_traits: str
    new_traits: str
    old_lora: str
    new_lora: str
    lora_strength: Optional[float] = None
    lora_strength_overrides: Dict[int, float] = field(default_factory=dict)
    node_overrides: List[NodeOverride] = field(default_factory=list)
    clothing_color: str = "keep"  # "keep", "black", "white", "nude"
    extra_clothing: str = "keep"  # "keep", "none", or one of EXTRA_CLOTHING_OPTIONS
    expression: str = "keep"  # "keep", "happy", "shy"
    add_bare_shoulders: bool = False
    clothing_weight: Optional[float] = None
    excluded_extra_filenames: Set[str] = field(default_factory=set)
    output_mode: str = "new_folder"  # "new_folder" or "overwrite"
    output_dir: Optional[Path] = None
    create_backup: bool = True


@dataclass
class WorkflowDiff:
    filename: str
    old_prompt: str
    new_prompt: str
    old_lora: str
    new_lora: str
    old_strength: float
    new_strength: float
    excluded_extra: bool
    prompt_changed: bool
    lora_changed: bool
    lora_strength_changes: List[Tuple[int, str, float, float]] = field(default_factory=list)
    node_changes: List[str] = field(default_factory=list)


@dataclass
class BatchResult:
    total_files: int
    updated_files: int
    excluded_extra_count: int
    skipped_errors: List[str] = field(default_factory=list)
    output_paths: List[Path] = field(default_factory=list)


@dataclass
class OutfitPackResult:
    base_output_dir: Path
    folder_results: Dict[str, BatchResult] = field(default_factory=dict)


def _find_positive_prompt_node(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        return None

    for node in nodes:
        if node.get("type") == "CLIPTextEncode":
            if "positive" in str(node.get("title") or "").lower():
                return node

    for node in nodes:
        if node.get("id") == 11 and node.get("type") == "CLIPTextEncode":
            return node

    for node in nodes:
        if node.get("type") == "CLIPTextEncode":
            if "negative" not in str(node.get("title") or "").lower():
                return node

    return None


def _get_prompt_text(node: Dict[str, Any]) -> str:
    named = node.get("widgets_values_named")
    if isinstance(named, dict) and "text" in named:
        return str(named["text"])
    vals = node.get("widgets_values")
    if isinstance(vals, list) and vals:
        return str(vals[0])
    return ""


def _get_lora_info(node: Dict[str, Any]) -> Tuple[str, float]:
    named = node.get("widgets_values_named")
    vals = node.get("widgets_values") or []
    name = ""
    if isinstance(named, dict) and "lora_name" in named:
        name = str(named["lora_name"])
        raw_strength = named.get("strength_model", vals[1] if len(vals) >= 2 else 1.0)
    elif isinstance(vals, list) and vals:
        name = str(vals[0])
        raw_strength = vals[1] if len(vals) >= 2 else 1.0
    else:
        raw_strength = 1.0

    try:
        strength = float(raw_strength)
    except (TypeError, ValueError):
        strength = 1.0
    return name, strength


def _find_character_lora_node(
    data: Dict[str, Any], target_lora_name: str = ""
) -> Optional[Dict[str, Any]]:
    nodes = data.get("nodes")
    if not isinstance(nodes, list):
        return None

    lora_nodes = [n for n in nodes if n.get("type") in {"LoraLoaderModelOnly", "LoraLoader"}]
    if not lora_nodes:
        return None

    if target_lora_name:
        target_lower = target_lora_name.strip().lower()
        for node in lora_nodes:
            name, _ = _get_lora_info(node)
            if name.strip().lower() == target_lower:
                return node

    for node in lora_nodes:
        if node.get("id") == 63:
            return node

    for node in lora_nodes:
        name, _ = _get_lora_info(node)
        if "character_" in name.lower():
            return node

    return lora_nodes[-1]


def _extract_node_widgets(node: Dict[str, Any]) -> Dict[str, Any]:
    named = node.get("widgets_values_named")
    if isinstance(named, dict) and named:
        return dict(named)
    vals = node.get("widgets_values")
    if not isinstance(vals, list) or not vals:
        return {}
    schema = KNOWN_WIDGET_SCHEMAS.get(str(node.get("type", "")))
    if schema:
        return {schema[i]: vals[i] for i in range(min(len(schema), len(vals)))}
    return {f"arg_{i}": v for i, v in enumerate(vals)}


def extract_editable_nodes(data: Dict[str, Any]) -> List[EditableNodeInfo]:
    pos_node = _find_positive_prompt_node(data)
    pos_id = pos_node.get("id") if pos_node else None
    char_lora = _find_character_lora_node(data)
    char_lora_id = char_lora.get("id") if char_lora else None

    result: List[EditableNodeInfo] = []
    for node in data.get("nodes", []):
        nid = node.get("id")
        ntype = str(node.get("type") or "")
        if nid is None or not ntype:
            continue
        widgets = _extract_node_widgets(node)
        if not widgets:
            continue
        result.append(
            EditableNodeInfo(
                node_id=int(nid),
                node_type=ntype,
                title=str(node.get("title") or ntype),
                widgets=widgets,
                is_positive_prompt=(nid == pos_id),
                is_character_lora=(nid == char_lora_id),
            )
        )

    def _sort_key(n: EditableNodeInfo) -> Tuple[int, int]:
        if n.node_type in ("LoraLoaderModelOnly", "LoraLoader"):
            return (0, n.node_id)
        if n.node_type in ("UNETLoader", "CLIPLoader", "VAELoader"):
            return (1, n.node_id)
        if n.node_type == "CLIPTextEncode" and not n.is_positive_prompt:
            return (2, n.node_id)
        if n.node_type == "KSampler":
            return (3, n.node_id)
        if n.is_positive_prompt:
            return (5, n.node_id)
        return (4, n.node_id)

    result.sort(key=_sort_key)
    return result


def load_template_nodes(template_path: Path) -> List[EditableNodeInfo]:
    return extract_editable_nodes(load_workflow_data(template_path))


def scan_workflows_folder(folder: Path) -> ScanSummary:
    logger.info("Scanning workflow folder: %s", folder)
    workflows: List[WorkflowInfo] = []
    errors: List[str] = []

    if not folder.exists() or not folder.is_dir():
        msg = f"資料夾不存在: {folder}"
        logger.error(msg)
        return ScanSummary(
            workflows=[],
            detected_traits="",
            detected_lora="",
            detected_lora_strength=1.0,
            detected_bra_color="unknown",
            errors=[msg],
        )

    json_files = sorted(p for p in folder.glob("*.json") if p.name.lower() != "config.json")
    png_files = sorted(folder.glob("*.png"))
    source_kind = "json"
    target_files = json_files
    if json_files and png_files:
        logger.info(
            "Folder contains both %d .json and %d .png files; prioritizing .json files.",
            len(json_files),
            len(png_files),
        )
    elif not json_files and png_files:
        source_kind = "png"
        target_files = png_files

    logger.info("Found %d %s files in %s", len(target_files), source_kind, folder)

    for file_path in target_files:
        try:
            data = load_workflow_data(file_path)
            pos_node = _find_positive_prompt_node(data)
            pos_prompt = _get_prompt_text(pos_node) if pos_node else ""
            pos_id = pos_node.get("id") if pos_node else None

            lora_node = _find_character_lora_node(data)
            lora_name, lora_strength = _get_lora_info(lora_node) if lora_node else ("", 1.0)
            lora_id = lora_node.get("id") if lora_node else None

            lora_slots: List[LoraSlotInfo] = []
            for n in data.get("nodes", []):
                if n.get("type") in {"LoraLoaderModelOnly", "LoraLoader"} and n.get("id") is not None:
                    sname, sstrength = _get_lora_info(n)
                    lora_slots.append(
                        LoraSlotInfo(
                            node_id=int(n["id"]),
                            lora_name=sname,
                            strength=sstrength,
                            is_character=(n.get("id") == lora_id),
                        )
                    )

            tags = split_tags(pos_prompt)
            has_bra, has_underwear, bra_color = detect_bra_color(tags)
            extra_found = [strip_tag_weight(t) for t in tags if strip_tag_weight(t).lower() in EXTRA_CLOTHING_SET]

            workflows.append(
                WorkflowInfo(
                    path=file_path,
                    filename=file_path.name,
                    positive_prompt=pos_prompt,
                    positive_node_id=pos_id,
                    lora_name=lora_name,
                    lora_strength=lora_strength,
                    lora_node_id=lora_id,
                    has_bra=has_bra,
                    has_underwear=has_underwear,
                    bra_color=bra_color,
                    current_extra_clothing=extra_found,
                    lora_slots=lora_slots,
                    source_type=source_kind,
                )
            )
        except Exception as exc:
            err = f"{file_path.name}: {exc}"
            logger.exception("Failed to parse workflow %s", file_path)
            errors.append(err)
            workflows.append(
                WorkflowInfo(
                    path=file_path,
                    filename=file_path.name,
                    positive_prompt="",
                    positive_node_id=None,
                    lora_name="",
                    lora_strength=1.0,
                    lora_node_id=None,
                    has_bra=False,
                    has_underwear=False,
                    bra_color="unknown",
                    source_type=source_kind,
                    parse_error=str(exc),
                )
            )

    valid = [w for w in workflows if not w.parse_error]
    detected_traits = ""
    detected_lora = ""
    detected_strength = 1.0
    detected_bra_color = "unknown"
    detected_lora_slots: List[LoraSlotInfo] = []
    detected_nodes: List[EditableNodeInfo] = []

    if valid:
        trait_counts: Dict[str, int] = {}
        lora_counts: Dict[str, int] = {}
        color_counts: Dict[str, int] = {}
        slot_order: List[int] = []
        slot_map: Dict[int, LoraSlotInfo] = {}

        for w in valid:
            cand = extract_candidate_traits(w.positive_prompt)
            if cand:
                trait_counts[cand] = trait_counts.get(cand, 0) + 1
            if w.lora_name:
                lora_counts[w.lora_name] = lora_counts.get(w.lora_name, 0) + 1
            if w.bra_color != "unknown":
                color_counts[w.bra_color] = color_counts.get(w.bra_color, 0) + 1
            for slot in w.lora_slots:
                if slot.node_id not in slot_map:
                    slot_order.append(slot.node_id)
                    slot_map[slot.node_id] = LoraSlotInfo(
                        node_id=slot.node_id,
                        lora_name=slot.lora_name,
                        strength=slot.strength,
                        is_character=slot.is_character,
                    )
                elif slot.is_character:
                    slot_map[slot.node_id].is_character = True

        detected_lora_slots = [slot_map[nid] for nid in slot_order]
        if trait_counts:
            detected_traits = max(trait_counts, key=lambda k: trait_counts[k])
        if lora_counts:
            detected_lora = max(lora_counts, key=lambda k: lora_counts[k])
            for w in valid:
                if w.lora_name == detected_lora:
                    detected_strength = w.lora_strength
                    break
        if color_counts:
            detected_bra_color = max(color_counts, key=lambda k: color_counts[k])

        try:
            detected_nodes = extract_editable_nodes(load_workflow_data(valid[0].path))
        except Exception as exc:
            logger.warning("Failed to extract editable nodes from %s: %s", valid[0].filename, exc)

    logger.info(
        "Scan complete (%s): %d valid, %d errors | detected_lora=%s | detected_bra_color=%s | nodes=%d",
        source_kind,
        len(valid),
        len(errors),
        detected_lora,
        detected_bra_color,
        len(detected_nodes),
    )
    return ScanSummary(
        workflows=workflows,
        detected_traits=detected_traits,
        detected_lora=detected_lora,
        detected_lora_strength=detected_strength,
        detected_bra_color=detected_bra_color,
        detected_lora_slots=detected_lora_slots,
        detected_nodes=detected_nodes,
        source_kind=source_kind,
        errors=errors,
    )


def match_filenames_from_reference(
    workflows: List[WorkflowInfo], ref_folder: Path
) -> Tuple[int, int]:
    """Match loaded workflows against a reference .json folder by pose tags and update output_filename."""
    ref_summary = scan_workflows_folder(ref_folder)
    ref_entries: List[Tuple[str, str, Set[str]]] = []
    sig_to_names: Dict[str, List[str]] = {}
    for rw in ref_summary.workflows:
        if rw.parse_error or not rw.positive_prompt:
            continue
        sig = extract_pose_signature(rw.positive_prompt)
        if sig:
            sig_to_names.setdefault(sig, []).append(rw.output_filename)
            ref_entries.append((rw.output_filename, sig, set(sig.split(","))))

    matched = 0
    used_names: Set[str] = set()
    unmatched: List[WorkflowInfo] = []

    # Pass 1: exact pose signature match
    for wf in workflows:
        if wf.parse_error or not wf.positive_prompt:
            continue
        sig = extract_pose_signature(wf.positive_prompt)
        candidates = sig_to_names.get(sig)
        if candidates:
            name = candidates.pop(0)
            wf.output_filename = name
            used_names.add(name)
            matched += 1
        else:
            unmatched.append(wf)

    # Pass 2: Jaccard tag-set similarity fallback for slightly edited poses
    for wf in unmatched:
        wf_set = set(extract_pose_signature(wf.positive_prompt).split(","))
        best_score = 0.0
        best_name: Optional[str] = None
        for rname, _, rset in ref_entries:
            if not wf_set or not rset:
                continue
            inter = len(wf_set & rset)
            union = len(wf_set | rset)
            score = inter / union if union else 0.0
            # Slight preference for unused reference names
            adj_score = score + (0.01 if rname not in used_names else 0.0)
            if score >= 0.55 and adj_score > best_score:
                best_score = adj_score
                best_name = rname
        if best_name is not None:
            wf.output_filename = best_name
            used_names.add(best_name)
            matched += 1

    logger.info(
        "Matched %d / %d workflows against reference folder %s",
        matched,
        len(workflows),
        ref_folder,
    )
    return matched, len(workflows)


def apply_to_workflow_data(
    data: Dict[str, Any],
    filename: str,
    options: BatchOptions,
) -> Tuple[Dict[str, Any], WorkflowDiff]:
    new_data = copy.deepcopy(data)
    exclude_extra = filename in options.excluded_extra_filenames

    node_changes: List[str] = []
    if options.node_overrides:
        nodes = new_data.get("nodes", [])
        nodes_by_id = {int(n["id"]): n for n in nodes if n.get("id") is not None}
        nodes_by_type: Dict[str, List[Dict[str, Any]]] = {}
        for n in nodes:
            t = str(n.get("type") or "")
            if t:
                nodes_by_type.setdefault(t, []).append(n)

        for ov in options.node_overrides:
            target = nodes_by_id.get(ov.node_id)
            if target is None or str(target.get("type") or "") != ov.node_type:
                # Fallback: single-instance node types can match by type even if ID changed
                if ov.node_type in _SINGLE_INSTANCE_NODE_TYPES:
                    cands = nodes_by_type.get(ov.node_type, [])
                    target = cands[0] if len(cands) == 1 else None
                else:
                    target = None
            if target is None:
                continue

            named = target.get("widgets_values_named")
            vals = target.get("widgets_values")
            schema = (
                list(named.keys())
                if isinstance(named, dict) and named
                else KNOWN_WIDGET_SCHEMAS.get(ov.node_type, [])
            )
            changed_keys: List[str] = []
            for key, new_val in ov.widget_updates.items():
                old_val = None
                if isinstance(named, dict) and key in named:
                    old_val = named[key]
                    named[key] = new_val
                if isinstance(vals, list):
                    idx = None
                    if key in schema:
                        idx = schema.index(key)
                    elif key.startswith("arg_") and key[4:].isdigit():
                        idx = int(key[4:])
                    if idx is not None and 0 <= idx < len(vals):
                        if old_val is None:
                            old_val = vals[idx]
                        vals[idx] = new_val
                if old_val != new_val:
                    changed_keys.append(f"{key}: {old_val} → {new_val}")
            if changed_keys:
                node_changes.append(
                    f"Node #{target.get('id')} ({ov.node_type}): " + ", ".join(changed_keys)
                )

    pos_node = _find_positive_prompt_node(new_data)
    old_prompt = ""
    new_prompt = ""
    if pos_node:
        old_prompt = _get_prompt_text(pos_node)
        new_prompt = transform_prompt(
            old_prompt,
            old_traits=options.old_traits,
            new_traits=options.new_traits,
            clothing_color=options.clothing_color,
            extra_clothing=options.extra_clothing,
            exclude_extra=exclude_extra,
            expression=options.expression,
            add_bare_shoulders=options.add_bare_shoulders,
            clothing_weight=options.clothing_weight,
        )
        if isinstance(pos_node.get("widgets_values"), list) and pos_node["widgets_values"]:
            pos_node["widgets_values"][0] = new_prompt
        if isinstance(pos_node.get("widgets_values_named"), dict):
            pos_node["widgets_values_named"]["text"] = new_prompt

    lora_node = _find_character_lora_node(new_data, options.old_lora)
    old_lora = ""
    new_lora = ""
    old_strength = 1.0
    new_strength = 1.0
    if lora_node:
        old_lora, old_strength = _get_lora_info(lora_node)
        new_lora = options.new_lora.strip() if options.new_lora.strip() else old_lora

        if isinstance(lora_node.get("widgets_values"), list) and lora_node["widgets_values"]:
            lora_node["widgets_values"][0] = new_lora
        if isinstance(lora_node.get("widgets_values_named"), dict):
            lora_node["widgets_values_named"]["lora_name"] = new_lora
        new_strength = old_strength

    effective_overrides: Dict[int, float] = dict(options.lora_strength_overrides)
    if options.lora_strength is not None and lora_node and lora_node.get("id") is not None:
        effective_overrides.setdefault(int(lora_node["id"]), float(options.lora_strength))

    lora_strength_changes: List[Tuple[int, str, float, float]] = []
    for node in new_data.get("nodes", []):
        if node.get("type") not in {"LoraLoaderModelOnly", "LoraLoader"} or node.get("id") is None:
            continue
        nid = int(node["id"])
        cur_name, cur_strength = _get_lora_info(node)
        if nid in effective_overrides:
            target_s = float(effective_overrides[nid])
            clean_s = int(target_s) if target_s.is_integer() else target_s

            if isinstance(node.get("widgets_values"), list):
                vals = node["widgets_values"]
                if len(vals) >= 2:
                    vals[1] = clean_s
                if node.get("type") == "LoraLoader" and len(vals) >= 3:
                    vals[2] = clean_s

            if isinstance(node.get("widgets_values_named"), dict):
                named = node["widgets_values_named"]
                if "strength_model" in named:
                    named["strength_model"] = clean_s
                if "strength_clip" in named:
                    named["strength_clip"] = clean_s

            if lora_node is not None and nid == lora_node.get("id"):
                new_strength = target_s
            if cur_strength != target_s:
                lora_strength_changes.append((nid, cur_name, cur_strength, target_s))

    diff = WorkflowDiff(
        filename=filename,
        old_prompt=old_prompt,
        new_prompt=new_prompt,
        old_lora=old_lora,
        new_lora=new_lora,
        old_strength=old_strength,
        new_strength=new_strength,
        excluded_extra=exclude_extra,
        prompt_changed=(old_prompt != new_prompt),
        lora_changed=(old_lora != new_lora or bool(lora_strength_changes)),
        lora_strength_changes=lora_strength_changes,
        node_changes=node_changes,
    )
    return new_data, diff


def preview_workflow(file_path: Path, options: BatchOptions) -> WorkflowDiff:
    data = load_workflow_data(file_path)
    _, diff = apply_to_workflow_data(data, file_path.name, options)
    return diff


def export_workflows_from_images(workflows: List[WorkflowInfo], output_dir: Path) -> BatchResult:
    """Export raw embedded workflow JSONs from PNG images without modifying them."""
    output_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Exporting raw workflows from %d items to %s", len(workflows), output_dir)

    exported = 0
    errors: List[str] = []
    output_paths: List[Path] = []
    for wf in workflows:
        if wf.parse_error:
            errors.append(f"{wf.filename}: {wf.parse_error}")
            continue
        try:
            data = load_workflow_data(wf.path)
            out_path = output_dir / wf.output_filename
            out_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            output_paths.append(out_path)
            exported += 1
        except Exception as exc:
            logger.exception("Failed to export %s", wf.filename)
            errors.append(f"{wf.filename}: {exc}")

    return BatchResult(
        total_files=len(workflows),
        updated_files=exported,
        excluded_extra_count=0,
        skipped_errors=errors,
        output_paths=output_paths,
    )


def execute_batch(workflows: List[WorkflowInfo], options: BatchOptions) -> BatchResult:
    logger.info(
        "Starting batch update: %d workflows | mode=%s | clothing_color=%s | extra=%s | excluded=%d",
        len(workflows),
        options.output_mode,
        options.clothing_color,
        options.extra_clothing,
        len(options.excluded_extra_filenames),
    )

    if options.output_mode == "new_folder":
        if options.output_dir is None:
            raise ValueError("選擇另存新資料夾時必須指定輸出路徑")
        options.output_dir.mkdir(parents=True, exist_ok=True)
        logger.info("Output directory: %s", options.output_dir)

    updated = 0
    excluded_count = 0
    errors: List[str] = []
    output_paths: List[Path] = []

    for wf in workflows:
        if wf.parse_error:
            errors.append(f"{wf.filename}: 原始檔案解析失敗 ({wf.parse_error})")
            continue

        try:
            data = load_workflow_data(wf.path)
            new_data, diff = apply_to_workflow_data(data, wf.filename, options)

            if diff.excluded_extra:
                excluded_count += 1

            out_name = wf.output_filename or Path(wf.filename).with_suffix(".json").name
            if options.output_mode == "new_folder":
                assert options.output_dir is not None
                out_path = options.output_dir / out_name
            else:
                if wf.source_type == "png":
                    out_path = wf.path.with_name(out_name)
                else:
                    out_path = wf.path
                    if options.create_backup:
                        backup_dir = wf.path.parent / "_backup"
                        backup_dir.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(wf.path, backup_dir / wf.filename)

            out_path.write_text(
                json.dumps(new_data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            output_paths.append(out_path)
            updated += 1
            logger.info(
                "Updated %s | excluded_extra=%s | lora=%s->%s | prompt_changed=%s",
                out_path.name,
                diff.excluded_extra,
                diff.old_lora,
                diff.new_lora,
                diff.prompt_changed,
            )
        except Exception as exc:
            err = f"{wf.filename}: {exc}"
            logger.exception("Failed to update %s", wf.filename)
            errors.append(err)

    logger.info(
        "Batch complete: updated=%d/%d | excluded_extra=%d | errors=%d",
        updated,
        len(workflows),
        excluded_count,
        len(errors),
    )
    return BatchResult(
        total_files=len(workflows),
        updated_files=updated,
        excluded_extra_count=excluded_count,
        skipped_errors=errors,
        output_paths=output_paths,
    )


def execute_outfit_pack(
    workflows: List[WorkflowInfo],
    base_options: BatchOptions,
    base_output_dir: Path,
    bra_color: str = "black",
    extra_color: str = "black",
) -> OutfitPackResult:
    """Generate 6 outfit-state folders: bra, nude, bra and thighhigh, nude and thighhigh, bra and pantyhose, nude and pantyhose."""
    resolved_bra = bra_color if bra_color in ("black", "white") else "black"
    resolved_extra = extra_color if extra_color in ("black", "white") else "black"

    presets = [
        ("bra", resolved_bra, "none"),
        ("nude", "nude", "none"),
        ("bra and thighhigh", resolved_bra, f"{resolved_extra} thighhighs"),
        ("nude and thighhigh", "nude", f"{resolved_extra} thighhighs"),
        ("bra and pantyhose", resolved_bra, f"{resolved_extra} pantyhose"),
        ("nude and pantyhose", "nude", f"{resolved_extra} pantyhose"),
    ]

    logger.info(
        "Starting 6-outfit pack export to %s | bra_color=%s | extra_color=%s",
        base_output_dir,
        resolved_bra,
        resolved_extra,
    )
    folder_results: Dict[str, BatchResult] = {}
    for folder_name, c_color, e_cloth in presets:
        sub_dir = base_output_dir / folder_name
        sub_opts = copy.deepcopy(base_options)
        sub_opts.clothing_color = c_color
        sub_opts.extra_clothing = e_cloth
        sub_opts.output_mode = "new_folder"
        sub_opts.output_dir = sub_dir
        folder_results[folder_name] = execute_batch(workflows, sub_opts)

    return OutfitPackResult(
        base_output_dir=base_output_dir,
        folder_results=folder_results,
    )
