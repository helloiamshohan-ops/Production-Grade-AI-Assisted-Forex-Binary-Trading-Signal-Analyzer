"""Environment diagnostic report."""

from __future__ import annotations

import importlib
import os
import platform
import sys


def _module_status(name: str) -> str:
    try:
        module = importlib.import_module(name)
    except Exception as exc:  # noqa: BLE001
        return f"MISSING ({exc})"
    version = getattr(module, "__version__", "installed")
    return f"ok ({version})"


def environment_report(settings=None) -> str:
    lines = [
        "Binary Bot - environment check",
        "=" * 48,
        f"Python: {sys.version.split()[0]} ({sys.executable})",
        f"Platform: {platform.platform()}",
        f"Machine: {platform.machine()}",
        f"OS name: {os.name}",
        "",
        "Dependencies:",
        f"  numpy:     {_module_status('numpy')}",
        f"  pandas:    {_module_status('pandas')}",
        f"  scipy:     {_module_status('scipy')}",
        f"  pydantic:  {_module_status('pydantic')}",
        f"  PySide6:   {_module_status('PySide6')}",
        f"  pyqtgraph: {_module_status('pyqtgraph')}",
        f"  MetaTrader5: {_module_status('MetaTrader5')}",
        "",
    ]
    if settings is not None:
        lines.extend(
            [
                "Configuration:",
                f"  Data source: {settings.data_source.source}",
                f"  Symbols: {', '.join(settings.symbols)}",
                f"  Database: {settings.storage.db_path}",
                f"  Terminal path: {settings.mt5.terminal_path or '(auto-detect)'}",
            ]
        )
    try:
        from binary_bot.utils.paths import get_data_dir, is_writable

        data_dir = get_data_dir()
        lines.extend(
            [
                "",
                "Runtime paths:",
                f"  Data dir: {data_dir} (writable={is_writable(data_dir)})",
            ]
        )
    except Exception as exc:  # noqa: BLE001
        lines.append(f"  Data dir error: {exc}")

    if os.name != "nt":
        lines.extend(
            [
                "",
                "NOTE: MetaTrader5 and the Windows terminal integration are "
                "unavailable on this platform. Only synthetic/fixture data works.",
            ]
        )
    return "\n".join(lines)


if __name__ == "__main__":
    from binary_bot.config.settings import load_settings

    print(environment_report(load_settings()))
