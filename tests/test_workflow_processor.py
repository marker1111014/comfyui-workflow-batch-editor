import json
import zipfile
from pathlib import Path

import pytest

from core.workflow_processor import (
    BatchOptions,
    NodeOverride,
    execute_batch,
    execute_outfit_pack,
    export_workflows_from_images,
    find_local_workflow_dir,
    load_template_nodes,
    match_filenames_from_reference,
    scan_workflows_folder,
)

ZIP_PATH = Path(
    "/home/antigravity/upload/7cbb93a0-6e31-4ea7-bf94-2d33e770be95/新增資料夾_(2).zip"
)


@pytest.fixture
def real_workflows_dir(tmp_path: Path) -> Path:
    assert ZIP_PATH.exists(), f"Missing test zip: {ZIP_PATH}"
    out = tmp_path / "workflows"
    out.mkdir()
    with zipfile.ZipFile(ZIP_PATH, "r") as z:
        for info in z.infolist():
            if info.filename.endswith(".json"):
                fname = Path(info.filename).name
                (out / fname).write_bytes(z.read(info.filename))
    return out


def test_scan_42_real_workflows(real_workflows_dir: Path) -> None:
    summary = scan_workflows_folder(real_workflows_dir)
    assert len(summary.workflows) == 42
    assert summary.errors == []
    assert (
        summary.detected_traits
        == "Jeanne Alter, 1girl, solo, long hair, very long hair, white hair, ahoge, yellow eyes, large breasts"
    )
    assert summary.detected_lora == "character_Jeanne_Alter_lora.safetensors"
    assert summary.detected_lora_strength == 1.0
    assert summary.detected_bra_color == "black"

    underwear_files = sorted(w.filename for w in summary.workflows if w.has_underwear)
    assert underwear_files == [
        "02back.json",
        "03butt.json",
        "04butt_grab.json",
        "05buttjob.json",
        "06buttjob_2.json",
    ]


def test_batch_update_and_sequential_reedit(
    real_workflows_dir: Path, tmp_path: Path
) -> None:
    summary = scan_workflows_folder(real_workflows_dir)
    out_dir = tmp_path / "saber_out"
    excluded = {"01bra_lace.json", "14blowjob_side.json"}

    new_traits = "Artoria Pendragon, 1girl, solo, blonde hair, ahoge, green eyes, medium breasts"
    opts = BatchOptions(
        old_traits=summary.detected_traits,
        new_traits=new_traits,
        old_lora=summary.detected_lora,
        new_lora="character_Saber_lora.safetensors",
        lora_strength=0.85,
        clothing_color="white",
        extra_clothing="black thighhighs",
        excluded_extra_filenames=excluded,
        output_mode="new_folder",
        output_dir=out_dir,
    )

    res = execute_batch(summary.workflows, opts)
    assert res.total_files == 42
    assert res.updated_files == 42
    assert res.excluded_extra_count == 2
    assert res.skipped_errors == []

    # Verify all 42 filenames preserved
    out_files = sorted(p.name for p in out_dir.glob("*.json"))
    orig_files = sorted(p.name for p in real_workflows_dir.glob("*.json"))
    assert out_files == orig_files

    # Check excluded file: traits, lora, white lace bra updated, NO black thighhighs
    d01 = json.loads((out_dir / "01bra_lace.json").read_text(encoding="utf-8"))
    pos01 = [n for n in d01["nodes"] if n["id"] == 11][0]["widgets_values"][0]
    assert pos01.startswith(new_traits)
    assert "white lace bra" in pos01
    assert "black lace bra" not in pos01
    assert "black thighhighs" not in pos01
    assert "lace underwear" not in pos01

    # Check non-excluded file with underwear: 02back.json
    d02 = json.loads((out_dir / "02back.json").read_text(encoding="utf-8"))
    node11_02 = [n for n in d02["nodes"] if n["id"] == 11][0]
    pos02 = node11_02["widgets_values"][0]
    assert pos02.startswith(f"{new_traits}, black thighhighs, white lace bra")
    assert "white lace underwear" in pos02
    assert "black lace underwear" not in pos02
    assert node11_02["widgets_values_named"]["text"] == pos02

    # Verify LoRA node 63 updated (both widgets_values and widgets_values_named), other LoRAs untouched
    lora_nodes_02 = {n["id"]: n for n in d02["nodes"] if n["type"] == "LoraLoaderModelOnly"}
    assert lora_nodes_02[63]["widgets_values"] == ["character_Saber_lora.safetensors", 0.85]
    assert lora_nodes_02[63]["widgets_values_named"] == {
        "lora_name": "character_Saber_lora.safetensors",
        "strength_model": 0.85,
    }
    assert lora_nodes_02[59]["widgets_values"] == ["Z3ZZ4-000036.safetensors", 0.8]
    assert lora_nodes_02[61]["widgets_values"] == ["Dark_Slider_Anima.safetensors", -1.5]
    assert lora_nodes_02[62]["widgets_values"] == ["anima-base-1-light-concepts-v31.safetensors", 1]

    # Sequential 2nd edit: rescan out_dir, switch extra to white pantyhose & color to black
    summary2 = scan_workflows_folder(out_dir)
    assert summary2.detected_traits == new_traits
    assert summary2.detected_lora == "character_Saber_lora.safetensors"

    opts2 = BatchOptions(
        old_traits=summary2.detected_traits,
        new_traits="Scathach, 1girl, solo, purple hair, red eyes, large breasts",
        old_lora=summary2.detected_lora,
        new_lora="character_Scathach_lora.safetensors",
        clothing_color="black",
        extra_clothing="white pantyhose",
        excluded_extra_filenames=excluded,
        output_mode="overwrite",
        create_backup=True,
    )
    res2 = execute_batch(summary2.workflows, opts2)
    assert res2.updated_files == 42
    assert (out_dir / "_backup" / "02back.json").exists()

    d02_after = json.loads((out_dir / "02back.json").read_text(encoding="utf-8"))
    pos02_after = [n for n in d02_after["nodes"] if n["id"] == 11][0]["widgets_values"][0]
    assert "white pantyhose" in pos02_after
    assert "black thighhighs" not in pos02_after
    assert "black lace bra" in pos02_after
    assert "black lace underwear" in pos02_after


def test_multi_lora_strength_overrides(
    real_workflows_dir: Path, tmp_path: Path
) -> None:
    summary = scan_workflows_folder(real_workflows_dir)
    assert len(summary.detected_lora_slots) == 4
    slots_by_id = {s.node_id: s for s in summary.detected_lora_slots}
    assert slots_by_id[59].lora_name == "Z3ZZ4-000036.safetensors"
    assert slots_by_id[59].strength == 0.8
    assert slots_by_id[61].lora_name == "Dark_Slider_Anima.safetensors"
    assert slots_by_id[61].strength == -1.5
    assert slots_by_id[62].lora_name == "anima-base-1-light-concepts-v31.safetensors"
    assert slots_by_id[62].strength == 1.0
    assert slots_by_id[63].is_character is True

    out_dir = tmp_path / "lora_strengths_out"
    opts = BatchOptions(
        old_traits="",
        new_traits="",
        old_lora=summary.detected_lora,
        new_lora="",
        lora_strength_overrides={59: 0.65, 61: -1.0, 63: 0.9},
        output_mode="new_folder",
        output_dir=out_dir,
    )
    res = execute_batch(summary.workflows, opts)
    assert res.updated_files == 42

    d01 = json.loads((out_dir / "01bra_lace.json").read_text(encoding="utf-8"))
    loras = {n["id"]: n for n in d01["nodes"] if n["type"] == "LoraLoaderModelOnly"}
    assert loras[59]["widgets_values"] == ["Z3ZZ4-000036.safetensors", 0.65]
    assert loras[59]["widgets_values_named"]["strength_model"] == 0.65
    assert loras[61]["widgets_values"] == ["Dark_Slider_Anima.safetensors", -1]
    assert loras[61]["widgets_values_named"]["strength_model"] == -1
    # Node 62 was not overridden, should stay 1
    assert loras[62]["widgets_values"] == ["anima-base-1-light-concepts-v31.safetensors", 1]
    assert loras[63]["widgets_values"] == ["character_Jeanne_Alter_lora.safetensors", 0.9]
    assert loras[63]["widgets_values_named"]["strength_model"] == 0.9


def test_nude_clothing_option(
    real_workflows_dir: Path, tmp_path: Path
) -> None:
    summary = scan_workflows_folder(real_workflows_dir)
    out_dir = tmp_path / "nude_out"

    opts = BatchOptions(
        old_traits=summary.detected_traits,
        new_traits=summary.detected_traits,
        old_lora=summary.detected_lora,
        new_lora=summary.detected_lora,
        clothing_color="nude",
        extra_clothing="black thighhighs",
        excluded_extra_filenames={"01bra_lace.json"},
        output_mode="new_folder",
        output_dir=out_dir,
    )
    res = execute_batch(summary.workflows, opts)
    assert res.updated_files == 42

    # 01bra_lace.json: black lace bra -> nude, nipples, excluded from black thighhighs
    d01 = json.loads((out_dir / "01bra_lace.json").read_text(encoding="utf-8"))
    pos01 = [n for n in d01["nodes"] if n["id"] == 11][0]["widgets_values"][0]
    tags01 = [t.strip() for t in pos01.split(",")]
    assert "nude" in tags01
    assert tags01[tags01.index("nude") + 1] == "nipples"
    assert "black lace bra" not in tags01
    assert "black thighhighs" not in tags01

    # 02back.json: black lace bra -> nude, nipples, black lace underwear removed, black thighhighs before nude
    d02 = json.loads((out_dir / "02back.json").read_text(encoding="utf-8"))
    pos02 = [n for n in d02["nodes"] if n["id"] == 11][0]["widgets_values"][0]
    tags02 = [t.strip() for t in pos02.split(",")]
    assert "nude" in tags02
    assert tags02[tags02.index("nude") + 1] == "nipples"
    assert "black lace bra" not in tags02
    assert "black lace underwear" not in tags02
    assert tags02.index("black thighhighs") < tags02.index("nude")

    # 07kiss.json: must preserve 'nude bald faceless man' intact!
    d07 = json.loads((out_dir / "07kiss.json").read_text(encoding="utf-8"))
    pos07 = [n for n in d07["nodes"] if n["id"] == 11][0]["widgets_values"][0]
    tags07 = [t.strip() for t in pos07.split(",")]
    assert "nude" in tags07
    assert "nipples" in tags07
    assert "nude bald faceless man" in tags07

    # Re-scan nude folder: should detect bra_color='nude' and NOT include 'nude' in detected_traits
    summary_nude = scan_workflows_folder(out_dir)
    assert summary_nude.detected_bra_color == "nude"
    assert "nude" not in summary_nude.detected_traits.lower()

    # Round-trip back from nude -> white lace bra: must NOT touch 'nude bald faceless man' and must remove 'nipples'
    opts_back = BatchOptions(
        old_traits=summary_nude.detected_traits,
        new_traits=summary_nude.detected_traits,
        old_lora=summary_nude.detected_lora,
        new_lora=summary_nude.detected_lora,
        clothing_color="white",
        extra_clothing="none",
        excluded_extra_filenames=set(),
        output_mode="overwrite",
        create_backup=False,
    )
    execute_batch(summary_nude.workflows, opts_back)

    d07_back = json.loads((out_dir / "07kiss.json").read_text(encoding="utf-8"))
    pos07_back = [n for n in d07_back["nodes"] if n["id"] == 11][0]["widgets_values"][0]
    tags07_back = [t.strip() for t in pos07_back.split(",")]
    assert "white lace bra" in tags07_back
    assert "nude" not in tags07_back
    assert "nipples" not in tags07_back
    assert "nude bald faceless man" in tags07_back


def test_batch_node_overrides_from_template(
    real_workflows_dir: Path, tmp_path: Path
) -> None:
    tpl_path = Path(
        "/home/antigravity/upload/2b6180f6-f5df-41a6-a729-857a3bb4fe6c/01bra_lace.json"
    )
    if not tpl_path.exists():
        pytest.skip("Template file not present")

    summary = scan_workflows_folder(real_workflows_dir)
    tpl_nodes = {n.node_id: n for n in load_template_nodes(tpl_path)}

    overrides = []
    for base_node in summary.detected_nodes:
        if base_node.is_positive_prompt:
            continue
        tpl_node = tpl_nodes.get(base_node.node_id)
        if tpl_node:
            updates = {
                k: v for k, v in tpl_node.widgets.items() if k != "seed"
            }
            if updates != {k: v for k, v in base_node.widgets.items() if k != "seed"}:
                overrides.append(
                    NodeOverride(
                        node_id=base_node.node_id,
                        node_type=base_node.node_type,
                        widget_updates=updates,
                    )
                )

    assert len(overrides) >= 6  # Nodes 12, 19, 28, 44, 59, 61, 62

    out_dir = tmp_path / "template_synced"
    opts = BatchOptions(
        old_traits="",
        new_traits="",
        old_lora="",
        new_lora="",
        node_overrides=overrides,
        output_mode="new_folder",
        output_dir=out_dir,
    )
    res = execute_batch(summary.workflows, opts)
    assert res.updated_files == 42

    # Check 42aftersex.json got all template node updates while preserving its own positive prompt & seed
    d42_orig = json.loads((real_workflows_dir / "42aftersex.json").read_text(encoding="utf-8"))
    d42_new = json.loads((out_dir / "42aftersex.json").read_text(encoding="utf-8"))
    orig_nodes = {n["id"]: n for n in d42_orig["nodes"]}
    new_nodes = {n["id"]: n for n in d42_new["nodes"]}

    assert new_nodes[11]["widgets_values"][0] == orig_nodes[11]["widgets_values"][0]
    assert new_nodes[19]["widgets_values_named"]["seed"] == orig_nodes[19]["widgets_values_named"]["seed"]
    assert new_nodes[19]["widgets_values_named"]["steps"] == 15
    assert new_nodes[19]["widgets_values"][2] == 15
    assert new_nodes[28]["widgets_values_named"]["batch_size"] == 1
    assert new_nodes[44]["widgets_values_named"]["unet_name"] == "anima-base-v1.0.safetensors"
    assert new_nodes[59]["widgets_values_named"]["lora_name"] == "anima-turbo-lora-v0.2.safetensors"
    assert new_nodes[61]["widgets_values_named"]["lora_name"] == "cunny_funky_style_anima_v2-000003.safetensors"
    assert new_nodes[61]["widgets_values_named"]["strength_model"] == 0.5
    assert new_nodes[62]["widgets_values_named"]["lora_name"] == "Z3ZZ4-000036.safetensors"
    assert "artist name" in new_nodes[12]["widgets_values_named"]["text"]


def test_expression_switching_and_6_outfit_pack(tmp_path: Path) -> None:
    latest_zip = Path(
        "/home/antigravity/upload/1b618c8b-a655-440a-8ac5-f0e6ac2641c0/新增資料夾.zip"
    )
    if not latest_zip.exists():
        pytest.skip("Latest workflow zip not present")

    src_dir = tmp_path / "latest_src"
    src_dir.mkdir()
    with zipfile.ZipFile(latest_zip, "r") as z:
        for info in z.infolist():
            if info.filename.endswith(".json"):
                (src_dir / Path(info.filename).name).write_bytes(z.read(info.filename))

    summary = scan_workflows_folder(src_dir)
    assert len(summary.workflows) == 42

    pack_dir = tmp_path / "pack_out"
    excluded = {"01bra_lace.json", "14blowjob_side.json"}
    opts = BatchOptions(
        old_traits=summary.detected_traits,
        new_traits=summary.detected_traits,
        old_lora=summary.detected_lora,
        new_lora=summary.detected_lora,
        expression="happy",
        excluded_extra_filenames=excluded,
    )

    pack_res = execute_outfit_pack(
        summary.workflows,
        opts,
        pack_dir,
        bra_color="white",
        extra_color="black",
    )

    expected_folders = [
        "bra",
        "nude",
        "bra and thighhigh",
        "nude and thighhigh",
        "bra and pantyhose",
        "nude and pantyhose",
    ]
    assert list(pack_res.folder_results.keys()) == expected_folders
    for fname in expected_folders:
        assert pack_res.folder_results[fname].updated_files == 42
        assert len(list((pack_dir / fname).glob("*.json"))) == 42

    # Check 'bra': white lace bra, NO thighhighs, happy expression (silly, blush replaced)
    d_bra_02 = json.loads((pack_dir / "bra" / "02back.json").read_text(encoding="utf-8"))
    pos_bra_02 = [n for n in d_bra_02["nodes"] if n["id"] == 11][0]["widgets_values_named"]["text"]
    tags_bra_02 = [t.strip() for t in pos_bra_02.split(",")]
    assert "white lace bra" in tags_bra_02
    assert "white lace underwear" in tags_bra_02
    assert "happy" in tags_bra_02
    assert "silly" not in tags_bra_02
    assert "blush" not in tags_bra_02
    assert "black thighhighs" not in tags_bra_02

    # Check 'nude and pantyhose' on excluded 01bra_lace.json vs non-excluded 22missionary_2.json
    d_np_01 = json.loads((pack_dir / "nude and pantyhose" / "01bra_lace.json").read_text(encoding="utf-8"))
    pos_np_01 = [n for n in d_np_01["nodes"] if n["id"] == 11][0]["widgets_values_named"]["text"]
    tags_np_01 = [t.strip() for t in pos_np_01.split(",")]
    assert "nude" in tags_np_01
    assert "black pantyhose" not in tags_np_01
    assert "happy" in tags_np_01  # Expression still applied to excluded!

    d_np_22 = json.loads((pack_dir / "nude and pantyhose" / "22missionary_2.json").read_text(encoding="utf-8"))
    pos_np_22 = [n for n in d_np_22["nodes"] if n["id"] == 11][0]["widgets_values_named"]["text"]
    tags_np_22 = [t.strip() for t in pos_np_22.split(",")]
    assert "nude" in tags_np_22
    assert "black pantyhose" in tags_np_22
    assert "happy" in tags_np_22
    assert "ahegao" in tags_np_22  # Pose-specific tags preserved!

    # Round-trip expression: happy -> shy
    summary_happy = scan_workflows_folder(pack_dir / "nude")
    opts_shy = BatchOptions(
        old_traits="",
        new_traits="",
        old_lora="",
        new_lora="",
        expression="shy",
        output_mode="overwrite",
        create_backup=False,
    )
    execute_batch(summary_happy.workflows, opts_shy)
    d_nude_22 = json.loads((pack_dir / "nude" / "22missionary_2.json").read_text(encoding="utf-8"))
    pos_nude_22 = [n for n in d_nude_22["nodes"] if n["id"] == 11][0]["widgets_values_named"]["text"]
    tags_nude_22 = [t.strip() for t in pos_nude_22.split(",")]
    assert "shy" in tags_nude_22
    assert "happy" not in tags_nude_22


def test_png_folder_export_6_outfits_and_auto_scan(tmp_path: Path) -> None:
    png_zip = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/adced591-8f73-4609-a65f-aee62e841524/scratch/output_check/output.zip"
    )
    if not png_zip.exists():
        pytest.skip("output.zip not present")

    app_dir = tmp_path / "app_dir"
    (app_dir / "logs").mkdir(parents=True)
    img_dir = app_dir / "my_images"
    img_dir.mkdir(parents=True)

    with zipfile.ZipFile(png_zip, "r") as z:
        for info in z.infolist():
            if not info.is_dir() and info.filename.endswith(".png"):
                (img_dir / Path(info.filename).name).write_bytes(z.read(info.filename))

    # 1. Auto-scan app_dir should skip 'logs' and find 'my_images'
    detected = find_local_workflow_dir(app_dir)
    assert detected == img_dir

    # 2. Scan PNG folder directly as workflow folder
    summary = scan_workflows_folder(img_dir)
    assert summary.source_kind == "png"
    assert len(summary.workflows) == 31
    assert summary.errors == []
    assert summary.detected_lora == "pukeygoddess-femmesoule-anima-sibob.safetensors"

    # 3. Export raw JSONs from PNGs
    raw_json_dir = tmp_path / "exported_jsons"
    exp_res = export_workflows_from_images(summary.workflows, raw_json_dir)
    assert exp_res.updated_files == 31
    assert (raw_json_dir / "ComfyUI_00001_.json").exists()

    # 4. Run 6-outfit pack directly from the PNG folder
    pack_dir = tmp_path / "png_outfit_pack"
    opts = BatchOptions(
        old_traits=summary.detected_traits,
        new_traits=summary.detected_traits,
        old_lora=summary.detected_lora,
        new_lora=summary.detected_lora,
        expression="happy",
        excluded_extra_filenames={"ComfyUI_00001_.png"},
    )
    pack_res = execute_outfit_pack(
        summary.workflows,
        opts,
        pack_dir,
        bra_color="white",
        extra_color="black",
    )
    for folder_name, res in pack_res.folder_results.items():
        assert res.updated_files == 31
        assert (pack_dir / folder_name / "ComfyUI_00001_.json").exists()

    d_nude_01 = json.loads((pack_dir / "nude and pantyhose" / "ComfyUI_00001_.json").read_text(encoding="utf-8"))
    pos_01 = [n for n in d_nude_01["nodes"] if n["id"] == 11][0]["widgets_values_named"]["text"]
    tags_01 = [t.strip() for t in pos_01.split(",")]
    assert "nude" in tags_01
    assert "nipples" in tags_01
    assert "happy" in tags_01
    assert "black pantyhose" not in tags_01


def test_match_png_filenames_from_reference(tmp_path: Path) -> None:
    png_zip = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/adced591-8f73-4609-a65f-aee62e841524/scratch/output_check/output.zip"
    )
    ref_zip = Path(
        "/home/antigravity/upload/1b618c8b-a655-440a-8ac5-f0e6ac2641c0/新增資料夾.zip"
    )
    if not png_zip.exists() or not ref_zip.exists():
        pytest.skip("Required zip archives not present")

    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    with zipfile.ZipFile(png_zip, "r") as z:
        for info in z.infolist():
            if not info.is_dir() and info.filename.endswith(".png"):
                (img_dir / Path(info.filename).name).write_bytes(z.read(info.filename))

    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    with zipfile.ZipFile(ref_zip, "r") as z:
        for info in z.infolist():
            if info.filename.endswith(".json"):
                (ref_dir / Path(info.filename).name).write_bytes(z.read(info.filename))

    summary = scan_workflows_folder(img_dir)
    matched, total = match_filenames_from_reference(summary.workflows, ref_dir)
    assert total == 31
    assert matched == 31
    assert summary.workflows[0].output_filename == "01bra_lace.json"


def test_add_bare_shoulders_no_duplicate() -> None:
    from core.prompt_transform import transform_prompt

    src = "reze, black lace bra, bare neck, breasts focus, bare arms, silly, blush"
    once = transform_prompt(
        src,
        old_traits="",
        new_traits="",
        clothing_color="keep",
        extra_clothing="keep",
        exclude_extra=False,
        expression="keep",
        add_bare_shoulders=True,
    )
    tags_once = [t.strip() for t in once.split(",")]
    assert "bare shoulders" in tags_once
    assert tags_once[tags_once.index("bare neck") + 1] == "bare shoulders"

    # Re-running should not duplicate bare shoulders
    twice = transform_prompt(
        once,
        old_traits="",
        new_traits="",
        clothing_color="keep",
        extra_clothing="keep",
        exclude_extra=False,
        expression="keep",
        add_bare_shoulders=True,
    )
    assert twice == once
    assert [t.strip() for t in twice.split(",")].count("bare shoulders") == 1


def test_clothing_weight_emphasis() -> None:
    from core.prompt_transform import detect_bra_color, transform_prompt

    src = "reze, black thighhighs, black lace bra, bare neck, black lace underwear, silly, blush"
    boosted = transform_prompt(
        src,
        old_traits="",
        new_traits="",
        clothing_color="keep",
        extra_clothing="keep",
        exclude_extra=False,
        clothing_weight=1.2,
    )
    tags = [t.strip() for t in boosted.split(",")]
    assert "(black thighhighs:1.2)" in tags
    assert "(black lace bra:1.2)" in tags
    assert "(black lace underwear:1.2)" in tags
    assert "bare neck" in tags  # non-clothing tag untouched

    # Detection still works on weighted tags
    has_bra, has_und, bra_color = detect_bra_color(tags)
    assert (has_bra, has_und, bra_color) == (True, True, "black")

    # Re-applying with a different weight updates cleanly without double wrapping
    reboosted = transform_prompt(
        boosted,
        old_traits="",
        new_traits="",
        clothing_color="white",
        extra_clothing="white pantyhose",
        exclude_extra=False,
        clothing_weight=1.25,
    )
    rtags = [t.strip() for t in reboosted.split(",")]
    assert "(white pantyhose:1.25)" in rtags
    assert "(white lace bra:1.25)" in rtags
    assert "(white lace underwear:1.25)" in rtags
    assert not any("((" in t for t in rtags)

    # Switching to nude removes weighted bra/underwear, outputs plain nude, nipples, keeps weighted pantyhose
    nude = transform_prompt(
        reboosted,
        old_traits="",
        new_traits="",
        clothing_color="nude",
        extra_clothing="keep",
        exclude_extra=False,
        clothing_weight=1.25,
    )
    ntags = [t.strip() for t in nude.split(",")]
    assert "nude" in ntags
    assert "nipples" in ntags
    assert "(white pantyhose:1.25)" in ntags
    assert not any("lace bra" in t or "lace underwear" in t for t in ntags)

    # Setting weight to 1.0 unwraps back to plain tags
    plain = transform_prompt(
        boosted,
        old_traits="",
        new_traits="",
        clothing_color="keep",
        extra_clothing="keep",
        exclude_extra=False,
        clothing_weight=1.0,
    )
    ptags = [t.strip() for t in plain.split(",")]
    assert "black thighhighs" in ptags
    assert "black lace bra" in ptags
    assert "black lace underwear" in ptags








