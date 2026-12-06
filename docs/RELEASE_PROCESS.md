# Release Process

Semantic versioning: `MAJOR.MINOR.PATCH` (e.g. `1.0.0`).

## Release checklist

1. **Gates**
   - `ruff check src tests scripts` passes.
   - `pytest` passes on Ubuntu and Windows.
   - `python scripts/run_fixture_regression.py` is deterministic.
   - `pip-audit` has no high/critical findings.
   - Secret scan clean.
2. **Version**
   - Update `src/binary_bot/__init__.py` `__version__`.
   - Update `pyproject.toml` `version`.
   - Update `CHANGELOG.md`.
3. **Documentation**
   - Update `README.md` if behaviour changed.
   - Update `RELEASE_NOTES.md`.
4. **Build** (Windows runner)
   - `python scripts/build_windows.py`
   - `python scripts/validate_release.py dist/BinaryBot.exe`
   - Confirm the EXE launches and the GUI renders.
5. **Tag**
   - Create a signed annotated tag `vX.Y.Z` on `main`.
6. **Publish**
   - Push the tag; the `Release` workflow builds, validates, and creates a
     pre-release with `BinaryBot.exe`, the zip, and `provenance.txt`.
7. **Provenance**
   - Record version, commit SHA, build timestamp, runner OS in the release.
8. **Final**
   - Verify the release assets, then mark it latest (or full release).

## Branch model

- `main` — stable production code.
- `feature/*`, `fix/*` — development.
- `release/*` — release preparation.
- `arena/*` — automated agent branch (this session).

Substantial changes go through a pull request. Do not bypass branch protection.
If permissions prevent merging, leave the PR ready and request review.

## Packaging notes

- PyInstaller spec: `binary_bot.spec`.
- Icon: `assets/icons/app.ico`.
- The build **does not** bundle MetaTrader 5; it must be installed separately.
- Distribution: portable folder / single EXE. The release attaches a single-file
  EXE and a zip.

## Code signing

The project currently builds **unsigned** executables. SmartScreen will warn.
To sign, set up an Azure Trusted Signing or OV/EV certificate and add a signing
step in `release.yml`; never claim the binary is signed when it is not.

## Rollback

Keep the previous release artifact. If a critical defect is found, publish a
patch version and mark the defective release as pre-release/deprecated.
