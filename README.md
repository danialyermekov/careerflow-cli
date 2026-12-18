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
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/demo.gif?v=4" width="960" alt="CareerFlow CLI: vacancy search with profile fit, saved searches, market analytics (compare/skills/salaries) and interactive TUI">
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
| **3 Vacancies** | server-side search (`/`), city (`c`), format (`w`), source (`s`), full level filter, `Ready ≤1` (`f`), saved searches (`S`), salary/age/place (`Astana · Office`, `Almaty · Hybrid`, `Worldwide`), **Fit**, applied badges, and quick tracking (`a`) |
| **4 Match** | type your skills and see the 20 professions ranked by fit with an ordered learning plan (next step, free course, `+N vacancies`, hours and ready-vacancies summary); press `d` to mark a step done when signed in |
| **5 Applications** | your tracked applications and their status (after `careerflow login`) |

The numbers are the same as on careerflow.live: postings open to candidates in Kazakhstan, on-site or remote, from hh.kz, freehire.me, Himalayas and Remote OK.

## Vacancy search, export & profile fit

Search and filter postings on the server (`-q`, `--city astana|almaty`, `--format office|hybrid|remote`, `--level junior|junior-1-3|middle|senior|lead`, `--source`, `--salary-only`, `--place`, `--since`, `--limit` up to 200 with automatic pagination), sort by date/salary/fit (`--sort`), hide already-tracked postings (`--hide-applied`), export to `.csv`/`.json`/`.jsonl`/`.md` (with `--append` deduplication across multiple searches), and open or track any numbered row directly:

```bash
careerflow vacancies --city astana --format office --level junior
careerflow vacancies -q "golang" --source hh --salary-only --since 7d --sort salary
careerflow vacancies --profession da --skills "python, sql, excel" --fit --missing-max 1 --limit 20
careerflow vacancies --profession da --place kz -o shortlist.csv
careerflow vacancies --profession ds --place kz -o shortlist.csv --append   # appends new rows, skips duplicates
careerflow open 1                       # open posting #1 from the last listing
careerflow apply 1 --note "sent cv"     # track posting #1 directly in Applications
```

Example output (`--fit --missing-max 1`):

```text
┌───┬──────────────────────────┬─────────────────────────────┬────────┬─────┬──────────────┬─────────────┐
│ # │ Title                    │ Company                     │ Place  │ Fit │ Missing      │ Source      │
├───┼──────────────────────────┼─────────────────────────────┼────────┼─────┼──────────────┼─────────────┤
│ 1 │ Data Analyst             │ Freedom Finance Global PLC  │ KZ     │ 2/2 │ —            │ hh.kz       │
│ 2 │ Middle Data Analyst      │ —                           │ KZ     │ 3/4 │ Machine learning │ freehire.me │
│ 3 │ Senior Data Analyst      │ Народный банк Казахстана    │ KZ     │ 2/3 │ Requirements │ hh.kz       │
└───┴──────────────────────────┴─────────────────────────────┴────────┴─────┴──────────────┴─────────────┘
Most often missing in these vacancies: Machine learning (1), Requirements (1)
Open in browser: careerflow open <N>
```

## Saved searches & "what's new"

Save any combination of vacancy filters under a name, then check only newly appeared postings since your last run (seen IDs are cached locally up to 2000 per search). Poll saved searches with `--watch` (minimum 60s) and optional OS desktop notifications (`--notify`):

```bash
careerflow search save da-kz --profession da --place kz --salary-only --fit --missing-max 1
careerflow search list
careerflow new da-kz                    # only postings not seen on previous runs
careerflow new                          # check all saved searches
careerflow new da-kz --watch 300 --notify
careerflow search rm da-kz
```

Example output:

```text
Saved search da-kz · Data Analyst · KZ · salary · fit · missing<=1
New vacancies for "da-kz" (3)
  #1  Middle Data Analyst · ATI Projects · KZ · hh.kz
  ...
Open in browser: careerflow open <N>
```

## Market analytics & daily digest

Get a one-screen morning summary (`digest`), compare professions side by side (`compare`), inspect top skills (`skills`), salary percentiles (`salaries`), and active hiring companies (`companies`). Analytics commands support `--json`, `--csv`, and `--md`:

```bash
careerflow digest                       # market today, saved searches (+ready count), stale applications
careerflow compare da ds de --place kz  # side-by-side: open, new (7d), juniors, KZ median salary, sources, top 5 skills
careerflow companies da --city almaty   # top hiring companies with open count, salary count & top skills
careerflow skills                       # top skills across Kazakhstan's IT market
careerflow skills da --trend --days 30  # daily skill demand sparklines & change in percentage points
careerflow salaries ml --place kz --level middle  # p25, median, p75 filtered by place & level
```

Example output (`careerflow compare da ds de` & `careerflow salaries ml`):

```text
┌────────────────────┬───────────────────┬──────────────────┬───────────────────┐
│ Metric             │ Data Analyst      │ Data Scientist   │ Data Engineer     │
├────────────────────┼───────────────────┼──────────────────┼───────────────────┤
│ Open vacancies     │ 86                │ 40               │ 117               │
│ KZ / Remote        │ 37 / 49           │ 13 / 27          │ 19 / 98           │
│ New (7d)           │ +31               │ +11              │ +22               │
│ Junior share       │ 9% (8)            │ 8% (3)           │ 3% (4)            │
│ Median salary / mo │ 800 000 KZT (n=7) │ too few (n=5)    │ too few (n=4)     │
│ Top 5 skills       │ SQL, Python, ...  │ Python, ML, ...  │ SQL, ETL, ...     │
└────────────────────┴───────────────────┴──────────────────┴───────────────────┘

Machine Learning Engineer · 26 of 227 postings state a salary (11%)
┌─────────────┬─────────┬─────────────┬─────────┬──────────────┐
│ Currency    │     p25 │      Median │     p75 │ Postings (n) │
├─────────────┼─────────┼─────────────┼─────────┼──────────────┤
│ USD / month │   4 740 │  12 646 USD │  14 400 │           14 │
│ KZT / month │ 537 500 │ 700 000 KZT │ 912 500 │            8 │
└─────────────┴─────────┴─────────────┴─────────┴──────────────┘
```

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

Every view is also a plain command for scripts, with `--json` or `--csv` where it makes sense. For every subcommand, flag, alias, exit code and screenshot, see the full **[Command Reference](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/COMMANDS.md)**.

```bash
careerflow digest                       # morning summary: market, saved searches, stale apps
careerflow vacancies -q "golang" --source hh --since 7d --sort salary -o jobs.csv --append
careerflow vacancies --profession da --skills "python, sql" --fit --missing-max 1 --hide-applied
careerflow open 1                       # open posting #1 from last listing
careerflow apply 1 --note "referred"    # add posting #1 to your applications tracker
careerflow search save da-kz --profession da --place kz
careerflow new da-kz --watch 300 --notify
careerflow compare da ds de --md        # side-by-side comparison (--json / --csv / --md)
careerflow companies da --place kz      # top hiring companies (--json / --csv / --md)
careerflow skills ml --limit 10         # top skills bar chart (--json / --csv / --md)
careerflow salaries ml --csv            # salary spread by currency (--json / --csv / --md)
careerflow market "data analyst" --place kz
careerflow juniors --experience 1-3 --json
careerflow match "python, sql, power bi" --save
careerflow config --lang ru --place kz
careerflow completion powershell        # tab completion for powershell | bash | zsh
```

With an account (sign in once in the browser, no password in the terminal):

```bash
careerflow login                        # device code: confirm it on careerflow.live/cli
careerflow whoami
careerflow applications                 # --lang en|ru|kk or config.toml
careerflow apply "https://hh.kz/vacancy/..."
careerflow roadmap                      # ordered plan, --done, --pace 3|5|10, --remind
careerflow telegram link                # reminders from @careerflow_live_bot
careerflow logout
```

Profession names match in English, Russian and Kazakh, by slug or by short alias (`da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `fe`, `be`, `fs`, `devops`, `sec`, `sysadmin`, `1c` — [full table](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/COMMANDS.md#professions--aliases)). `--place` takes `kz` or `remote`.

Global flags: `--lang en|ru|kk`, `--no-splash`, `--no-color` (or `NO_COLOR=1`), `--api-url URL`. Set `CAREERFLOW_NO_UPDATE_CHECK=1` to disable the daily PyPI version check (automatically skipped when output is not a TTY).

## Keys

| Key | Action |
|---|---|
| `1`–`5` | switch tab |
| `j` / `k`, arrows | move in the table |
| `/` | search or type skills |
| `Enter` | pick a profession or run the match |
| `Esc` | back to the table, close a dialog |
| `p` | profession picker (Vacancies) |
| `c` | cycle city filter: All / Astana / Almaty / Shymkent (Vacancies) |
| `w` | cycle work format: All / Office / Hybrid / Remote (Vacancies) |
| `s` | cycle source filter: All / hh.kz / freehire.me / Himalayas / Remote OK (Vacancies) |
| `f` | toggle `Ready ≤1` filter: postings missing at most 1 skill (Vacancies) |
| `S` | open Saved Searches picker modal (Vacancies) |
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

- Settings live in `~/.config/careerflow/config.toml` (`%APPDATA%\careerflow\config.toml` on Windows): language, default place, API URL and saved skills. Local caches (`update_check.json`, `last_vacancies.json`, `searches.json`, `seen_vacancies.json`) live in the same folder.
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
