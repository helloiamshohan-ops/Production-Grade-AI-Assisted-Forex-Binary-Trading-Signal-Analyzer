"""MetaTrader 5 terminal discovery on Windows.

Discovery order:
1. Explicitly configured path (validated).
2. Default install locations.
3. Registry ``Uninstall`` keys (Windows).
4. Running process ``terminal64.exe`` path (Windows).

No terminal is launched here. Launching is a separate, user-approved action.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any
from pathlib import Path

from binary_bot.config.defaults import DEFAULT_MT5_PATHS
from binary_bot.core.exceptions import MT5NotInstalledError
from binary_bot.utils.logging import get_logger

log = get_logger("data.mt5_discovery", "mt5")

TERMINAL_EXE = "terminal64.exe"


def _valid_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.R_OK | os.X_OK)


def discover_terminal(explicit_path: str | None = None) -> Path:
    """Return a validated terminal64.exe path or raise ``MT5NotInstalledError``."""
    candidates: list[Path] = []
    if explicit_path:
        candidates.append(Path(explicit_path).expanduser())
    candidates.extend(Path(p) for p in DEFAULT_MT5_PATHS)
    candidates.extend(_registry_candidates())
    candidates.extend(_running_process_candidates())

    for candidate in candidates:
        try:
            if _valid_executable(candidate):
                log.info("Discovered MT5 terminal at %s", candidate)
                return candidate
        except OSError:
            continue

    raise MT5NotInstalledError(
        "MetaTrader 5 terminal was not found",
        detail="Install MT5 or set mt5.terminal_path in Settings.",
    )


def is_running() -> bool:
    """Return True if a terminal64.exe process is present."""
    return bool(_running_process_candidates())


def _registry_candidates() -> list[Path]:
    if os.name != "nt":
        return []
    paths: list[Path] = []
    try:
        import winreg as _winreg

        winreg: Any = _winreg
        roots = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
        subkeys = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        )
        for root in roots:
            for subkey in subkeys:
                try:
                    with winreg.OpenKey(root, subkey) as key:
                        index = 0
                        while True:
                            try:
                                name = winreg.EnumKey(key, index)
                                index += 1
                            except OSError:
                                break
                            try:
                                with winreg.OpenKey(key, name) as entry:
                                    display, _ = winreg.QueryValueEx(entry, "DisplayName")
                                    if "meta trader 5" not in str(display).lower():
                                        continue
                                    install, _ = winreg.QueryValueEx(entry, "InstallLocation")
                                    paths.append(Path(str(install)) / TERMINAL_EXE)
                            except (OSError, FileNotFoundError):
                                continue
                except OSError:
                    continue
    except ImportError:
        return []
    return paths


def _running_process_candidates() -> list[Path]:
    """Best-effort lookup of a running terminal's executable path."""
    if os.name != "nt":
        return []
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-Process terminal64 -ErrorAction SilentlyContinue "
                "| Select-Object -ExpandProperty Path",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    paths: list[Path] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.lower().endswith(TERMINAL_EXE.lower()):
            paths.append(Path(line))
    return paths


def launch_terminal(path: Path, *, wait: float = 0.0) -> bool:
    """Launch MT5. Requires explicit user approval (``auto_start_approved``)."""
    if not _valid_executable(path):
        raise MT5NotInstalledError(f"Refusing to launch invalid terminal: {path}")
    try:
        subprocess.Popen(
            [str(path)],
            cwd=str(path.parent),
            close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
        )
    except OSError as exc:
        log.error("Failed to launch MT5: %s", exc)
        return False
    if wait:
        import time

        time.sleep(wait)
    log.info("Launched MT5 terminal: %s", path)
    return True


def describe_terminal(path: Path) -> dict[str, str]:
    """Return static information about a terminal path (never launches it)."""
    return {
        "path": str(path),
        "exists": str(path.is_file()),
        "directory": str(path.parent),
        "size": str(path.stat().st_size) if path.is_file() else "0",
    }
