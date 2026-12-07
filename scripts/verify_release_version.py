"""Verify that a requested release version may be built for this package.

The release workflow builds Windows artifacts whose names embed the requested
version (e.g. ``BinaryBot-0.1.0-beta.1-win64.zip``) and tags the release
``v<requested>``. The tag therefore carries a **prerelease** suffix, while
``binary_bot.__version__`` stays at the base version (``0.1.0``) until the
final release is stamped. This script is the single source of truth for what
"the requested version matches the package" means:

* The requested string must be a valid PEP-440-style version:
  ``MAJOR.MINOR.PATCH`` with an optional prerelease segment such as
  ``a1``, ``b1``, ``rc2``, ``alpha3``, ``beta.4`` or ``-beta.4``.
* Its **base** (``MAJOR.MINOR.PATCH``) must equal the package's base version.
* The package version itself must match the same pattern.

Anything else — a base mismatch, a malformed string, a wrong major — fails
loudly with exit code 1 and produces no artifacts.

Usage:  python scripts/verify_release_version.py <requested-version>
Exit:   0 when the requested version is buildable, 1 otherwise.
"""

from __future__ import annotations

import argparse
import re
import sys

_VERSION_RE = re.compile(
    r"^(\d+)\.(\d+)\.(\d+)(?:[-._]?(?:a|b|rc|alpha|beta|pre|preview)[._-]?\d+)?$"
)


class ReleaseVersionError(ValueError):
    """Raised when a requested release version is not buildable."""


def parse_version(value: str) -> tuple[int, int, int]:
    """Return the (major, minor, patch) base of a version string.

    Accepts ``0.1.0`` and prerelease variants such as ``0.1.0b1``,
    ``0.1.0-beta.1``, ``0.1.0.preview.2``. Rejects everything else.
    """
    match = _VERSION_RE.fullmatch(value.strip())
    if match is None:
        raise ReleaseVersionError(
            f"{value!r} is not a valid release version "
            "(expected MAJOR.MINOR.PATCH[.-]?(a|b|rc|alpha|beta|pre|preview)[._-]?N)"
        )
    return tuple(int(part) for part in match.group(1, 2, 3))


def is_prerelease(value: str) -> bool:
    """True when the version string carries a prerelease segment."""
    match = _VERSION_RE.fullmatch(value.strip())
    return match is not None and len(match.group(0)) > len(".".join(match.group(1, 2, 3)))


def verify(requested: str, package_version: str) -> str:
    """Validate the requested release version against the package version.

    Returns the normalized requested string on success; raises
    :class:`ReleaseVersionError` otherwise.
    """
    base_requested = parse_version(requested)
    base_package = parse_version(package_version)
    if base_requested != base_package:
        raise ReleaseVersionError(
            f"requested version {requested!r} does not match "
            f"package base version {'.'.join(map(str, base_package))!r}"
        )
    return requested.strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a release version for this package")
    parser.add_argument("requested", help="Version requested by the tag or workflow input")
    parser.add_argument(
        "--package-version",
        default=None,
        help="Override the package version (defaults to binary_bot.__version__)",
    )
    args = parser.parse_args(argv)

    if args.package_version is not None:
        package_version = args.package_version
    else:
        sys.path.insert(0, "src")
        from binary_bot import __version__

        package_version = __version__

    try:
        normalized = verify(args.requested, package_version)
    except ReleaseVersionError as exc:
        print(f"version gate FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"version OK: {normalized} (package base {'.'.join(map(str, parse_version(package_version)))})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
