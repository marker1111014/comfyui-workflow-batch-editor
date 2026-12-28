import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List

from core.logger import get_app_base_dir, get_logger

logger = get_logger("ComfyBatchEditor.Config")


def get_config_path() -> Path:
    base = get_app_base_dir()
    candidate = base / "config.json"
    try:
        base.mkdir(parents=True, exist_ok=True)
        # Check writability if file doesn't exist
        if not candidate.exists():
            candidate.touch()
            candidate.unlink()
        return candidate
    except OSError:
        fallback_dir = Path.home() / ".comfy_batch_editor"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        return fallback_dir / "config.json"


@dataclass
class AppConfig:
    last_workflow_dir: str = ""
    last_output_dir: str = ""
    last_loras_dir: str = ""
    output_mode: str = "new_folder"  # "new_folder" or "overwrite"
    create_backup_on_overwrite: bool = True
    excluded_extra_workflows: List[str] = field(default_factory=list)
    saved_exclude_presets: dict = field(default_factory=dict)
    character_presets: dict = field(default_factory=dict)


def load_config() -> AppConfig:
    path = get_config_path()
    if not path.exists():
        return AppConfig()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cfg = AppConfig()
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        return cfg
    except Exception as exc:
        logger.warning("Failed to load config from %s: %s", path, exc)
        return AppConfig()


def save_config(cfg: AppConfig) -> None:
    path = get_config_path()
    try:
        path.write_text(
            json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.warning("Failed to save config to %s: %s", path, exc)
