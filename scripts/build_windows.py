"""Build the Windows executable with PyInstaller.

Run on Windows:
    python scripts/build_windows.py [--onefile]

The authoritative PyInstaller configuration is ``binary_bot.spec``. This script
sets build metadata (version, timestamp) and invokes PyInstaller.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--onefile", action="store_true", help="Build a single-file EXE")
    parser.add_argument("--clean", action="store_true", help="Clean previous build outputs")
    args = parser.parse_args(argv)

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is not installed. Run: pip install pyinstaller", file=sys.stderr)
        return 2

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--name",
        "BinaryBot",
        "--distpath",
        str(REPO_ROOT / "dist"),
        "--workpath",
        str(REPO_ROOT / "build"),
    ]
    if args.clean:
        command.append("--clean")
    if args.onefile:
        command.append("--onefile")
    command.append(str(REPO_ROOT / "binary_bot.spec"))

    print("Running:", " ".join(command))
    completed = subprocess.run(command, cwd=str(REPO_ROOT))
    if completed.returncode != 0:
        print("PyInstaller build failed", file=sys.stderr)
        return completed.returncode

    exe = REPO_ROOT / "dist" / "BinaryBot.exe"
    if exe.exists():
        print(f"Built: {exe} ({exe.stat().st_size} bytes)")
    else:
        print("Build completed but BinaryBot.exe was not found", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
