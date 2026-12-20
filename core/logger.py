import logging
import os
import platform
import sys
from collections import deque
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Deque, List


def get_app_base_dir() -> Path:
    """Return directory where the executable or main.py resides."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_logs_dir() -> Path:
    """Return the logs directory next to the app, falling back to user home if not writable."""
    candidate = get_app_base_dir() / "logs"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
        test_file = candidate / ".write_test"
        test_file.touch()
        test_file.unlink()
        return candidate
    except OSError:
        fallback = Path.home() / ".comfy_batch_editor" / "logs"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


class MemoryLogHandler(logging.Handler):
    """Keeps the most recent log lines in memory for the UI log viewer."""

    def __init__(self, maxlen: int = 1000) -> None:
        super().__init__()
        self._records: Deque[str] = deque(maxlen=maxlen)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            self._records.append(msg)
        except Exception:
            self.handleError(record)

    def get_lines(self) -> List[str]:
        return list(self._records)

    def clear(self) -> None:
        self._records.clear()


_memory_handler: MemoryLogHandler | None = None
_log_file_path: Path | None = None


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure default-enabled rotating file + memory + console logging."""
    global _memory_handler, _log_file_path

    logger = logging.getLogger("ComfyBatchEditor")
    if logger.handlers:
        return logger

    logger.setLevel(level)
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    logs_dir = get_logs_dir()
    _log_file_path = logs_dir / "comfy_batch_editor.log"

    file_handler = RotatingFileHandler(
        _log_file_path,
        maxBytes=2 * 1024 * 1024,  # 2 MB
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    _memory_handler = MemoryLogHandler(maxlen=2000)
    _memory_handler.setLevel(level)
    _memory_handler.setFormatter(formatter)
    logger.addHandler(_memory_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    logger.info("=" * 60)
    logger.info("ComfyBatchEditor started")
    logger.info(
        "Platform: %s | Release: %s | Machine: %s | Python: %s",
        platform.system(),
        platform.release(),
        platform.machine(),
        platform.python_version(),
    )
    logger.info("Log file: %s", _log_file_path)

    return logger


def get_logger(name: str = "ComfyBatchEditor") -> logging.Logger:
    return logging.getLogger(name)


def get_log_file_path() -> Path | None:
    return _log_file_path


def get_recent_logs() -> str:
    if _memory_handler is None:
        return ""
    return "\n".join(_memory_handler.get_lines())
