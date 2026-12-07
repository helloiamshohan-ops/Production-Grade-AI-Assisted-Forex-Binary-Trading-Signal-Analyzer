"""Filesystem locations for Binary Bot.

User data (database, logs, diagnostics, config overrides) lives in the Windows
per-user local data directory, never in the application install directory.
On non-Windows platforms (development/CI) a ``~/.binary_bot`` fallback is used
so the same code path can be exercised in tests.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "BinaryBot"
ENV_DATA_DIR = "BINARY_BOT_DATA_DIR"


def _windows_local_appdata() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_DIR_NAME
    # Fallback for unusual environments.
    return Path.home() / "AppData" / "Local" / APP_DIR_NAME


def get_data_dir() -> Path:
    """Return the writable per-user data directory, creating it if needed."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        path = Path(override).expanduser()
    elif sys.platform == "win32":
        path = _windows_local_appdata()
    else:
        path = Path.home() / ".binary_bot"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_config_dir() -> Path:
    return get_data_dir() / "config"


def get_log_dir() -> Path:
    return get_data_dir() / "logs"


def get_db_path() -> Path:
    return get_data_dir() / "binary_bot.db"


def get_diagnostics_dir() -> Path:
    return get_data_dir() / "diagnostics"


def get_backup_dir() -> Path:
    return get_data_dir() / "backups"


def get_temp_dir() -> Path:
    path = get_data_dir() / "tmp"
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_runtime_dirs() -> dict[str, Path]:
    """Create and return every runtime directory."""
    dirs = {
        "data": get_data_dir(),
        "config": get_config_dir(),
        "logs": get_log_dir(),
        "diagnostics": get_diagnostics_dir(),
        "backups": get_backup_dir(),
        "tmp": get_temp_dir(),
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return dirs


def is_writable(path: Path) -> bool:
    """Best-effort writability check that does not leave stray files behind."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".write_probe_{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False
