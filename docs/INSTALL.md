# Install, update and remove

## Try instantly without installing (`uvx`)

```bash
uvx --from careerflow-cli careerflow
```

Runs the latest dashboard in an isolated ephemeral environment — zero permanent install needed.

## Recommended: `uv` (no pre-installed Python needed)

Install `uv` first if you do not have it yet:

```powershell
# Windows (PowerShell)
winget install --id astral-sh.uv -e
# or: powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install and run `careerflow`:

```bash
uv tool install careerflow-cli
uv tool update-shell             # ensures ~/.local/bin is on PATH; reopen your terminal if needed
careerflow
```

## Windows (Scoop)

If you use [Scoop](https://scoop.sh) (install it with `irm get.scoop.sh | iex`):

```powershell
scoop bucket add careerflow https://github.com/danialyermekov/careerflow-cli
scoop install careerflow
careerflow
```

Scoop pulls `uv` automatically if needed, installs `careerflow` into an isolated environment, and adds the shim to `PATH` immediately.

## `pipx` (requires Python 3.11+ on `PATH`)

Install `pipx` first if you do not have it yet, then reopen your terminal:

```bash
# macOS
brew install pipx && pipx ensurepath

# Debian / Ubuntu
sudo apt install pipx && pipx ensurepath

# Windows (requires Python 3.11+ from python.org, not the Microsoft Store stub)
python -m pip install --user pipx
python -m pipx ensurepath
```

Then install `careerflow-cli`:

```bash
pipx install careerflow-cli
careerflow
```

## Update

When a newer version is released, launching `careerflow` prompts you right at startup to update immediately and restart (or skip once / skip until the next release). You can also run `careerflow update` anytime (supports `--check` and `--yes`), or press `U` in the TUI when the update banner appears.

Check what you have with `careerflow --version`, or update manually with the same tool you installed it with:

| Installed with | Update command |
|---|---|
| `uv tool install` | `uv tool upgrade careerflow-cli` |
| `uvx` (no install) | `uvx --from careerflow-cli@latest careerflow` (runs the newest release; plain `uvx` may reuse a cached one) |
| Scoop | `scoop update` then `scoop update careerflow` (the first command refreshes the bucket, so Scoop sees the new version) |
| `pipx` | `pipx upgrade careerflow-cli` |
| `pip` in a virtual environment | `python -m pip install --upgrade careerflow-cli` |

Not sure which one you used? Run `uv tool list`, `scoop list careerflow` or `pipx list`: the tool that lists `careerflow-cli` is the one to update with. If an update reports nothing to do right after a release, wait a few minutes for PyPI to refresh and try again; `uv tool upgrade careerflow-cli --refresh` skips uv's cache.

To remove it: `uv tool uninstall careerflow-cli`, `scoop uninstall careerflow` or `pipx uninstall careerflow-cli`. Run `careerflow logout` first if you signed in. Your saved searches and settings stay in `~/.config/careerflow/` (`%APPDATA%\careerflow\` on Windows); delete that folder too for a clean removal.

Needs a terminal of at least 100 × 30. Works on Linux, macOS and Windows Terminal.
