import json
import struct
import zlib
from pathlib import Path
from typing import Any, Dict, Optional

_PNG_SIG = b"\x89PNG\r\n\x1a\n"

IGNORED_APP_SUBDIRS = {
    "logs",
    "_internal",
    "_backup",
    "assets",
    "tests",
    "core",
    "ui",
    "scripts",
    "build",
    "dist",
    ".venv",
    ".git",
    "__pycache__",
}


def extract_workflow_from_png(png_path: Path) -> Dict[str, Any]:
    """Extract ComfyUI UI-format 'workflow' JSON embedded in a PNG file using stdlib only."""
    with png_path.open("rb") as f:
        sig = f.read(8)
        if sig != _PNG_SIG:
            raise ValueError("不是有效的 PNG 圖片")
        while True:
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            length, ctype = struct.unpack(">I4s", hdr)
            if ctype in (b"tEXt", b"zTXt", b"iTXt"):
                data = f.read(length)
                f.seek(4, 1)  # skip CRC
                nul = data.find(b"\x00")
                if nul == -1:
                    continue
                keyword = data[:nul].decode("latin-1", errors="replace")
                if keyword != "workflow":
                    continue
                rest = data[nul + 1 :]
                if ctype == b"tEXt":
                    text = rest.decode("utf-8", errors="replace")
                elif ctype == b"zTXt":
                    if len(rest) < 2:
                        continue
                    text = zlib.decompress(rest[1:]).decode("utf-8", errors="replace")
                else:  # iTXt
                    if len(rest) < 2:
                        continue
                    comp_flag = rest[0]
                    pos = 2
                    for _ in range(2):
                        next_nul = rest.find(b"\x00", pos)
                        if next_nul == -1:
                            pos = -1
                            break
                        pos = next_nul + 1
                    if pos == -1:
                        continue
                    payload = rest[pos:]
                    if comp_flag == 1:
                        payload = zlib.decompress(payload)
                    text = payload.decode("utf-8", errors="replace")
                return json.loads(text)
            elif ctype == b"IEND":
                break
            else:
                f.seek(length + 4, 1)
    raise ValueError("PNG 中找不到 ComfyUI workflow 資訊")


def load_workflow_data(file_path: Path) -> Dict[str, Any]:
    if file_path.suffix.lower() == ".png":
        return extract_workflow_from_png(file_path)
    return json.loads(file_path.read_text(encoding="utf-8"))


def is_comfy_png(png_path: Path) -> bool:
    try:
        extract_workflow_from_png(png_path)
        return True
    except Exception:
        return False


def find_local_workflow_dir(base_dir: Path) -> Optional[Path]:
    """Auto-detect a workflow folder (.json or ComfyUI .png) next to the tool executable."""
    if not base_dir.exists() or not base_dir.is_dir():
        return None

    try:
        subdirs = sorted(
            (
                p
                for p in base_dir.iterdir()
                if p.is_dir() and p.name not in IGNORED_APP_SUBDIRS and not p.name.startswith(".")
            ),
            key=lambda p: p.name.lower(),
        )
    except OSError:
        subdirs = []

    for sub in subdirs:
        jsons = [p for p in sub.glob("*.json") if p.name.lower() != "config.json"]
        if jsons:
            return sub
        pngs = sorted(sub.glob("*.png"))
        if pngs and any(is_comfy_png(p) for p in pngs[:3]):
            return sub

    root_jsons = [p for p in base_dir.glob("*.json") if p.name.lower() != "config.json"]
    if root_jsons:
        return base_dir
    root_pngs = sorted(base_dir.glob("*.png"))
    if root_pngs and any(is_comfy_png(p) for p in root_pngs[:3]):
        return base_dir

    return None
