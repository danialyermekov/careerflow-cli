# CareerFlow CLI — Full Command Reference

Complete reference of all commands, flags, TUI shortcuts, profession aliases, environment variables, and local files for `careerflow` (`careerflow-cli`).

- [Global flags & environment variables](#global-flags--environment-variables)
- [Interactive TUI (`careerflow`)](#interactive-tui-careerflow)
- [Vacancies, export & profile fit (`vacancies`, `last`, `show`, `open`, `seen`)](#vacancies-export--profile-fit)
- [Saved searches & alerts (`search`, `new`, `me`, `digest`)](#saved-searches--alerts)
- [Market analytics (`market`, `compare`, `companies`, `cities`, `skills`, `salaries`, `roi`, `juniors`, `professions`, `profession`)](#market-analytics)
- [Skill match, learning plan & courses (`match`, `roadmap`, `courses`, `history`, `learn`)](#skill-match-learning-plan--courses)
- [Account, applications & Telegram (`login`, `logout`, `whoami`, `applications`, `apply`, `telegram`, `ask`)](#account-applications--telegram)
- [MCP server, setup, diagnostics & completions (`mcp`, `init`, `doctor`, `commands`, `config`, `update`, `completion`)](#configuration-shell-completions--local-files)
- [Professions & aliases](#professions--aliases)
- [Supported cities, formats & levels](#supported-cities-formats--levels)
- [Exit codes](#exit-codes)

---

## Global flags & environment variables

Global flags go **before** the subcommand (`careerflow --lang ru roadmap`):

| Flag | Description |
|---|---|
| `--version` | Show installed `careerflow` version and exit |
| `--country kz\|ru` | Target IT market: Kazakhstan (`kz`, default) or Russia (`ru`; falls back to `config.toml`) |
| `--lang en\|ru\|kk` | Override UI/output language (falls back to `config.toml`, default `en`) |
| `--api-url URL` | Override API base URL (default `https://careerflow.live`) |
| `--no-cache` | Fetch live data instead of the 10-minute disk cache of public market requests |
| `--timeout SECONDS` | Give up after this long without an answer (`1`-`600`; by default three attempts of 35 seconds, for a server that is waking up) |
| `--no-splash` | Skip the pixel `CF` splash screen when launching the TUI |
| `--no-color` | Disable ANSI colors (also respects `NO_COLOR`) |

Environment variables:

| Variable | Purpose |
|---|---|
| `CAREERFLOW_API_URL` | Default API base URL if `--api-url` and `config.toml` are unset |
| `CAREERFLOW_NO_UPDATE_CHECK=1` | Disable the daily PyPI release check (also auto-disabled when stdout/stderr is not a TTY) |
| `CAREERFLOW_NO_CACHE=1` | Disable the 10-minute disk cache for public market GET requests |
| `CAREERFLOW_NO_AUTH=1` | Ignore stored login tokens / OS keyring (useful for isolated scripts or benchmarks) |
| `NO_COLOR=1` | Disable ANSI colors |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Gemini API key for `careerflow ask` (read from env only, never stored on disk) |
| `ANTHROPIC_API_KEY` | Anthropic API key for `careerflow ask` (read from env only, never stored on disk) |

Interactive terminal commands show a subtle `stderr` spinner while waiting for `careerflow.live` (helpful during Render cold starts). It is automatically disabled when `--json`, `--csv`, or `--md` is passed, or when output is not a TTY.

---

## Interactive TUI (`careerflow`)

Run `careerflow` with no arguments (minimum terminal size `100×30`).

### `[1] MARKET` — Kazakhstan IT market overview

![Market tab](screenshots/tui-market.png)

### `[2] JUNIORS` — Entry-level roles & 1–3 yrs toggle

![Juniors tab](screenshots/tui-juniors.png)

### `[3] VACANCIES` — Server search, city/format/level/source filters, `Ready ≤1` & saved searches

![Vacancies tab](screenshots/tui-vacancies-fit.png)

### `[4] MATCH` — Ranked professions & ordered learning plan

![Match tab](screenshots/tui-match-plan.png)

### TUI keyboard shortcuts

| Key | Scope | Action |
|---|---|---|
| `1`..`5` | Global | Switch tab: Market, Juniors, Vacancies, Match, Applications |
| `j` / `k`, `↑` / `↓` | Global | Move row cursor in the active table |
| `/` | Market, Vacancies, Match | Focus search / skills input (on Vacancies runs server search) |
| `Enter` | Global | Select profession, run server search, or submit skills |
| `Esc` | Global | Leave input back to table, or close active modal |
| `p` | Vacancies | Open searchable profession picker modal |
| `c` | Vacancies | Cycle city filter (`All` → `Astana` → `Almaty` → `Shymkent`) |
| `w` | Vacancies | Cycle work format (`All` → `Office` → `Hybrid` → `Remote`) |
| `s` | Vacancies | Cycle source filter (`All` → `hh.kz` → `freehire.me` → `Himalayas` → `Remote OK`) |
| `f` | Vacancies | Toggle `Ready ≤1` filter (keep only postings missing at most 1 skill) |
| `S` | Vacancies | Open Saved Searches picker modal (`searches.json`) and apply selected filters |
| `a` | Vacancies | Add selected posting to Applications tracker (requires login) |
| `v` | Market, Juniors, Match | Jump to Vacancies filtered by the selected profession |
| `d` / `D` | Match (signed in) | Mark next learning-plan step done / undo last marked step |
| `e` | Juniors | Toggle `Juniors only` / `Plus 1-3 yrs` |
| `t` | Juniors | Open the Telegram juniors digest bot |
| `o` | Global | Open selected posting, profession page, or next step's free course in browser |
| `u` | Global | Sign in via device-code modal (or open Applications if signed in) |
| `U` | Global | Install available CLI update and restart (active when update banner is shown) |
| `g` | Global | Switch market country (`KZ` ↔ `RU`) on the fly |
| `l` | Global | Cycle interface language (`en` → `ru` → `kk`) and save to `config.toml` |
| `r` | Global | Clear in-memory cache and refresh live data |
| `n` | Global | One skill: who asks for it, with what, what it pays, free courses (`1`-`3` open one, `o` opens its vacancies on the site) |
| `?` | Global | Show keyboard shortcuts modal |
| `q` | Global | Quit |

Clicking the **Level** pill on **Market** or **Vacancies** cycles `All` → `Junior` → `Junior 1–3` → `Middle` → `Senior` → `Lead`.

---

## Vacancies, export & profile fit

### `careerflow vacancies`

Search and filter postings on the server, inspect seniority (`Lvl`: `Jun`/`Mid`/`Sen`/`Lead`), normalized place & work format (`Astana · Office`, `Almaty · Hybrid`, `Worldwide`, `Remote`, `KZ`), compact monthly salary, posting age, profile fit (`matched/total` and missing skills), and tracked application badges (`[applied]`, `[interview]`, etc. when signed in). Numbers in the `#` column are cached locally for both `careerflow open <N>` and `careerflow apply <N>`.

![CLI vacancies with fit](screenshots/cli-vacancies-fit.png)

```bash
careerflow vacancies [flags]
```

| Flag | Description |
|---|---|
| `-q, --query TEXT` | Server-side full-text search (up to 100 characters) |
| `--profession NAME [...]` | One or more profession names, slugs, or aliases (`da`, `ds ml`, `qa, 1c`, etc.) |
| `--place country\|kz\|ru\|remote` | In-country (`country` / `kz` / `ru`) or `remote` |
| `--city CITY` | Filter by Kazakhstan or Russian city (`astana`, `almaty`, `moscow`, `spb`, `kazan`, etc., EN/RU/KK — see [Supported cities](#supported-cities-formats--levels)) |
| `--format office\|hybrid\|remote` | Filter by work format (`office`, `hybrid`, or `remote`) |
| `--eligibility VALUE` | Filter by eligibility: `kz`, `worldwide`, `kz_listed` (KZ) or `ru`, `worldwide`, `ru_listed` (RU) |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter by seniority level |
| `--source NAME` | Filter by posting source (`hh`, `freehire`, `himalayas`, `remoteok`, or a custom local feed source name) |
| `--no-local` | Ignore optional local vacancy JSON feeds in `<config_dir>/local_vacancies.json` or `local_sources/*.json` |
| `--salary-only` | Server-side filter (`has_salary=true`) keeping only postings with a stated salary |
| `--min-salary AMOUNT` | Keep postings meeting monthly salary threshold (e.g. `500k`, `200k₽`, `180k руб`, `$3k`, `2500eur`) |
| `-x, --exclude TERMS` | Comma-separated keywords to exclude from title, company, and skills (e.g. `1c, php, senior`) |
| `--skills "a, b"` | Explicit comma-separated skills for Fit (priority: `--skills` → signed-in profile → `config.toml`) |
| `--fit` | Sort results by skill match ratio (shorthand for `--sort fit`) |
| `--sort date\|salary\|fit` | Sort order: `date` (server default), `salary` (monthly KZT-equivalent), or `fit` |
| `--since PERIOD` | Keep postings published within `PERIOD` (e.g. `24h`, `3d`, `7d`, `2w`; sends `published_after` to the server and filters client-side) |
| `--missing-max N` | Keep only postings with detected skills missing at most `N` skills (e.g. `1` = ready to apply) |
| `--hide-applied` | Hide vacancies already tracked in your Applications (requires `careerflow login`). A job you applied to that is published again under a new id stays in the list, marked `same job` |
| `--dedupe` | Merge duplicate postings of the same role across boards (same normalized title, company, city, and work format; postings with an empty company are never merged so unrelated roles are not collapsed) |
| `--exclude-seen` / `--mark-seen` / `--seen-bucket NAME` | Skip or record shown vacancy URLs in `agent_seen.json` (shared with `careerflow seen` and MCP `manage_seen`; separate from saved-search tracking in `seen_vacancies.json`) |
| `--limit N` | Number of vacancies to fetch (`1`–`200`; paginated in 50-item server pages; default `15`) |
| `--urls` | Show full URL column instead of clickable titles |
| `-o, --output PATH` | Write vacancies to file (`.csv`, `.json`, `.jsonl`, or `.md`; inferred from extension or `--csv`/`--json`/`--md`) |
| `--append` | Append to existing `-o` file, automatically skipping duplicate vacancies by ID/URL |
| `--csv` | Output RFC 4180 CSV to stdout |
| `--md` | Output GitHub-flavored Markdown table to stdout |
| `--json` | Output structured JSON (includes `fit` per item and `top_missing` when skills are active) |

**Export columns & `--append` deduplication:** CSV exports include `title`, `company`, `profession`, `seniority`, `place`, `location_city`, `work_format`, `source`, `salary`, `salary_min`, `salary_max`, `salary_currency`, `published_at`, `skills`, `url`, `id` (plus `fit_matched`, `fit_total`, `missing_skills` when skills are active, and `applied_status` when signed in). With `--append`, existing rows in `.csv`, `.json`, `.jsonl`, or `.md` files are preserved and newly fetched rows whose vacancy ID or URL is already present are skipped.

Examples:

```bash
careerflow vacancies --city astana --format office --level junior
careerflow vacancies --city almaty --format hybrid --level middle --profession da
careerflow vacancies -q "golang" --source hh --salary-only --since 7d --sort salary
careerflow vacancies --profession ml --place kz --limit 100
careerflow vacancies --profession da --skills "python, sql, excel" --fit --missing-max 1 --hide-applied
careerflow vacancies --profession da --place kz -o shortlist.csv
careerflow vacancies --profession ds --place kz -o shortlist.csv --append
careerflow vacancies --level junior --md
```

### `careerflow last`, `careerflow show <N>`, `careerflow open <N ...>`, `careerflow seen`

Work with the numbered cache from your last `vacancies`, `new`, `search run`, or `me` listing and manage bucketed seen URLs (`agent_seen.json`, shared with MCP `manage_seen`):

```bash
careerflow last [--urls] [--csv|--md|--json]     # replay last listing offline without API calls
careerflow show 2 [--json]                       # inspect full cached details for posting #2
careerflow open 1                                # open posting #1 in your default browser
careerflow open 1 3-5                            # open multiple postings or a range
careerflow open 3 --print-url                    # print URL(s) to stdout instead of opening a browser
careerflow seen list [--bucket ml] [--json]      # list seen buckets in agent_seen.json
careerflow seen mark 1 3-5 --bucket ml           # mark listing numbers, ranges or URLs as seen
careerflow seen unmark <url> --bucket ml         # remove URL from bucket (alias: rm)
careerflow seen clear [--bucket ml]              # clear one bucket or all buckets
```

---

## Saved searches & alerts

### `careerflow search save | list | run | sync | rm`

Save reusable vacancy queries (accepts all `vacancies` filter flags) under a short name.

```bash
careerflow search save <name> [-q ...] [--profession ...] [--place ...] [--city ...] \
  [--format ...] [--eligibility ...] [--level ...] [--source ...] [--salary-only] \
  [--min-salary ...] [-x ...] [--skills ...] [--fit] [--sort ...] [--since ...] \
  [--missing-max N] [--hide-applied] [--limit N]
careerflow search list [--json]
careerflow search run <name> [--urls] [--csv|--md|--json] [-o PATH [--append]]
careerflow search sync [--json]
careerflow search rm <name>
```

`search sync` (after `careerflow login`) keeps one list of saved searches here and in your account on careerflow.live: searches saved on the site appear here, yours appear on the site, where Telegram alerts can be turned on, and one deleted on the site is removed here. `search rm` of a synced search deletes it in the account too. Searches with several professions, `--missing-max` or `--hide-applied` stay local: the account has no such filters.

### `careerflow new [name]`

Show only postings that have appeared since the previous run of that saved search. Saved-search seen IDs (`careerflow new`, `digest --mark-seen`, and MCP `saved_searches`) are stored in `seen_vacancies.json` (capped at 2000 IDs per search), separate from `agent_seen.json` used by `vacancies --exclude-seen/--mark-seen`, `careerflow seen`, and MCP `manage_seen`. Results are also cached for `careerflow open <N>` and `careerflow apply <N>`.

![CLI compare and new](screenshots/cli-compare-new.png)

```bash
careerflow new                          # check all saved searches
careerflow new da-kz                    # check one saved search
careerflow new da-kz --watch 300 --notify
careerflow new da-kz -o new.csv --append
careerflow new da-kz --md
careerflow new da-kz --json
careerflow new da-kz --csv
careerflow new da-kz --urls
```

| Flag | Description |
|---|---|
| `--watch SEC` | Poll saved searches every `SEC` seconds (enforced minimum `60` seconds) |
| `--notify` | Send a desktop notification when new vacancies appear (Windows PowerShell toast, macOS `osascript`, Linux `notify-send`; silently skipped if unavailable) |
| `-o, --output PATH` | Export newly appeared vacancies to `.csv`, `.json`, `.jsonl`, or `.md` |
| `--append` | Append new vacancies to an existing `-o` file, skipping duplicates |
| `--urls` | Show full URL column |
| `--csv` | Output newly appeared vacancies as CSV |
| `--md` | Output newly appeared vacancies as a Markdown table |
| `--json` | Output newly appeared vacancies as JSON |

### `careerflow me`

Weekly personal market snapshot without requiring login. Reads your skills from `careerflow config --skills` (or your signed-in account profile, or `--skills`), scans open postings and postings from the last `--days` via `published_after`, and reports matching count now vs a week ago, most often missing skills, median monthly salary per currency across matching postings, and the top 5 new postings by fit (cached for `careerflow open <N>` and `careerflow apply <N>`).

```bash
careerflow config --skills "python, sql, excel"
careerflow me
careerflow me --profession da --city astana --days 7
careerflow me --skills "python, docker" --md
careerflow me --json
```

| Flag | Description |
|---|---|
| `--skills "a, b"` | Explicit comma-separated skills (overrides account profile and `config.toml`) |
| `--profession NAME` | Optional profession name or alias |
| `--place kz\|remote` | Filter by place (`kz` or `remote`) |
| `--city CITY` | Filter by Kazakhstan city (EN/RU/KK) |
| `--format office\|hybrid\|remote` | Filter by work format |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter by seniority level |
| `--days N` | Lookback window in days (`1`–`30`, default `7`) |
| `--missing-max N` | Maximum missing skills to count as matching (default `1`) |
| `--limit N` | Maximum postings to scan with a server that cannot match skills itself (`1`–`200`, default `200`) |
| `--md` | Output Markdown summary to stdout |
| `--json` | Output structured JSON |

### `careerflow digest`

One-screen morning summary combining live market counts (+ non-reconstructed daily delta and source split), new/ready (`<=1` missing skill) counts across all saved searches (read-only peek by default), and stale `applied` applications waiting without a reply when signed in.

```bash
careerflow digest
careerflow digest --short               # compact 1-line morning status
careerflow digest --stale-days 10
careerflow digest --mark-seen           # also mark saved-search results as seen
careerflow digest --json
```

| Flag | Description |
|---|---|
| `--short` | Compact one-line summary for shell prompts or morning scripts |
| `--stale-days N` | Flag `applied` items waiting at least `N` days without reply (default `7`) |
| `--mark-seen` | Mark current saved-search vacancies as seen instead of read-only peek |
| `--json` | Output structured JSON |

---

## Market analytics

### `careerflow compare <prof1> <prof2> [prof3 ...]`

Compare two or more professions side by side: open vacancies, KZ/remote split, genuinely new vacancies in the last 7 days (excluding reconstructed baseline snapshots), junior share, median monthly salary (filtered by `--place` and `--level`), source breakdown (`Sources`), and top 5 skills.

```bash
careerflow compare da ds de
careerflow compare fe be fs --place kz --level middle
careerflow compare ml ds da --csv > compare.csv
careerflow compare da ds de --md
careerflow compare da ds de --json
```

| Flag | Description |
|---|---|
| `--place kz\|remote` | Filter counts, sources, and median salary by place |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter counts and median salary by seniority level |
| `--csv` | Output RFC 4180 CSV to stdout |
| `--md` | Output Markdown table to stdout |
| `--json` | Output structured JSON |

### `careerflow companies [profession]`

Rank hiring companies over every open posting of the market, showing open count, postings with salary, top skills per company, and sources.

```bash
careerflow companies da --place kz
careerflow companies da --city almaty --format office
careerflow companies --level junior --limit 30
careerflow companies ml --md
careerflow companies da --csv
careerflow companies da --json
```

| Flag | Description |
|---|---|
| `--place kz\|remote` | Filter vacancies by place |
| `--city CITY` | Filter vacancies by Kazakhstan city (EN/RU/KK) |
| `--format office\|hybrid\|remote` | Filter vacancies by work format |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter vacancies by seniority level |
| `--source hh\|freehire\|himalayas\|remoteok` | Filter vacancies by source |
| `--limit N` | Number of companies (`1`–`50`, default `15`; `--top` is the same) |
| `--csv` | Output RFC 4180 CSV to stdout |
| `--md` | Output Markdown table to stdout |
| `--json` | Output structured JSON |

### `careerflow cities [profession ...]`

Compare cities and remote eligibility buckets (`Worldwide`, `KZ listed` / `Russia listed`) by open postings, work-format split (`O / H / R`), monthly/annual salary medians (`n >= 5` per currency; hourly counts reported separately), and top 3 skills per location. `Open` and `Share` are counted by the server over the whole market. Without filters the table shows, over every vacancy of a city, how many are for juniors, the median salary and the profession wanted most (a row without a city, such as remote work, has only the median of the newest postings; `median_basis` in `--csv` is `all` or `sample`); with a filter the formats, salaries and skills come from the newest `--limit` postings, and `sampled` in `--csv` and `--json` says how many of them are in the location. A job open in several cities is counted in each, so the shares can add up to more than 100%.

```bash
careerflow cities
careerflow cities ds ml --level middle --top 15
careerflow cities ml --country ru --md
careerflow cities da --csv
careerflow cities da --json
```

### `careerflow roi [profession ...]`

Rank missing skills by marginal career impact: how many additional vacancies become ready (`<= 1` missing skill) or exact matches (`0` missing) if you learn each skill, plus demand and sampled salary medians.

```bash
careerflow roi ds ml
careerflow roi --skills "python, sql, docker" --city almaty --top 10
careerflow roi da --country ru --city moscow --md
careerflow roi ml --csv
careerflow roi ml --json
```

### `careerflow whatif <skills...>`

Simulate adding one or more skills (`+pytorch +airflow`) to your baseline stack (`--skills`, account profile, or `config.toml`) via two server `/market/vacancies/match` calls and inspect exact before/after counts and newly unlocked vacancies (`--md`, `--json`).

```bash
careerflow whatif +pytorch +llm --profession ds ml --country kz
careerflow whatif "airflow, dbt" --skills "python, sql" --md
careerflow whatif +docker --json
```

### `careerflow trend <profession>`

Daily open-vacancy trend, percentage change over comparable history, and 7-day new postings for one profession (`--days 7..90`, `--country kz|ru`, `--place`, `--level`, `--md`, `--json`). Reports `days_counted` and `insufficient_history` when comparable days `< 2` or open `< 5`.

```bash
careerflow trend de --days 90 --country kz
careerflow trend ml --country ru --md
careerflow trend ds --json
```

### `careerflow rising [profession]`

Top rising (`>= +1.0 pp`) and falling (`<= -1.0 pp`) skills over `--days 7..90` with `min_sample=5`, matching the website and Telegram digest logic (`--country kz|ru`, `--limit`, `--md`, `--json`).

```bash
careerflow rising de --days 90 --country kz
careerflow rising --country ru --md
careerflow rising ds --json
```

### `careerflow skills [profession]`

Show top skills in demand as horizontal bar charts (`charts.py` style) with vacancy share and open counts, or pass `--trend` to inspect daily demand sparklines and change in percentage points from `/market/skills/history`. Omit `profession` for the entire Kazakhstan IT market.

![CLI skills and salaries](screenshots/cli-skills-salaries.png)

```bash
careerflow skills                       # whole market
careerflow skills ml --limit 10
careerflow skills da --trend --days 30  # daily demand sparklines + pp change (/market/skills/history)
careerflow skills da --trend --skills "python,sql,powerbi" --md
careerflow skills da --place kz --level junior --csv
careerflow skills be --md
careerflow skills be --json
```

| Flag | Description |
|---|---|
| `--place kz\|remote` | Filter by place (`kz` or `remote`) |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter by seniority level |
| `--trend` | Show daily skill demand sparklines and delta in percentage points (`/market/skills/history`) |
| `--days N` | History window in days for `--trend` (`7`–`90`, default `30`) |
| `--skills "a, b"` | Comma-separated skills to track explicitly with `--trend` |
| `--limit N` | Number of top skills to show (`1`–`50`, default `15`) |
| `--csv` | Output RFC 4180 CSV to stdout |
| `--md` | Output Markdown table to stdout |
| `--json` | Output structured JSON |

### `careerflow skill <name>`

Show one skill on the market: how many open vacancies ask for it and their share of all, how many are new in seven days and open to juniors, the stated salary in total and by level, the professions that ask for it (with the share of each profession's own vacancies) and the skills asked for along with it. Synonyms work: `k8s`, `postgres`, `power bi`. For developers of one language see `careerflow profession java`.

```bash
careerflow skill python
careerflow skill power bi --country ru
careerflow skill kubernetes --json
```

| Flag | Description |
|---|---|
| `--country kz\|ru` | Market: Kazakhstan (default) or Russia |
| `--json` | Output structured JSON |

### `careerflow city <name>`

Show one city: open vacancies and their share of the country, work formats, the stated salary next to the median of the whole country, every level, the professions wanted there and the skills asked for. The name works in any language; the city itself says which market it is in. There are pages for 20 cities of Kazakhstan and 21 of Russia, `careerflow cities --top 30` lists the largest cities with vacancies.

```bash
careerflow city almaty
careerflow city нижний новгород
careerflow city astana --json
```

| Flag | Description |
|---|---|
| `--json` | Output structured JSON |

### `careerflow salaries [profession]`

Without a profession: all professions and languages side by side in the market's own currency, the best paid first, each with at least five stated salaries. `--level` compares them at one level, in `--json` too; `--place` needs a profession, and the default place from the settings is not applied.

Show monthly salary spread (`p25`, `median`, `p75`) separated by currency, optionally filtered by `--place` and `--level`, plus how many open postings state a salary. Without `--level` a second table shows every level from junior to lead: open postings and the median, where at least five state one. A posting for "junior/middle" is in both rows, one that names no level is in none.

```bash
careerflow salaries                    # all professions side by side
careerflow salaries --level senior --country ru
careerflow salaries ml
careerflow salaries da --level middle --offer 650k   # is this offer normal?
careerflow salaries da --place kz --level middle
careerflow salaries da --json
careerflow salaries be --csv
careerflow salaries ml --md
```

| Flag | Description |
|---|---|
| `--place kz\|remote` | Filter salary distribution by place |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter salary distribution by seniority level |
| `--offer AMOUNT` | Compare a monthly sum (`650k`, `200k₽`, `$2k`) with the same salaries: below, within or above their middle half. In `--json` it is `offer`; not with `--csv` and `--md` |
| `--csv` | Output RFC 4180 CSV to stdout |
| `--md` | Output Markdown table to stdout |
| `--json` | Output structured JSON |

### `careerflow salary-trend [profession]`

Track daily monthly-salary quantiles (`p25`, `median`, `p75`, `min_sample=5`) and salary-transparency share (`with_salary_pct`) over 7–365 days. Supports `--level`, `--currency` (`KZT`, `USD`, `RUB`, `EUR`), `--days`, `--country`, `--md`, and `--json`.

```bash
careerflow salary-trend ds --days 90
careerflow salary-trend --level junior --currency KZT --md
```

### `careerflow breakdown <dimension> [profession]`

Track daily market composition and share deltas across `level`, `experience`, `work_format`, `eligibility`, `city`, or `source` over 7–365 days. Supports `--days`, `--country`, `--md`, and `--json`.

```bash
careerflow breakdown work_format --days 60
careerflow breakdown level ds --md
```

### `careerflow velocity [profession]`

Inspect daily hiring velocity: open, new, closed vacancies, net inflow/outflow, median vacancy lifespan (`median_days_open`, `min_sample=5`), and unique hiring companies over 7–365 days. Supports `--days`, `--country`, `--md`, and `--json`.

```bash
careerflow velocity ds --days 30
careerflow velocity --country ru --json
```

For weekly top-hiring-company history with week-over-week changes, pass `--weekly [--weeks 8]` to `careerflow companies`.

### `careerflow report [profession ...]`

Generate a shareable IT market report in Markdown (`--md`), self-contained single-file HTML with inline SVG trend charts (`--html` / `-o report.html --open`), or structured JSON (`--json`). Supports comparing multiple roles (`report ds ml`) and markets (`--country kz,ru` or `--country all`).

```bash
careerflow report ds ml --md
careerflow report ds --country kz,ru -o market-report.html --open
```

### `careerflow compare-cities <city1> <city2> [...]`

Compare 2–6 cities side by side: open vacancies, market share, office/hybrid/remote split, monthly salary medians (`min_sample=5`), and top skills. Accepts EN/RU/KK city names and slugs, plus `--profession`, `--level`, `--source`, `--country`, `--csv`, `--md`, and `--json`.

```bash
careerflow compare-cities almaty astana shymkent --profession ds
careerflow compare-cities moscow spb kazan --country ru --md
```

### `careerflow market [profession]`

Print open-vacancy snapshot, 30-day Braille trend chart, top skills, and profession breakdown. Supports `--place kz|remote`, `--level junior|junior-1-3|middle|senior|lead`, `--days N` (default `30`), and `--json`.

```bash
careerflow market
careerflow market da --place kz --level junior --days 30
careerflow market ml --level middle --json
```

### `careerflow juniors`

Entry-level IT market summary for Kazakhstan: open counts, easiest entry professions, junior skills, salaries, and top employers.

```bash
careerflow juniors
careerflow juniors --experience 1-3     # include 1–3 yrs postings on hh.kz
careerflow juniors --json
```

### `careerflow professions` & `careerflow profession <name>`

```bash
careerflow professions [--json]         # list the 20 tracked professions with open counts, delta, and aliases, and the languages
careerflow profession da [--json]       # detailed single-profession report with sources breakdown, close professions and web link
```

`profession` also names up to three professions whose vacancies ask for the same skills: what is in common and what is left to learn (`related` in `--json`).

---

## Skill match, learning plan & courses

### `careerflow match [skills]`

Rank all 20 professions by your skills on the market of `--country` (or of your settings) and show the top profession's missing skills. A skill that was not recognised is named, with the one it may be a misspelling of. The last line is the command that lists the vacancies of that profession.

`--resume` sends the file to the site, which reads the skills and the profession in it and does not keep it. Skills named in the command are added to them; with `--json` they are in `resume`.

```bash
careerflow match "python, sql, docker"
careerflow match "python, sql, docker" --save        # also save skills to config.toml
careerflow match --resume cv.pdf                     # take the skills from a resume: PDF, DOCX or TXT
careerflow match --from-profile                      # use skills from your latest saved account session
careerflow match "php, laravel" --country ru
careerflow match "python, sql" --json
```

### `careerflow roadmap [session_id]`

Show your ordered learning plan (`POST /recommendation/learning-path`), next step with its first free course, `+N vacancies`, hours, ready-vacancies summary, and progress tracking. Supports `en`, `ru`, and `kk` via `--lang` or `config.toml`.

```bash
careerflow roadmap                                   # latest saved session
careerflow roadmap a1b2c3d4                          # specific session ID or unique prefix
careerflow roadmap --done "power bi"                 # mark step done & show updated ready-vacancies impact
careerflow roadmap --undone "power bi"               # unmark step
careerflow roadmap --profession ds                   # view or switch target profession
careerflow roadmap --pace 5                          # 3, 5, or 10 h/week for target dates (0 clears)
careerflow roadmap --remind                          # enable Monday Telegram reminder (--no-remind disables)
careerflow roadmap --json
```

### `careerflow courses <skill>`

Up to three courses for a skill in your language: where each is, how long it takes, what it costs and its address, if it is known. Several skills can be named at once, with a comma or "and" between them; `--json` then says in `skill` which one a course is for.

```bash
careerflow courses "power bi"
careerflow courses "power bi" --free
careerflow courses sql --json
```

### `careerflow history`

List your saved recommendation runs (`en`/`ru`/`kk`).

```bash
careerflow history [--limit 12] [--json]
```

### `careerflow learn`

Print direct links to interactive browser SQL and Python practice on `careerflow.live/learn`.

```bash
careerflow learn
```

---

## Account, applications & Telegram

### `careerflow login`, `careerflow logout`, `careerflow whoami`

Device-code sign-in via browser — passwords are never entered in the terminal, and tokens are kept in the OS keyring (with owner-only `credentials.json` fallback). `careerflow whoami` also shows your active skills and their source (account profile vs `config.toml`).

```bash
careerflow login [--no-browser] [--device-name "Work Laptop"]
careerflow whoami [--json]
careerflow logout
```

### `careerflow apply <url-or-N ...>` & `careerflow applications` (alias `apps`)

Add one or more vacancies to your applications tracker by 1-based number, range (`1-3`), or full `https://` URL, then list, inspect conversion stats, export, update, or delete tracked entries (`en`/`ru`/`kk`).

```bash
careerflow apply 2 --note "Sent tailored CV"
careerflow apply 1 3-5 --note "Batch apply" [--json]
careerflow apply "https://hh.kz/vacancy/123456" [--status applied] [--note "Referred"] [--json]
careerflow applications [--status applied|interview|offer|rejected|no_response] [--json]
careerflow apps stats [--json]
careerflow apps export -o applications.csv        # also .json, .md
careerflow applications update <id-prefix> [--status STATUS] [--reason skills|experience|english|other|unknown] [--note TEXT] [--json]
careerflow applications delete <id-prefix>
```

### `careerflow telegram [status|link|unlink]`

Manage `@careerflow_live_bot` chat linking for Monday reminders (`en`/`ru`/`kk`).

```bash
careerflow telegram                     # check link status
careerflow telegram link [--no-browser] # generate deep link and open Telegram
careerflow telegram unlink              # disconnect reminders
```

### `careerflow ask "<question>"`

Ask the CareerFlow career assistant using your own LLM API key from environment variables (`GEMINI_API_KEY` / `GOOGLE_API_KEY` or `ANTHROPIC_API_KEY`).

```bash
careerflow ask "Which skill opens the most Data Analyst vacancies for me?"
careerflow ask "..." --provider gemini|anthropic --session <id> --deep --json
```

---

## Configuration, shell completions & local files

### `careerflow init`, `careerflow doctor`, `careerflow commands` (aliases `cmds`, `help`), `careerflow mcp`

```bash
careerflow init [--country kz|ru] [--lang en|ru|kk] [--place all|country|remote]
careerflow doctor [--json]                        # check CLI version, MCP extra, API latency, auth, and skills source
careerflow commands [command] [--all] [--json]    # live offline catalog of every command; flags from 100 columns or with --all
careerflow mcp                                    # run stdio MCP server (requires careerflow-cli[mcp])
careerflow mcp install claude-code|claude-desktop|cursor|codex [--mode auto|uvx|local] [--project] [--dry-run] [--json]
careerflow mcp uninstall claude-code|claude-desktop|cursor|codex [--project] [--dry-run] [--json]
```

See [docs/MCP.md](MCP.md) for all 23 MCP tools and client configuration snippets.

### `careerflow config`

View or update local defaults stored in `~/.config/careerflow/config.toml` (`%APPDATA%\careerflow\config.toml` on Windows):

```bash
careerflow config
careerflow config --country kz --lang ru --place country --skills "python, sql, docker"
careerflow config --add-skills "pytorch, airflow"
careerflow config --rm-skills "excel"
careerflow config --sync-skills                   # copy skills from signed-in account profile to config.toml
careerflow config --api-url http://127.0.0.1:8000
careerflow config --reset
```

### `careerflow update` (alias `upgrade`)

Check PyPI for a newer release, auto-detect how `careerflow-cli` was installed (`uv tool`, Scoop, `pipx`, `pip`, or editable), and upgrade in place. Launching `careerflow` interactively also shows a startup update prompt when a newer version is available (with options to update immediately and restart, skip once, or skip until the next release).

```bash
careerflow update                       # check PyPI and prompt to upgrade
careerflow update --yes                 # upgrade without confirmation prompt
careerflow update --check               # check only, do not install
careerflow update --check --json        # machine-readable version & installer info
```

### `careerflow mcp`

Start a stdio MCP server for Claude Code, Claude Desktop, Cursor, Codex and other MCP clients (no login needed for market data). Requires the optional `[mcp]` extra (`uv tool install "careerflow-cli[mcp]"` or `uvx --from "careerflow-cli[mcp]" careerflow mcp`). Clients and tools: [MCP.md](MCP.md).

```bash
careerflow mcp
uvx --from "careerflow-cli[mcp]" careerflow mcp
```

### `careerflow completion powershell | bash | zsh`

Generate native tab-completion scripts, built from the CLI itself, covering all subcommands, flags, profession aliases, sources, and saved search names (read dynamically from `searches.json`).

```powershell
# PowerShell (add to $PROFILE):
careerflow completion powershell | Out-String | Invoke-Expression
```

```bash
# Bash (add to ~/.bashrc):
eval "$(careerflow completion bash)"

# Zsh (add to ~/.zshrc):
eval "$(careerflow completion zsh)"
```

Files stored in the config directory:

| File | Purpose |
|---|---|
| `config.toml` | Default language, place, API URL, and saved skills |
| `last_vacancies.json` | Numbered cache from the last `vacancies` / `new` listing for `careerflow open <N>` and `careerflow apply <N>` |
| `searches.json` | Named saved searches from `careerflow search save` |
| `seen_vacancies.json` | Seen vacancy IDs per saved search (`new`, `digest --mark-seen`, MCP `saved_searches`; max 2000 per search) |
| `agent_seen.json` | Bucketed seen vacancy URLs shared by `vacancies --exclude-seen`/`--mark-seen`/`--seen-bucket`, `careerflow seen`, and MCP `manage_seen` |
| `update_check.json` | 24-hour cache of the latest PyPI release version and optional skipped version |
| `credentials.json` | Owner-only fallback token store if OS keyring is unavailable |

---

## Professions & aliases

All 23 tracked professions resolve case-insensitively by English name, slug, Russian/Kazakh name, or short alias:

| Canonical name | Russian | Kazakh | Short aliases |
|---|---|---|---|
| Machine Learning Engineer | ML-инженер | ML инженері | `ml`, `mle` |
| AI Engineer | AI-инженер | AI инженері | `ai`, `llm engineer` |
| System Analyst | Системный аналитик | Жүйелік аналитик | `sa` |
| Embedded Engineer | Embedded-разработчик | Embedded әзірлеуші | `embedded`, `firmware`, `fpga` |
| Data Scientist | Специалист по Data Science | Data Science маманы | `ds`, `data science` |
| Data Engineer | Инженер данных | Деректер инженері | `de` |
| Data Analyst | Аналитик данных | Деректер аналитигі | `da`, `bi` |
| Business Analyst | Бизнес-аналитик | Бизнес-аналитик | `ba` |
| Product Manager | Продакт-менеджер | Өнім менеджері | `pm`, `product` |
| Project Manager | Проджект-менеджер | Жоба менеджері | `proj`, `project` |
| UI/UX Designer | UI/UX-дизайнер | UI/UX дизайнері | `ux`, `ui`, `ui/ux`, `designer` |
| QA Engineer | QA-инженер | QA инженері | `qa`, `tester`, `тестировщик` |
| Mobile Developer | Мобильный разработчик | Мобильді әзірлеуші | `mobile`, `android`, `ios` |
| Frontend Developer | Фронтенд-разработчик | Фронтенд-әзірлеуші | `fe`, `frontend`, `фронтенд` |
| Full-stack Developer | Fullstack-разработчик | Fullstack-әзірлеуші | `fs`, `fullstack` |
| Backend Developer | Бэкенд-разработчик | Бэкенд-әзірлеуші | `be`, `backend`, `бэкенд` |
| 1C Developer | Программист 1С | 1С бағдарламашысы | `1c`, `1с` |
| Cloud Engineer | Облачный инженер | Бұлттық инженер | `cloud`, `devops`, `sre` |
| Security Engineer | Специалист по информационной безопасности | Ақпараттық қауіпсіздік маманы | `sec`, `security`, `infosec`, `иб` |
| System Administrator | Системный администратор | Жүйелік әкімші | `sysadmin`, `сисадмин` |
| IT Support Specialist | Специалист техподдержки | Техникалық қолдау маманы | `support`, `helpdesk`, `техподдержка` |
| Solutions Architect | Архитектор решений | Шешімдер сәулетшісі | `architect` |
| Software Engineer | Инженер-программист | Бағдарламалық инженер | `se`, `swe`, `dev`, `developer`, `разработчик` |

Developers of one language are accepted wherever a profession is, for example `careerflow profession java` or `careerflow vacancies --profession c++`. They are already counted inside Backend Developer and Software Engineer, and a vacancy naming two languages is in both, so do not add them up:

| Language | Russian | Kazakh | Short aliases |
|---|---|---|---|
| Java Developer | Java-разработчик | Java әзірлеушісі | `java` |
| Python Developer | Python-разработчик | Python әзірлеушісі | `python`, `django` |
| Go Developer | Go-разработчик | Go әзірлеушісі | `go`, `golang` |
| C# Developer | C#-разработчик | C# әзірлеушісі | `c#`, `csharp`, `.net`, `dotnet` |
| PHP Developer | PHP-разработчик | PHP әзірлеушісі | `php` |
| C++ Developer | C++-разработчик | C++ әзірлеушісі | `c++`, `cpp` |

---

## Supported cities, formats & levels

- **Kazakhstan cities (`--city`, default `--country kz`)** — accepted in English, Russian, or Kazakh (case-insensitive): `astana` (`астана`), `almaty` (`алматы`), `shymkent` (`шымкент`), `karaganda` (`караганда`, `қарағанды`), `atyrau`, `aktau`, `aktobe`, `kostanay`, `pavlodar`, `oskemen` (`усть-каменогорск`, `өскемен`), `oral` (`уральск`), `semey`, `taraz`, `petropavl` (`петропавловск`), `kokshetau`, `kyzylorda`, `taldykorgan`, `turkestan`, `zhezkazgan`, `ekibastuz`, `temirtau`, `konaev`, `rudny`, `zhanaozen`, `balkhash`, `satpayev`, `stepnogorsk`, `ridder`.
- **Russia cities (`--city`, with `--country ru`)** — accepted in English, Russian, or Kazakh (case-insensitive): `moscow` (`москва`, `мск`), `saint-petersburg` (`spb`, `спб`, `питер`), `novosibirsk` (`нск`), `yekaterinburg` (`екб`), `kazan`, `nizhny-novgorod` (`нн`), `chelyabinsk`, `samara`, `omsk`, `rostov-on-don`, `ufa`, `krasnoyarsk`, `voronezh`, `perm`, `volgograd`, `krasnodar`, `saratov`, `tyumen`, `tomsk`, `innopolis`, `kaliningrad`, `izhevsk`, `irkutsk`, `vladivostok`, `khabarovsk`, `yaroslavl`, `tula`, `ryazan`, `penza`, `ulyanovsk`, `barnaul`, `taganrog`, `belgorod`, `kaluga`, `tver`, `ivanovo`, `zelenograd`, `orenburg`, `lipetsk`, `tolyatti`, `naberezhnye-chelny`, `cheboksary`, `kemerovo`, `sochi`, `stavropol`, `astrakhan`, `vladimir`, `smolensk`, `kirov`, `obninsk`.
- **Work formats (`--format`)** — `office`, `hybrid`, `remote`.
- **Eligibility (`--eligibility`)** — `kz`, `worldwide`, `kz_listed` (KZ) or `ru`, `worldwide`, `ru_listed` (RU).
- **Seniority levels (`--level`)** — `junior`, `junior-1-3`, `middle`, `senior`, `lead`.

---

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Success, also when no vacancy matches the filters |
| `1` | The server did not answer or refused, a sign-in is needed or has expired, or a file could not be written |
| `2` | A mistake in the command (unknown profession/place, out-of-range `--limit`/`open <N>`, no skills for `--fit`, `--hide-applied` without a sign-in, no AI key), or `careerflow` alone without a terminal |
| `130` | Interrupted by user (`Ctrl+C`) |

Errors and hints about them are printed to stderr, so stdout holds only the answer. Redirected output is UTF-8 on every system.
