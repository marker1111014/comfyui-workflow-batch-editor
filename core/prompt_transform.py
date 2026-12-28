import re
from typing import List, Optional, Tuple

EXTRA_CLOTHING_OPTIONS = [
    "black thighhighs",
    "white thighhighs",
    "black pantyhose",
    "white pantyhose",
]

EXTRA_CLOTHING_SET = {t.lower() for t in EXTRA_CLOTHING_OPTIONS}

_BRA_TAGS = {"black lace bra", "white lace bra", "lace bra"}
_UNDERWEAR_TAGS = {"black lace underwear", "white lace underwear", "lace underwear"}
_CLOTHING_BOUNDARY_TAGS = _BRA_TAGS | {"nude"}
_WEIGHTABLE_CLOTHING_TAGS = _BRA_TAGS | _UNDERWEAR_TAGS | EXTRA_CLOTHING_SET
_IGNORED_POSE_TAGS = _WEIGHTABLE_CLOTHING_TAGS | {
    "nude",
    "nipples",
    "silly",
    "blush",
    "happy",
    "shy",
}

_WEIGHTED_TAG_RE = re.compile(r"^\((.+):([+-]?\d+(?:\.\d+)?)\)$")


def strip_tag_weight(tag: str) -> str:
    """Strip ComfyUI/SD weight wrapper like '(black lace bra:1.2)' -> 'black lace bra'."""
    s = tag.strip()
    m = _WEIGHTED_TAG_RE.match(s)
    if m:
        return m.group(1).strip()
    return s


def _norm(tag: str) -> str:
    return strip_tag_weight(tag).lower()


def _format_weight(tag: str, weight: float) -> str:
    base = strip_tag_weight(tag)
    if abs(weight - 1.0) <= 1e-6:
        return base
    return f"({base}:{weight:g})"


def split_tags(prompt: str) -> List[str]:
    return [t.strip() for t in prompt.split(",") if t.strip()]


def join_tags(tags: List[str]) -> str:
    return ", ".join(tags)


def detect_bra_color(tags: List[str]) -> Tuple[bool, bool, str]:
    lower_tags = [_norm(t) for t in tags]
    has_bra = any("lace bra" in t for t in lower_tags)
    has_underwear = any("lace underwear" in t for t in lower_tags)
    bra_color = "unknown"
    for t in lower_tags:
        if t == "black lace bra":
            bra_color = "black"
            break
        if t == "white lace bra":
            bra_color = "white"
            break
        if t == "nude":
            bra_color = "nude"
            break
    return has_bra, has_underwear, bra_color


def extract_candidate_traits(prompt: str) -> str:
    """Extract character traits before clothing tags, stripping any extra clothing."""
    tags = split_tags(prompt)
    result: List[str] = []
    for tag in tags:
        low = _norm(tag)
        if low in _CLOTHING_BOUNDARY_TAGS:
            break
        if low in EXTRA_CLOTHING_SET:
            continue
        result.append(tag)
    return join_tags(result)


def extract_pose_signature(prompt: str) -> str:
    """Extract pose/scene tags after character traits, ignoring outfit/expression differences."""
    tags = split_tags(prompt)
    boundary_idx = next(
        (i for i, t in enumerate(tags) if _norm(t) in _CLOTHING_BOUNDARY_TAGS),
        None,
    )
    tail = tags[boundary_idx:] if boundary_idx is not None else tags
    pose_tags = [_norm(t) for t in tail if _norm(t) not in _IGNORED_POSE_TAGS]
    return ",".join(pose_tags)


def transform_prompt(
    prompt: str,
    old_traits: str,
    new_traits: str,
    clothing_color: str,
    extra_clothing: str,
    exclude_extra: bool,
    expression: str = "keep",
    add_bare_shoulders: bool = False,
    clothing_weight: Optional[float] = None,
) -> str:
    """Transform a single ComfyUI positive prompt according to user options."""
    tags = split_tags(prompt)
    old_tags = split_tags(old_traits) if old_traits.strip() else []
    new_tags = split_tags(new_traits) if new_traits.strip() else []

    # 1. Replace character traits
    replaced_traits_end_idx: Optional[int] = None
    if old_tags and new_tags:
        n = len(old_tags)
        old_lower = [t.lower() for t in old_tags]
        tags_lower = [t.lower() for t in tags]
        for i in range(len(tags) - n + 1):
            if tags_lower[i : i + n] == old_lower:
                tags = tags[:i] + new_tags + tags[i + n :]
                replaced_traits_end_idx = i + len(new_tags)
                break
        else:
            if old_traits.strip() in prompt:
                prompt_sub = prompt.replace(old_traits.strip(), new_traits.strip(), 1)
                tags = split_tags(prompt_sub)
    elif new_tags and not old_tags:
        bra_idx = next(
            (i for i, t in enumerate(tags) if _norm(t) in _CLOTHING_BOUNDARY_TAGS),
            None,
        )
        if bra_idx is not None:
            preserved_extra = [t for t in tags[:bra_idx] if _norm(t) in EXTRA_CLOTHING_SET]
            tags = new_tags + preserved_extra + tags[bra_idx:]
            replaced_traits_end_idx = len(new_tags)

    # 2. Update clothing color (lace bra & lace underwear, or nude + nipples)
    if clothing_color == "nude":
        has_nipples_already = any(_norm(t) == "nipples" for t in tags)
        updated_tags: List[str] = []
        nude_inserted = False
        for t in tags:
            low = _norm(t)
            if low in _CLOTHING_BOUNDARY_TAGS:
                if not nude_inserted:
                    updated_tags.append("nude")
                    if not has_nipples_already:
                        updated_tags.append("nipples")
                    nude_inserted = True
            elif low in _UNDERWEAR_TAGS:
                continue
            else:
                updated_tags.append(t)
        tags = updated_tags
    elif clothing_color in ("black", "white"):
        updated_tags = []
        bra_inserted = False
        for t in tags:
            low = _norm(t)
            if low in _CLOTHING_BOUNDARY_TAGS:
                if not bra_inserted:
                    updated_tags.append(f"{clothing_color} lace bra")
                    bra_inserted = True
            elif low in _UNDERWEAR_TAGS:
                updated_tags.append(f"{clothing_color} lace underwear")
            elif low == "nipples":
                continue
            else:
                updated_tags.append(t)
        tags = updated_tags

    # 3. Update extra clothing (only if NOT excluded)
    if not exclude_extra and extra_clothing != "keep":
        cleaned_tags = [t for t in tags if _norm(t) not in EXTRA_CLOTHING_SET]

        if extra_clothing != "none" and extra_clothing.strip():
            insert_idx = next(
                (
                    i
                    for i, t in enumerate(cleaned_tags)
                    if _norm(t) in _CLOTHING_BOUNDARY_TAGS
                ),
                None,
            )
            if insert_idx is None:
                if replaced_traits_end_idx is not None:
                    insert_idx = min(replaced_traits_end_idx, len(cleaned_tags))
                elif new_tags:
                    insert_idx = min(len(new_tags), len(cleaned_tags))
                elif old_tags:
                    insert_idx = min(len(old_tags), len(cleaned_tags))
                else:
                    insert_idx = len(cleaned_tags)
            cleaned_tags.insert(insert_idx, extra_clothing.strip())

        tags = cleaned_tags

    # 4. Update character expression (applies to all workflows)
    if expression in ("happy", "shy"):
        expr_tags: List[str] = []
        i = 0
        replaced_expr = False
        while i < len(tags):
            low = _norm(tags[i])
            next_low = _norm(tags[i + 1]) if i + 1 < len(tags) else ""
            if low == "silly" and next_low == "blush":
                if not replaced_expr:
                    expr_tags.append(expression)
                    replaced_expr = True
                i += 2
                continue
            if low in ("silly", "happy", "shy"):
                if not replaced_expr:
                    expr_tags.append(expression)
                    replaced_expr = True
                i += 1
                continue
            expr_tags.append(tags[i])
            i += 1
        tags = expr_tags

    # 5. Optionally insert bare shoulders (without duplicating) to suppress residual top/jacket/sleeves
    if add_bare_shoulders and not any(_norm(t) == "bare shoulders" for t in tags):
        anchor_idx = next(
            (i for i, t in enumerate(tags) if _norm(t) == "bare neck"),
            None,
        )
        if anchor_idx is None:
            anchor_idx = next(
                (i for i, t in enumerate(tags) if _norm(t) == "bare arms"),
                None,
            )
        if anchor_idx is None:
            anchor_idx = next(
                (i for i, t in enumerate(tags) if _norm(t) in ("nipples",) | _CLOTHING_BOUNDARY_TAGS),
                None,
            )
        if anchor_idx is not None:
            tags.insert(anchor_idx + 1, "bare shoulders")
        else:
            tags.append("bare shoulders")

    # 6. Apply weight emphasis to bra, underwear, and stockings/pantyhose (if present)
    if clothing_weight is not None:
        tags = [
            _format_weight(t, clothing_weight) if _norm(t) in _WEIGHTABLE_CLOTHING_TAGS else t
            for t in tags
        ]

    return join_tags(tags)
