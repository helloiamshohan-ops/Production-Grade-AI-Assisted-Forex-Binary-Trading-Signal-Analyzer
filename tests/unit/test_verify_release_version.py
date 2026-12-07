"""Tests for the release version gate (scripts/verify_release_version.py)."""

from __future__ import annotations

import pytest
from scripts.verify_release_version import (
    ReleaseVersionError,
    is_prerelease,
    main,
    parse_version,
    verify,
)

PACKAGE = "0.1.0"


@pytest.mark.parametrize("requested", ["0.1.0"])
def test_exact_version_accepted(requested):
    assert verify(requested, PACKAGE) == "0.1.0"
    assert not is_prerelease(requested)


@pytest.mark.parametrize(
    "requested",
    [
        "0.1.0b1",
        "0.1.0-beta.1",
        "0.1.0-rc.2",
        "0.1.0a1",
        "0.1.0.alpha.3",
        "0.1.0.preview.2",
        "0.1.0.beta-4",
        "0.1.0_pre_7",
    ],
)
def test_prerelease_with_matching_base_accepted(requested):
    try:
        verify(requested, PACKAGE)
    except ReleaseVersionError:
        pytest.fail(f"{requested!r} should be accepted (base 0.1.0 matches)")
    assert is_prerelease(requested)


@pytest.mark.parametrize(
    "requested",
    [
        "1.0.0",
        "1.0.0-beta.1",
        "0.2.0",
        "0.1.1",
        "2.0.0-rc.1",
    ],
)
def test_base_mismatch_rejected(requested):
    with pytest.raises(ReleaseVersionError):
        verify(requested, PACKAGE)


@pytest.mark.parametrize(
    "requested",
    [
        "",
        "hello",
        "0.1",
        "0.1.0.",
        "0.1.0-",
        "0.1.0-beta",   # missing prerelease number
        "0.1.0--beta.1",
        "v0.1.0",       # the caller strips the leading v; raw tag is invalid
        "0.1.0 beta 1",
        "00.1.0",       # leading zeros are still well-formed digits; keep accepted base
    ],
)
def test_invalid_strings_rejected_or_handled(requested):
    if requested == "00.1.0":
        # Digits are accepted by design; the base comparison still holds.
        assert verify(requested, PACKAGE) == requested
        return
    with pytest.raises(ReleaseVersionError):
        verify(requested, PACKAGE)


def test_parse_version_reports_bases():
    assert parse_version("0.1.0-beta.1") == (0, 1, 0)
    assert parse_version("10.20.30") == (10, 20, 30)
    assert parse_version("0.1.0b9") == (0, 1, 0)


def test_gate_failure_message_includes_both_sides(capsys):
    code = main(["1.2.3", "--package-version", PACKAGE])
    assert code == 1
    captured = capsys.readouterr()
    assert "1.2.3" in captured.err
    assert "0.1.0" in captured.err


def test_gate_success_prints_ok(capsys):
    code = main(["0.1.0-beta.1", "--package-version", PACKAGE])
    assert code == 0
    captured = capsys.readouterr()
    assert "version OK: 0.1.0-beta.1" in captured.out
