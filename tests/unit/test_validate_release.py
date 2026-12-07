"""Tests for the release validator's pure PE-header helpers."""

from __future__ import annotations

import struct
from pathlib import Path

from scripts.validate_release import is_64bit, is_pe_file, validate


def _fake_pe(machine: int = 0x8664) -> bytes:
    header = bytearray(0x100)
    header[0:2] = b"MZ"
    struct.pack_into("<I", header, 0x3C, 0x40)
    header[0x40:0x44] = b"PE\x00\x00"
    struct.pack_into("<H", header, 0x44, machine)
    return bytes(header)


def test_is_pe_file_rejects_non_pe(tmp_path: Path):
    plain = tmp_path / "plain.txt"
    plain.write_bytes(b"not a executable")
    assert is_pe_file(plain) is False


def test_is_pe_file_accepts_mz(tmp_path: Path):
    blob = tmp_path / "blob.bin"
    blob.write_bytes(b"MZ" + b"\x00" * 64)
    assert is_pe_file(blob) is True


def test_is_64bit_detects_amd64(tmp_path: Path):
    exe = tmp_path / "BinaryBot.exe"
    exe.write_bytes(_fake_pe(0x8664))
    assert is_64bit(exe) is True


def test_is_64bit_rejects_32bit(tmp_path: Path):
    exe = tmp_path / "BinaryBot.exe"
    exe.write_bytes(_fake_pe(0x14C))
    assert is_64bit(exe) is False


def test_validate_missing_executable(tmp_path: Path):
    problems = validate(tmp_path / "nope.exe")
    assert problems == [f"missing: {tmp_path / 'nope.exe'}"]


def test_validate_flags_non_pe_and_small_files(tmp_path: Path):
    exe = tmp_path / "BinaryBot.exe"
    exe.write_bytes(b"garbage")
    problems = validate(exe)
    assert any("not a Windows PE" in problem for problem in problems)
    assert any("suspiciously small" in problem for problem in problems)


def test_validate_accepts_plausible_pe(tmp_path: Path):
    exe = tmp_path / "BinaryBot.exe"
    payload = bytearray(_fake_pe(0x8664))
    payload.extend(b"\x00" * 1_000_000)
    exe.write_bytes(bytes(payload))
    assert validate(exe) == []
