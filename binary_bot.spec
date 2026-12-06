# PyInstaller specification for Binary Bot (Windows)
# Generated configuration: authoritative packaging definition.
# Run: python scripts/build_windows.py

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
ROOT = Path(SPECPATH).resolve()

# --- Hidden imports ------------------------------------------------------- #
# MetaTrader5 is imported lazily and is Windows-only; include it when present.
hiddenimports = [
    "binary_bot.gui.theme",
    "binary_bot.gui.components",
    "binary_bot.gui.pages",
    "binary_bot.gui.dialogs",
    "pydantic.deprecated.decorator",
    "pkg_resources.py31compat",
]
hiddenimports += collect_submodules("PySide6")
try:
    import MetaTrader5  # noqa: F401

    hiddenimports += collect_submodules("MetaTrader5")
except Exception:  # noqa: BLE001
    pass

# --- Data files ----------------------------------------------------------- #
datas = [
    (str(ROOT / "src" / "binary_bot" / "gui" / "theme" / "dark.qss"), "binary_bot/gui/theme"),
    (str(ROOT / "assets" / "icons" / "app.ico"), "assets/icons"),
]

# --- Exclusions (reduce size, avoid bundling unrelated tooling) ------------ #
excludes = [
    "matplotlib",
    "tkinter",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "mypy",
    "ruff",
    "scipy.stats",
]

# --- Analysis ------------------------------------------------------------- #
a = Analysis(
    [str(ROOT / "src" / "binary_bot" / "main.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="BinaryBot",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icons" / "app.ico") if (ROOT / "assets" / "icons" / "app.ico").exists() else None,
    version=str(ROOT / "assets" / "version.txt") if (ROOT / "assets" / "version.txt").exists() else None,
)
