# Releasing `careerflow-cli`

## Versioning policy

`careerflow-cli` follows semantic versioning (`0.MINOR.PATCH` until `1.0.0`):

- **Minor releases (`0.5.0`, `0.6.0`, …)** — new features accumulate on `main` and ship together roughly every **1–2 weeks**.
- **Patch releases (`0.4.1`, `0.4.2`, …)** — bug fixes or regressions that block everyday use ship immediately.
- **`1.0.0`** — cut once the subcommand surface, flags, and structured output schemas (`--json`, `--csv`, `--md`) stabilize.
- **MCP response contract** — response keys of every MCP tool are snapshot-tested in `tests/test_mcp_contract.py`. Renaming or removing any response field is allowed **only** in a minor release (`0.X.0`) with an explicit entry in `CHANGELOG.md`.
- **Manual trigger only** — release tags (`v*`) are pushed **only** when explicitly requested by the maintainer. Day-to-day feature PRs merge into `main` and accumulate under `## [Unreleased]` in `CHANGELOG.md`.

## Release checklist

1. **Finalize `CHANGELOG.md`**: move items from `## [Unreleased]` into `## [X.Y.Z] - YYYY-MM-DD` and add the comparison link at the bottom.
2. **Bump the version** on a fresh `release/vX.Y.Z` branch from `main`:
   - `pyproject.toml` (`version = "X.Y.Z"`)
   - `src/careerflow_cli/__init__.py` (`__version__ = 'X.Y.Z'`)
   - Run `uv lock` so `uv.lock` records the new version.
3. **Verify locally**:
   ```bash
   uv run --locked --extra dev ruff check .
   uv run --locked --extra dev pytest -q
   ```
4. **Merge the release PR**: open a PR (`Release X.Y.Z`), wait for all 7 CI jobs (`ubuntu`/`macos`/`windows` × Python `3.11`/`3.13`, plus `package`), and squash-merge into `main`.
5. **Tag and publish**:
   ```bash
   git checkout main && git pull origin main
   git tag -a vX.Y.Z -m "Release X.Y.Z"
   git push origin vX.Y.Z
   ```
   `.github/workflows/release.yml` verifies the tag matches `pyproject.toml`, runs `pytest`, builds sdist + wheel, runs `twine check --strict`, publishes to PyPI via Trusted Publishing, and creates the GitHub Release.
6. **Verify PyPI**: confirm `https://pypi.org/pypi/careerflow-cli/X.Y.Z/json` returns HTTP `200`.
7. **Update package-manager manifests** (separate PR after the GitHub Release wheel is live):
   - Download `careerflow_cli-X.Y.Z-py3-none-any.whl` from the GitHub Release and compute its SHA-256.
   - Update `bucket/careerflow.json` (Scoop) with the new `version`, `url`, and `hash`.
   - Run `uv run --locked --no-dev python packaging/homebrew/update_formula.py X.Y.Z` (and copy the formula to the tap repo if published), and update `packaging/winget/` manifests when applicable.
