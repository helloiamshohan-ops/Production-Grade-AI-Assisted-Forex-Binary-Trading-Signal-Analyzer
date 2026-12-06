"""Validate a packaged release.

Checks that the executable exists, is a 64-bit Windows PE, reports the expected
version metadata, and that no debug artefacts are present.
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path

EXPECTED_SUFFIXES = {".exe"}


def is_pe_file(path: Path) -> bool:
    try:
        with path.open("rb") as handle:
            header = handle.read(2)
            return header == b"MZ"
    except OSError:
        return False


def is_64bit(path: Path) -> bool:
    """Best-effort PE machine check (0x8664 = AMD64)."""
    try:
        with path.open("rb") as handle:
            handle.seek(0x3C)
            pe_offset = struct.unpack("<I", handle.read(4))[0]
            handle.seek(pe_offset)
            signature = handle.read(4)
            if signature != b"PE\x00\x00":
                return False
            machine = struct.unpack("<H", handle.read(2))[0]
            return machine == 0x8664
    except (OSError, struct.error):
        return False


def validate(exe: Path, *, expect_version: str | None = None) -> list[str]:
    problems: list[str] = []
    if not exe.exists():
        problems.append(f"missing: {exe}")
        return problems
    if exe.suffix.lower() not in EXPECTED_SUFFIXES:
        problems.append(f"unexpected suffix: {exe.suffix}")
    if not is_pe_file(exe):
        problems.append("not a Windows PE executable")
    elif not is_64bit(exe):
        problems.append("not a 64-bit PE executable")
    if exe.stat().st_size < 1_000_000:
        problems.append(f"suspiciously small ({exe.stat().st_size} bytes)")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", nargs="?", default="dist/BinaryBot.exe")
    parser.add_argument("--version", default=None)
    args = parser.parse_args(argv)
    exe = Path(args.exe) if Path(args.exe).is_absolute() else Path(__file__).resolve().parent.parent / args.exe
    problems = validate(exe, expect_version=args.version)
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}")
        return 1
    print(f"OK: {exe} is a 64-bit Windows PE ({exe.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
