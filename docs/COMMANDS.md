# CareerFlow CLI — Full Command Reference

Complete reference of all commands, flags, TUI shortcuts, profession aliases, environment variables, and local files for `careerflow` (`careerflow-cli`).

- [Global flags & environment variables](#global-flags--environment-variables)
- [Interactive TUI (`careerflow`)](#interactive-tui-careerflow)
- [Vacancies, export & profile fit (`vacancies`, `open`)](#vacancies--profile-fit)
- [Saved searches & alerts (`search`, `new`, `digest`)](#saved-searches--alerts)
- [Market analytics (`market`, `compare`, `companies`, `skills`, `salaries`, `juniors`, `professions`, `profession`)](#market-analytics)
- [Skill match, learning plan & courses (`match`, `roadmap`, `courses`, `history`)](#skill-match-learning-plan--courses)
- [Account, applications & Telegram (`login`, `logout`, `whoami`, `applications`, `apply`, `telegram`, `ask`)](#account-applications--telegram)
- [Configuration, shell completions & local files (`config`, `completion`)](#configuration--local-files)
- [Professions & aliases](#professions--aliases)
- [Exit codes](#exit-codes)

---

## Global flags & environment variables

Global flags go **before** the subcommand (`careerflow --lang ru roadmap`):

| Flag | Description |
|---|---|
| `--version` | Show installed `careerflow` version and exit |
| `--lang en\|ru\|kk` | Override UI/output language (falls back to `config.toml`, default `en`) |
| `--api-url URL` | Override API base URL (default `https://careerflow.live`) |
| `--no-splash` | Skip the pixel `CF` splash screen when launching the TUI |
| `--no-color` | Disable ANSI colors (also respects `NO_COLOR`) |

Environment variables:

| Variable | Purpose |
|---|---|
| `CAREERFLOW_API_URL` | Default API base URL if `--api-url` and `config.toml` are unset |
| `CAREERFLOW_NO_UPDATE_CHECK=1` | Disable the daily PyPI release check (also auto-disabled when stdout/stderr is not a TTY) |
| `NO_COLOR=1` | Disable ANSI colors |
| `GEMINI_API_KEY` / `GOOGLE_API_KEY` | Gemini API key for `careerflow ask` (read from env only, never stored on disk) |
| `ANTHROPIC_API_KEY` | Anthropic API key for `careerflow ask` (read from env only, never stored on disk) |

---

## Interactive TUI (`careerflow`)

Run `careerflow` with no arguments (minimum terminal size `100×30`).

### `[1] MARKET` — Kazakhstan IT market overview

![Market tab](screenshots/tui-market.png)

### `[2] JUNIORS` — Entry-level roles & 1–3 yrs toggle

![Juniors tab](screenshots/tui-juniors.png)

### `[3] VACANCIES` — Server search, source filter & profile Fit column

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
| `l` | Global | Cycle interface language (`en` → `ru` → `kk`) and save to `config.toml` |
| `r` | Global | Clear in-memory cache and refresh live data |
| `?` | Global | Show keyboard shortcuts modal |
| `q` | Global | Quit |

---

## Vacancies & profile fit

### `careerflow vacancies`

Search and filter postings on the server, optionally compute profile fit (`matched/total` and missing skills), sort by fit, and filter by `--missing-max`. Numbers shown in the `#` column are cached locally for `careerflow open <N>`.

![CLI vacancies with fit](screenshots/cli-vacancies-fit.png)

```bash
careerflow vacancies [flags]
```

| Flag | Description |
|---|---|
| `-q, --query TEXT` | Server-side full-text search (up to 100 characters) |
| `--profession NAME` | Profession name, slug, or alias (`da`, `ml`, `qa`, `1c`, etc.) |
| `--place kz\|remote` | `kz` (`country`, `kazakhstan`) or `remote` |
| `--city CITY` | Filter by Kazakhstan city (`astana`, `almaty`, `shymkent`, `karaganda`, etc., EN/RU/KK) |
| `--format office\|hybrid\|remote` | Filter by work format (`office`, `hybrid`, or `remote`) |
| `--level junior\|junior-1-3\|middle\|senior\|lead` | Filter by seniority level |
| `--source hh\|freehire\|himalayas\|remoteok` | Filter by posting source |
| `--salary-only` | Server-side filter (`has_salary=true`) keeping only postings with a stated salary |
| `--skills "a, b"` | Explicit comma-separated skills for Fit (priority: `--skills` → signed-in profile → `config.toml`) |
| `--fit` | Sort results by skill match ratio (shorthand for `--sort fit`) |
| `--sort date\|salary\|fit` | Sort order: `date` (server default), `salary` (monthly KZT-equivalent), or `fit` |
| `--since PERIOD` | Keep postings published within `PERIOD` (e.g. `24h`, `3d`, `7d`, `2w`) |
| `--missing-max N` | Keep only postings with detected skills missing at most `N` skills (e.g. `1` = ready to apply) |
| `--hide-applied` | Hide vacancies already tracked in your Applications (requires `careerflow login`) |
| `--limit N` | Number of vacancies to fetch (`1`–`200`; paginated in 50-item server pages; default `15`) |
| `--urls` | Show full URL column instead of clickable titles |
| `-o, --output PATH` | Write vacancies to file (`.csv`, `.json`, `.jsonl`, or `.md`; inferred from extension or `--csv`/`--json`/`--md`) |
| `--append` | Append to existing `-o` file, automatically skipping duplicate vacancies by ID/URL |
| `--csv` | Output RFC 4180 CSV to stdout |
| `--md` | Output GitHub-flavored Markdown table to stdout |
| `--json` | Output structured JSON (includes `fit` per item and `top_missing` when skills are active) |

Examples:

```bash
careerflow vacancies -q "golang" --source hh --salary-only --since 7d --sort salary
careerflow vacancies --profession ml --place kz --limit 100
careerflow vacancies --profession da --skills "python, sql, excel" --fit --missing-max 1 --hide-applied
careerflow vacancies --profession da --place kz -o shortlist.csv
careerflow vacancies --profession ds --place kz -o shortlist.csv --append
careerflow vacancies --level junior --md
```

### `careerflow open <N>`

Open the N-th vacancy from the last `vacancies` or `new` output in your default browser.

```bash
careerflow open 1
careerflow open 3 --print-url           # print URL to stdout instead of opening a browser
```

---

## Saved searches & alerts

### `careerflow search save | list | rm`

Save reusable vacancy queries (accepts all `vacancies` filter flags) under a short name.

```bash
careerflow search save <name> [-q ...] [--profession ...] [--place ...] [--level ...] \
  [--source ...] [--salary-only] [--skills ...] [--fit] [--missing-max N] [--limit N]
careerflow search list [--json]
careerflow search rm <name>
```

### `careerflow new [name]`

Show only postings that have appeared since the previous run of that saved search. Seen vacancy IDs are stored in `seen_vacancies.json` (capped at 2000 IDs per search). Results are also cached for `careerflow open <N>`.

![CLI compare and new](screenshots/cli-compare-new.png)

```bash
careerflow new                          # check all saved searches
careerflow new da-kz                    # check one saved search
careerflow new da-kz --watch 300 --notify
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

### `careerflow digest`

One-screen morning summary combining live market counts (+ non-reconstructed daily delta and source split), new/ready (`<=1` missing skill) counts across all saved searches (read-only peek by default), and stale `applied` applications waiting without a reply when signed in.

```bash
careerflow digest
careerflow digest --stale-days 10
careerflow digest --mark-seen           # also mark saved-search results as seen
careerflow digest --json
```

---

## Market analytics

### `careerflow compare <prof1> <prof2> [prof3 ...]`

Compare two or more professions side by side: open vacancies, KZ/remote split, genuinely new vacancies in the last 7 days (excluding reconstructed baseline snapshots), junior share, median monthly salary, and top 5 skills.

```bash
careerflow compare da ds de
careerflow compare fe be fs --place kz --json
careerflow compare ml ds da --csv > compare.csv
careerflow compare da ds de --md
```

### `careerflow companies [profession]`

Rank hiring companies by open postings sampled from `/market/vacancies` (up to `--limit`, default `100`, max `200`), showing open count, postings with salary, top 4 skills per company, and sources.

```bash
careerflow companies da --place kz
careerflow companies --level junior --limit 200 --top 15
careerflow companies ml --md
careerflow companies da --csv
careerflow companies da --json
```

### `careerflow skills [profession]`

Show top skills in demand as horizontal bar charts (`charts.py` style) with vacancy share and open counts. Omit `profession` for the entire Kazakhstan IT market.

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

### `careerflow salaries <profession>`

Show monthly salary spread (`p25`, `median`, `p75`) separated by currency, optionally filtered by `--place kz|remote` and `--level junior|junior-1-3|middle|senior|lead`, plus how many open postings state a salary.

```bash
careerflow salaries ml
careerflow salaries da --place kz --level middle
careerflow salaries da --json
careerflow salaries be --csv
careerflow salaries ml --md
```

### `careerflow market [profession]`

Print open-vacancy snapshot, 30-day Braille trend chart, top skills, and profession breakdown.

```bash
careerflow market
careerflow market da --place kz --level junior --days 30
careerflow market ml --json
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
careerflow professions [--json]         # list all 20 tracked professions with open counts, delta, and aliases
careerflow profession da [--json]       # detailed single-profession report with web link
```

---

## Skill match, learning plan & courses

### `careerflow match [skills]`

Rank all 20 professions by your skills and show the top profession's missing skills.

```bash
careerflow match "python, sql, docker"
careerflow match "python, sql, docker" --save        # also save skills to config.toml
careerflow match --from-profile                      # use skills from your latest saved account session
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

Look up catalog courses for a skill (localized in `en`/`ru`/`kk`).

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

---

## Account, applications & Telegram

### `careerflow login`, `logout`, `whoami`

Device-code sign-in via browser — passwords are never entered in the terminal, and tokens are kept in the OS keyring (with owner-only `credentials.json` fallback).

```bash
careerflow login [--no-browser] [--device-name "Work Laptop"]
careerflow whoami [--json]
careerflow logout
```

### `careerflow apply <url-or-N>` & `careerflow applications` (alias `apps`)

Add a vacancy to your applications tracker either by its 1-based number from the last `vacancies`/`new` listing (`careerflow apply 2`) or by full `https://` URL, then list, update, or delete tracked entries by ID or unique prefix (`en`/`ru`/`kk`).

```bash
careerflow apply 2 --note "Sent tailored CV"
careerflow apply "https://hh.kz/vacancy/123456" [--status applied] [--note "Referred"] [--json]
careerflow applications [--status applied|interview|offer|rejected|no_response] [--json]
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

## Configuration & local files

### `careerflow config`

View or update local defaults stored in `~/.config/careerflow/config.toml` (`%APPDATA%\careerflow\config.toml` on Windows):

```bash
careerflow config
careerflow config --lang ru --place kz --skills "python, sql, docker"
careerflow config --api-url http://127.0.0.1:8000
careerflow config --reset
```

### `careerflow completion powershell | bash | zsh`

Generate native tab-completion scripts covering all subcommands, flags, profession aliases, sources, and saved search names (read dynamically from `searches.json`).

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
| `last_vacancies.json` | Numbered cache from the last `vacancies` / `new` listing for `careerflow open <N>` |
| `searches.json` | Named saved searches from `careerflow search save` |
| `seen_vacancies.json` | Seen vacancy IDs per saved search (max 2000 per search) |
| `update_check.json` | 24-hour cache of the latest PyPI release version |
| `credentials.json` | Owner-only fallback token store if OS keyring is unavailable |

---

## Professions & aliases

All 20 tracked professions resolve case-insensitively by English name, slug, Russian/Kazakh name, or short alias:

| Canonical name | Russian | Kazakh | Short aliases |
|---|---|---|---|
| Machine Learning Engineer | ML-инженер | ML инженері | `ml`, `mle`, `ai engineer` |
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

---

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Success |
| `1` | Network/API error, Render cold-start timeout, authentication required, or empty result error |
| `2` | Invalid arguments (unknown profession/place, out-of-range `--limit`/`open <N>`, missing skills for `--fit`, missing AI env key) |
| `130` | Interrupted by user (`Ctrl+C`) |
