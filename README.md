<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/logo.svg" width="112" alt="CareerFlow CLI logo">
</p>

<h1 align="center">CareerFlow CLI</h1>

<p align="center">
  Kazakhstan's IT job market in your terminal: open vacancies, skills in demand, salaries,<br>
  entry-level roles and a skill match, counted daily by <a href="https://careerflow.live">careerflow.live</a>.
</p>

<p align="center">
  <a href="https://github.com/danialyermekov/careerflow-cli/actions/workflows/ci.yml"><img src="https://github.com/danialyermekov/careerflow-cli/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/careerflow-cli/"><img src="https://img.shields.io/pypi/v/careerflow-cli?color=22c55e" alt="PyPI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-a1a1aa" alt="Python 3.11+">
  <a href="https://github.com/danialyermekov/careerflow-cli/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-a1a1aa" alt="MIT license"></a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/demo.gif?v=3" width="960" alt="CareerFlow CLI: terminal commands and interactive TUI dashboard for market trends, junior roles, vacancies and ordered learning plan">
</p>

## Install

### Recommended: `uv` (no pre-installed Python needed)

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

Try it without installing: `uvx --from careerflow-cli careerflow`.

### Windows (Scoop)

If you use [Scoop](https://scoop.sh) (install it with `irm get.scoop.sh | iex`):

```powershell
scoop bucket add careerflow https://github.com/danialyermekov/careerflow-cli
scoop install careerflow
careerflow
```

Scoop pulls `uv` automatically if needed, installs `careerflow` into an isolated environment, and adds the shim to `PATH` immediately.

### `pipx` (requires Python 3.11+ on `PATH`)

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

To upgrade later: `uv tool upgrade careerflow-cli`, `scoop update careerflow`, or `pipx upgrade careerflow-cli`.

Needs a terminal of at least 100 × 30. Works on Linux, macOS and Windows Terminal.

## What you get

`careerflow` with no arguments opens a full-screen dashboard with five tabs:

| Tab | What it shows |
|---|---|
| **1 Market** | open vacancies today, the daily trend, top skills, sources and salaries, filterable by profession, place and level |
| **2 Juniors** | roles open to people without experience, where entry is easier, junior skills, salaries and employers |
| **3 Vacancies** | every open posting with salary, skills and a link to the original; add one to your tracker with `a` |
| **4 Match** | type your skills and see the 20 professions ranked by fit with an ordered learning plan (next step, free course, `+N vacancies`, hours and ready-vacancies summary); press `d` to mark a step done when signed in |
| **5 Applications** | your tracked applications and their status (after `careerflow login`) |

The numbers are the same as on careerflow.live: postings open to candidates in Kazakhstan, on-site or remote, from hh.kz, freehire.me, Himalayas and Remote OK.

## Learning plan

Both the **4 Match** tab in the TUI and `careerflow roadmap` in the CLI show the same ordered learning plan as careerflow.live:

- **Ordered steps** ranked by impact (`+N vacancies` or vacancy share), approximate study hours, and a ready-vacancies summary (`now X of N → Y after plan`).
- **Next step** with its first free course (paid courses are skipped); press `o` in the TUI to open it.
- **Progress tracking** when signed in: press `d` (`D` to undo) in the TUI or pass `--done <skill>` / `--undone <skill>` in the CLI to save progress and see how many more vacancies open up.
- **Pace & reminders:** set weekly hours (`--pace 3|5|10`, `0` clears) to calculate target dates per step, and `--remind` / `--no-remind` for the Monday Telegram reminder.

```bash
careerflow match "python, sql, excel" --save
careerflow roadmap                      # ordered plan: next step, free course, hours, +N vacancies
careerflow roadmap --done "power bi"    # mark a step done and see updated ready-vacancies count
careerflow roadmap --pace 5 --remind    # target dates at 5 h/week + Monday Telegram reminder
careerflow --lang ru roadmap            # en, ru, or kk output (also via `careerflow config --lang ru`)
```

## Commands

Every view is also a plain command for scripts, with `--json` or `--csv` where it makes sense.

```bash
careerflow market                       # snapshot, trend and top skills
careerflow market "data analyst" --place kz
careerflow juniors --experience 1-3 --json
careerflow professions                  # the 20 professions with live counts and aliases
careerflow profession da                # one profession: demand, salaries, skills
careerflow vacancies --profession qa --place kz --salary-only --limit 15
careerflow vacancies --level junior --csv > junior_jobs.csv
careerflow vacancies --profession ml --watch 300
careerflow match "python, sql, power bi" --save
careerflow courses "power bi" --free
careerflow learn                        # SQL and Python practice in the browser
careerflow config --lang ru --place kz
```

With an account (sign in once in the browser, no password in the terminal):

```bash
careerflow login                        # device code: confirm it on careerflow.live/cli
careerflow whoami
careerflow applications
careerflow --lang ru applications       # personal commands follow --lang or config.toml (en, ru, kk)
careerflow applications update <id> --status interview --note "HR call"
careerflow apply "https://hh.kz/vacancy/..."
careerflow history
careerflow roadmap                      # your plan in order: next step, its free course, hours, vacancies it opens
careerflow roadmap --done sql           # mark a step; shows how many vacancies you can apply to now
careerflow roadmap --pace 5 --remind    # 5 h a week with a date per step, Monday reminder in Telegram
careerflow telegram link                # reminders from @careerflow_live_bot
careerflow logout
```

`careerflow ask "Which skill should I learn next?"` asks the assistant with your own key from `GEMINI_API_KEY` or `ANTHROPIC_API_KEY`.

Profession names match in English, Russian and Kazakh, by slug or by short alias: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `fe`, `be`, `fs`, `devops`, `sec`, `sysadmin`, `1c`. `--place` takes `kz` or `remote`.

Global flags: `--lang en|ru|kk`, `--no-splash`, `--no-color` (or `NO_COLOR=1`), `--api-url URL` for a local server. Set `CAREERFLOW_NO_UPDATE_CHECK=1` to disable the daily PyPI version check (automatically skipped when output is not a TTY).

## Keys

| Key | Action |
|---|---|
| `1`–`5` | switch tab |
| `j` / `k`, arrows | move in the table |
| `/` | search or type skills |
| `Enter` | pick a profession or run the match |
| `Esc` | back to the table, close a dialog |
| `p` | profession picker (Vacancies) |
| `v` | vacancies for the selected profession |
| `a` | add the vacancy to your applications |
| `d` / `D` | mark next learning-plan step done / undo (Match, signed in) |
| `o` | open the posting, profession page or course in the browser |
| `e` | juniors only / plus 1–3 years (Juniors) |
| `t` | open the Telegram bot (Juniors) |
| `u` | sign in |
| `l` | language: en, ru, kk |
| `r` | refresh |
| `?` | help |
| `q` | quit |

## Privacy

- Settings live in `~/.config/careerflow/config.toml` (`%APPDATA%\careerflow\config.toml` on Windows): language, default place, API URL and saved skills. The daily PyPI update check caches the latest release version in `update_check.json` in the same folder.
- The sign-in token is kept in the OS keyring, with an owner-only `credentials.json` fallback. `careerflow logout` revokes it on the server.
- AI keys are read from the environment only and never written to disk.
- Without signing in, the CLI only reads public market data.

## Development

```bash
git clone https://github.com/danialyermekov/careerflow-cli
cd careerflow-cli
uv sync --extra dev
uv run careerflow                       # against careerflow.live
uv run careerflow --api-url http://127.0.0.1:8000
uv run pytest -q
uv run ruff check .
```

The API and the website live in [danialyermekov/careerflow](https://github.com/danialyermekov/careerflow). That repository's CI checks that the responses this CLI reads keep their shape.

Releases: bump `version` in `pyproject.toml`, `src/careerflow_cli/__init__.py` and `bucket/careerflow.json` (plus the wheel `hash`), then push a `v*` tag. The release workflow builds the package and publishes it to PyPI.

## License

[MIT](https://github.com/danialyermekov/careerflow-cli/blob/main/LICENSE)
