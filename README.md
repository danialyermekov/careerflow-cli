<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/logo.svg" width="112" alt="CareerFlow CLI logo">
</p>

<h1 align="center">CareerFlow CLI</h1>

<p align="center">
  The IT job market of Kazakhstan and Russia in your terminal: open vacancies, skills in demand, salaries,<br>
  entry-level roles and a skill match, counted daily by <a href="https://careerflow.live">careerflow.live</a>.<br>
  Free and open source. No API key, no account needed, no telemetry.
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

### Try instantly without installing (`uvx`)

```bash
uvx --from careerflow-cli careerflow
```

Runs the latest dashboard in an isolated ephemeral environment — zero permanent install needed.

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

### Update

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

## What you get

`careerflow` with no arguments opens a full-screen dashboard with five tabs:

| Tab | What it shows |
|---|---|
| **1 Market** | open vacancies today, the daily trend, top skills, sources and salaries, filterable by profession, place and level |
| **2 Juniors** | roles open to people without experience, where entry is easier, junior skills, salaries and employers |
| **3 Vacancies** | server-side search (`/`), city (`c`), format (`w`), source (`s`), full level filter, `Ready ≤1` (`f`), saved searches (`S`), salary/age/place (`Astana · Office`, `Almaty · Hybrid`, `Worldwide`), **Fit**, applied badges, and quick tracking (`a`) |
| **4 Match** | type your skills and see the 20 professions ranked by fit with an ordered learning plan (next step, free course, `+N vacancies`, hours and ready-vacancies summary); press `d` to mark a step done when signed in |
| **5 Applications** | your tracked applications and their status (after `careerflow login`) |

The numbers are the same as on careerflow.live: postings open to candidates in Kazakhstan (default) or Russia (`--country ru`, `g` in the dashboard), on-site or remote, from hh.kz, hh.ru, freehire.me, Himalayas and Remote OK.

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
┌───┬────────────────────────┬────────────────────────────┬─────┬─────────────────┬──────────────┬───────┬─────┬──────────────────┬─────────────┐
│ # │ Title                  │ Company                    │ Lvl │ Place           │ Salary       │   Age │ Fit │ Missing          │ Source      │
├───┼────────────────────────┼────────────────────────────┼─────┼─────────────────┼──────────────┼───────┼─────┼──────────────────┼─────────────┤
│ 1 │ Junior Data Analyst    │ Freedom Finance Global PLC │ Jun │ Almaty · Office │ 450–600k KZT │ today │ 3/3 │ —                │ hh.kz       │
│ 2 │ Middle Data Analyst    │ Kolesa Group               │ Mid │ Astana · Hybrid │ 800k KZT     │    1d │ 3/4 │ Power BI         │ hh.kz       │
│ 3 │ Product Data Analyst   │ Acme Analytics             │ Mid │ Worldwide       │ $3.5–5k      │    3d │ 2/3 │ dbt              │ freehire.me │
└───┴────────────────────────┴────────────────────────────┴─────┴─────────────────┴──────────────┴───────┴─────┴──────────────────┴─────────────┘
Most often missing in these vacancies: Power BI (1), dbt (1)
Open: careerflow open <N> · Track: careerflow apply <N>
```

## Saved searches & "what's new"

Save any combination of vacancy filters (`-q`, `--profession`, `--place`, `--city`, `--format`, `--level`, `--source`, `--salary-only`, `--since`, `--sort`, `--fit`, `--missing-max`, `--hide-applied`) under a name, then check only newly appeared postings since your last run (seen IDs are cached locally up to 2000 per search). Export new hits with `-o` / `--append` or `--md`, or poll with `--watch` (minimum 60s) and optional OS desktop notifications (`--notify`):

```bash
careerflow search save da-astana --profession da --city astana --format office --level junior --fit --missing-max 1
careerflow search list
careerflow new da-astana                # only postings not seen on previous runs
careerflow new                          # check all saved searches
careerflow new da-astana -o new.csv --append
careerflow new da-astana --watch 300 --notify
careerflow search rm da-astana
```

Example output:

```text
Saved search da-astana · Data Analyst · Astana · Office · junior · fit · missing<=1
New vacancies for "da-astana" (3)
  #1  Junior Data Analyst · Freedom Finance · Astana · Office · 450–600k KZT · today · hh.kz
  ...
Open: careerflow open <N> · Track: careerflow apply <N>
```

## Market analytics & daily digest

Get a one-screen morning summary (`digest`), compare professions side by side (`compare`), inspect top hiring employers (`companies`), top skills and daily demand trends (`skills` / `skills --trend`), and salary percentiles (`salaries`). Analytics commands support `--json`, `--csv`, and `--md`:

```bash
careerflow digest                       # market today, saved searches (+ready count), stale applications
careerflow compare da ds de --place kz  # side-by-side: open, new (7d), juniors, KZ median salary, sources, top 5 skills
careerflow companies da --city almaty   # top hiring companies with open count, salary count & top skills
careerflow skills                       # top skills across Kazakhstan's IT market
careerflow skills da --trend --days 30  # daily skill demand sparklines & change in percentage points
careerflow salaries ml --place kz --level middle  # p25, median, p75 filtered by place & level
```

Example output (`compare --place kz`, `skills --trend`, `salaries`, and `digest`):

```text
┌────────────────────┬───────────────────┬───────────────────┬───────────────────┐
│ Metric             │ Data Analyst      │ Data Scientist    │ Data Engineer     │
├────────────────────┼───────────────────┼───────────────────┼───────────────────┤
│ Open vacancies     │ 37                │ 13                │ 19                │
│ KZ / Remote        │ 37 / 0            │ 13 / 0            │ 19 / 0            │
│ New (7d)           │ +55               │ +19               │ +27               │
│ Junior share       │ 9% (8)            │ 8% (3)            │ 3% (4)            │
│ Median salary / mo │ 800 000 KZT (n=5) │ too few (n=2)     │ too few (n=2)     │
│ Sources            │ hh.kz 25 ·        │ freehire.me 7 ·   │ hh.kz 14 ·        │
│                    │ freehire.me 12    │ hh.kz 6           │ freehire.me 5     │
│ Top 5 skills       │ SQL, Python, ...  │ Python, ML, ...   │ SQL, ETL, ...     │
└────────────────────┴───────────────────┴───────────────────┴───────────────────┘

Skill trends · Data Analyst · 18 Dec
┌──────────┬───────┬──────┬────────┬───────┐
│ Skill    │ Share │ Open │ Δ (pp) │ Trend │
├──────────┼───────┼──────┼────────┼───────┤
│ SQL      │ 67.4% │   58 │   -1.6 │ ▃▅█▁  │
│ Python   │ 46.5% │   40 │   -0.9 │ ▁▁█▅  │
│ Power BI │ 32.6% │   28 │   -2.5 │ ▇▂█▁  │
│ Tableau  │ 32.6% │   28 │   +1.6 │ ▆█▁▅  │
│ Excel    │ 29.1% │   25 │   -2.9 │ ▆▇█▁  │
└──────────┴───────┴──────┴────────┴───────┘

Machine Learning Engineer · 26 of 227 postings state a salary (11%)
┌─────────────┬─────────┬─────────────┬─────────┬──────────────┐
│ Currency    │     p25 │      Median │     p75 │ Postings (n) │
├─────────────┼─────────┼─────────────┼─────────┼──────────────┤
│ USD / month │   4 740 │  12 646 USD │  14 400 │           14 │
│ KZT / month │ 537 500 │ 700 000 KZT │ 912 500 │            8 │
└─────────────┴─────────┴─────────────┴─────────┴──────────────┘

┌───────────────────── CareerFlow daily digest · 18 Dec ──────────────────────┐
│ Market today                                                                │
│   2 992 open (KZ: 772, remote: 2 220) · +57 new on 18 Dec                   │
│   freehire.me 1 724 · hh.kz 753 · Himalayas 514 · Remote OK 1               │
│                                                                             │
│ Saved searches                                                              │
│   da-astana: 4 new (2 ready <=1 gap)                                        │
└─────────────────────────────────────────────────────────────────────────────┘
```

## Russia market (`--country ru`)

Kazakhstan (`kz`) is the default market. Pass `--country ru` on any market or vacancy command (or save it once in `config.toml`) to query the Russian IT job market (`hh.ru`, `freehire.me`, Himalayas, Remote OK) with Russian cities, `ru` / `ru_listed` / `worldwide` eligibility, and `RUB` (`₽`) salaries:

```bash
careerflow vacancies --country ru --city moscow --format hybrid --min-salary 200k
careerflow market ml --country ru
careerflow salaries ds --country ru
careerflow config --country ru          # make Russia your default market
careerflow search save ml-msk --country ru --profession ml --city moscow
```

In the TUI, press `g` (or click the `KZ`/`RU` pill in the top bar) to switch markets on the fly. All market MCP tools also accept `country="RU"`.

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

Every view is also a plain command for scripts, with `--json`, `--csv`, or `--md` where it makes sense. For every subcommand, flag, alias, city list, exit code and screenshot, see the full **[Command Reference](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/COMMANDS.md)**.

```bash
careerflow me                           # your weekly market snapshot without login (matching count, gaps, top 5 new, median salary)
careerflow digest                       # morning summary: market, saved searches, stale apps
careerflow vacancies --city astana --format office --level junior
careerflow vacancies -q "golang" --source hh --since 7d --sort salary -o jobs.csv --append
careerflow vacancies --profession da --skills "python, sql" --fit --missing-max 1 --hide-applied
careerflow open 1                       # open posting #1 from last listing
careerflow apply 1 --note "referred"    # add posting #1 to your applications tracker
careerflow search save da-kz --profession da --city almaty --format hybrid
careerflow new da-kz --watch 300 --notify
careerflow compare da ds de --place kz --md
careerflow companies da --city almaty   # top hiring companies (--json / --csv / --md)
careerflow skills ml --limit 10         # top skills bar chart (--json / --csv / --md)
careerflow skills da --trend --days 30  # skill demand sparklines & pp change
careerflow salaries ml --place kz --level middle --csv
careerflow market "data analyst" --place kz --level junior
careerflow juniors --experience 1-3 --json
careerflow match "python, sql, power bi" --save
careerflow update                       # check PyPI and upgrade in place (--check / --yes)
careerflow config --lang ru --place kz
careerflow completion powershell        # tab completion for powershell | bash | zsh
```

With an account (sign in once in the browser, no password in the terminal):

```bash
careerflow login                        # device code: confirm it on careerflow.live/cli
careerflow whoami
careerflow applications                 # alias: apps (--lang en|ru|kk or config.toml)
careerflow apply 1                      # or `careerflow apply "https://hh.kz/vacancy/..."`
careerflow roadmap                      # ordered plan, --done, --pace 3|5|10, --remind
careerflow telegram link                # reminders from @careerflow_live_bot
careerflow logout
```

Enable shell tab completion in one line (`powershell`, `bash`, or `zsh` — see [Command Reference](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/COMMANDS.md#configuration-shell-completions--local-files)):

```powershell
careerflow completion powershell | Out-String | Invoke-Expression
```

Profession names match in English, Russian and Kazakh, by slug or by short alias (`da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `fe`, `be`, `fs`, `devops`, `sec`, `sysadmin`, `1c` — [full table](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/COMMANDS.md#professions--aliases)). `--country` selects `kz` (default) or `ru`; `--place` takes `kz` / `ru` / `country` or `remote`; `--city` accepts Kazakhstan and Russian cities in EN/RU/KK (`astana`, `almaty`, `moscow`, `saint-petersburg`, `kazan`, ...); `--format` takes `office`, `hybrid`, or `remote`; `--level` takes `junior`, `junior-1-3`, `middle`, `senior`, or `lead`.

Global flags: `--country kz|ru`, `--lang en|ru|kk`, `--no-splash`, `--no-color` (or `NO_COLOR=1`), `--api-url URL`. Set `CAREERFLOW_NO_UPDATE_CHECK=1` to disable the daily PyPI version check (automatically skipped when output is not a TTY). Interactive terminal runs show a subtle stderr spinner during cold starts (disabled for `--json`, `--csv`, `--md`, and pipes).

## Keys

| Key | Action |
|---|---|
| `1`–`5` | switch tab |
| `j` / `k`, arrows | move in the table |
| `/` | search or type skills |
| `Enter` | pick a profession or run the match |
| `Esc` | back to the table, close a dialog |
| `p` | profession picker (Vacancies) |
| `c` | cycle city filter from the active market's cities (Vacancies) |
| `w` | cycle work format: All / Office / Hybrid / Remote (Vacancies) |
| `s` | cycle source filter: All / hh.kz (or hh.ru) / freehire.me / Himalayas / Remote OK (Vacancies) |
| `f` | toggle `Ready ≤1` filter: postings missing at most 1 skill (Vacancies) |
| `S` | open Saved Searches picker modal (Vacancies) |
| `v` | vacancies for the selected profession |
| `a` | add the vacancy to your applications |
| `d` / `D` | mark next learning-plan step done / undo (Match, signed in) |
| `o` | open the posting, profession page or course in the browser |
| `e` | juniors only / plus 1–3 years (Juniors) |
| `t` | open the Telegram bot (Juniors) |
| `u` | sign in |
| `U` | install available update and restart (when update banner is shown) |
| `g` | switch market country: `KZ` / `RU` |
| `l` | language: en, ru, kk |
| `r` | refresh |
| `?` | help |
| `q` | quit |

On the **Market** and **Vacancies** tabs, clicking the **Level** pill cycles `All → Junior → Junior 1–3 → Middle → Senior → Lead`.

## MCP server (Claude Code, Claude Desktop, Cursor & Codex)

Run a stdio MCP server (`careerflow mcp`) so AI assistants can query Kazakhstan and Russia IT job-market data (updated daily by careerflow.live) without signing in, and optionally read/write your personal applications tracker once signed in via `careerflow login`. Market tools accept optional `country` (`"KZ"` default, or `"RU"`). The `mcp` dependency is optional (`careerflow-cli[mcp]`) so the base CLI stays lightweight.

Tools exposed (compact responses without vacancy descriptions; `hh.kz`/`hh.ru` items return title, company, link, user-owned application status if tracked, and aggregates only):

- `market_overview` — open counts, KZ/RU vs remote split, 7-day new count, sources, top professions, and top skills
- `role_brief` — single-turn dossier for one profession: open counts, 7d new, salaries with `n`, top 10 skills, sources, and top cities
- `search_vacancies` — search by profession (single or comma-separated aliases), city, work format, eligibility, level, text query, salary, source, plus toggleable `exclude_seen` / `seen_bucket` and `hide_applied`
- `match_skills_to_vacancies` — server-side full-market matching (`POST /market/vacancies/match`): readiness counts, top missing skills, and best matching vacancies (with `exclude_seen` / `seen_bucket` / `hide_applied`)
- `compare_professions` — side-by-side comparison of 2–6 professions
- `top_skills` — most demanded skills across the market or one profession
- `salary_stats` — monthly `p25` / `median` / `p75` by currency (`KZT`/`RUB`/`USD`/`EUR`), filterable by place and level
- `get_cities_breakdown` — server open counts per city plus sampled work-format split, salaries, and top skills
- `get_my_profile` — read saved local defaults (country, language, place, saved skills, saved search names; no secrets)
- `saved_searches` — list saved CLI searches or check unseen new vacancies across them
- `manage_seen` — mark, unmark, list, or clear locally seen vacancy buckets (`agent_seen.json`, shared with `careerflow seen`)
- `track_application` — add or update an application (`applied`, `interview`, `offer`, `rejected`, `no_response`) when signed in via `careerflow login`
- `list_applications` — inspect tracked applications and funnel summary when signed in via `careerflow login`

One-command setup for supported clients:

```bash
careerflow mcp install claude-code      # registers via `claude mcp add`
careerflow mcp install claude-desktop   # updates claude_desktop_config.json safely
careerflow mcp install cursor           # updates ~/.cursor/mcp.json safely
careerflow mcp install codex            # updates Codex MCP config safely
```

Or configure **Claude Desktop** (`claude_desktop_config.json`) / **Cursor** (`.cursor/mcp.json` / `~/.cursor/mcp.json`) manually:

```json
{
  "mcpServers": {
    "careerflow": {
      "command": "uvx",
      "args": ["--from", "careerflow-cli[mcp]", "careerflow", "mcp"]
    }
  }
}
```

Or if you installed globally with `uv tool install "careerflow-cli[mcp]"`:

```json
{
  "mcpServers": {
    "careerflow": {
      "command": "careerflow",
      "args": ["mcp"]
    }
  }
}
```

## Agent Skill (Claude Code, Codex, Cursor, Antigravity, Gemini CLI)

Install the bundled [Agent Skill](skills/careerflow/SKILL.md) so coding and research agents know when to call `careerflow mcp` tools vs `careerflow ... --json` commands, understand Kazakhstan eligibility rules (`kz` / `worldwide` / `kz_listed`), and apply the `missing_max=1` readiness threshold automatically:

```bash
npx skills add danialyermekov/careerflow-cli
```

Or copy `skills/careerflow/` into your agent's skills directory (`~/.claude/skills/`, `~/.codex/skills/`, `~/.gemini/config/skills/`, or `.cursor/skills/`).

### Benchmark: Web Search vs CareerFlow MCP 0.5.0 vs New MCP (KZ + RU)

Medians across 30 isolated, counterbalanced Claude Code runs (`claude-opus-5-5`, `--effort medium`, 5 Kazakhstan & Russia IT job-search and market-analytics prompts x 3 arms x 2 repeats, 0 errors, 0 timeouts, verified 0 mid-run data drift):

| Metric | WebSearch + WebFetch | CareerFlow MCP 0.5.0 | CareerFlow MCP (new) | New vs Web |
| --- | ---: | ---: | ---: | --- |
| Wall-clock time | 107.9 s | 19.5 s | **17.9 s** | **6.0x faster** |
| Agent turns | 28.5 | 5.0 | **3.0** | **9.5x fewer** |
| Total tokens (incl. cache) | 115,968 | 42,772 | **35,694** | **3.2x fewer** |
| API-equivalent cost | $0.4236 (220 ₸) | $0.1317 (68 ₸) | **$0.0983 (51 ₸)** | **4.3x cheaper** |
| Ground-truth count abs error (MCP) | n/a | 12.0 | **2.0** | **-83% error vs 0.5.0** |
| Top-3 missing skills recall (MCP) | n/a | 50% | **100%** | **+50 pp vs 0.5.0** |

Full v2 report, methodology, verbatim KZ + RU prompts, reproducible 3-arm runner script, server ground truth, honest regressions & `hh` trade-offs, raw JSONL telemetry, and all 30 saved agent answers: **[`benchmarks/mcp-vs-web-v2/README.md`](benchmarks/mcp-vs-web-v2/README.md)** (earlier v1 KZ-only 12-run archive: [`benchmarks/mcp-vs-web/README.md`](benchmarks/mcp-vs-web/README.md)).

## Privacy

- Settings live in `~/.config/careerflow/config.toml` (`%APPDATA%\careerflow\config.toml` on Windows): language, default place, API URL and saved skills. Local caches (`update_check.json`, `last_vacancies.json`, `searches.json`, `seen_vacancies.json`) live in the same folder.
- The sign-in token is kept in the OS keyring, with an owner-only `credentials.json` fallback. `careerflow logout` revokes it on the server.
- AI keys are read from the environment only and never written to disk.
- Without signing in, the CLI only reads public market data. No API key is needed; an account only for tracking applications and learning-plan progress.
- No telemetry: the CLI sends no usage data. Its requests carry only the version in `User-Agent`; the daily update check asks PyPI for the latest version.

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
