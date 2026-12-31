# Changelog

All notable changes to `careerflow-cli` are documented in this file.

## [Unreleased]

## [0.5.6] - 2027-01-01

- `careerflow --help` fits about one screen: the main commands with a description, the others by name, in the language of the settings.
- `vacancies --help` and `search save --help` list the options in groups, and a mistake no longer prints all of them.
- `vacancies --fit` names the missing skills in an 80-column window, and a long company name takes two lines at most.
- `match` ends with the command that lists the vacancies of the best profession.
- A misspelt option or skill gets a suggestion, a global option after the command is shown in its place, and a missing argument names its values.
- Without a sign-in, `roadmap`, `applications`, `apply`, `history` and `telegram` say so instead of speaking of an expired token.
- `commands` leaves the flags out of a window under 100 columns (`--all` shows them), and `compare` leaves out rows without any number.
- `search sync` no longer deletes local searches after a sign-in to another account, and keeps a search saved while it was running.
- `apply --status/--note` updates a vacancy that is already tracked, and MCP `track_application` with only a note no longer resets the status to `applied`.
- `export --append` keeps the `;` delimiter of the file and refuses a file without an `id` or `url` column. Text that a spreadsheet would run as a formula is escaped.
- `--min-salary` takes `500 000`, `500,000` and `500к`; an unclear number such as `1.5` without `k` or `m` is an error.
- `mcp install` reads settings with a BOM and keeps symlinks and file permissions.
- Skills match the names of the site: T-SQL counts as MS SQL Server, PySpark as Spark, .NET as C#.
- Hourly pay no longer enters the monthly medians of `me` and `roi`, and `report --days 90` works.
- `new --watch` goes on after a network error, and `--hide-applied` warns when the applications could not be loaded.
- `roadmap --json` and `config --sync-skills --json` print JSON for an empty result too, Ctrl+C leaves `init` cleanly, and a damaged `credentials.json` is copied before it is replaced.

## [0.5.5] - 2026-12-25

- `match --resume cv.pdf` takes the skills from a resume (PDF, DOCX or TXT), and `--save` keeps them for the other commands.
- `match`, its tab in the terminal app and `ask` rank professions on the market of your settings (`match --country ru` for another one); they always used Kazakhstan. The plan and its vacancy counts follow the market the match was made on.
- `match` and the terminal app say when a skill may be a misspelling (`raect (perhaps React)`) and when the ranking is only about the number of vacancies.
- Skills that cannot be used without another one bring it: React counts as JavaScript, HTML and CSS, Django as Python, MySQL as SQL. The site counts the same.
- `vacancies --sort salary`, the sorting of the terminal app and its `Ready ≤1` cover the whole market; they used to sort the page that was loaded. Several professions together are merged in the right order.
- `--exclude-seen`, `--hide-applied`, `--dedupe` and MCP `search_vacancies` read on until the page is full, so the second run of `vacancies --exclude-seen --mark-seen` is not empty.
- A vacancy counts as seen only after it was shown or written: a failed request or an unwritable file loses none.
- `market <role> --place/--level` and the Market tab show the salary of the same vacancies. `cities` counts each city over the whole market and, without filters, shows its juniors, median salary and the profession wanted most over every vacancy; `--csv` has new last columns, `sampled`, `junior`, `top_profession` and `median_basis` (`all` or `sample`). `compare` leaves junior figures out where they would not follow the filters.
- `courses --free` lists only free courses. `courses` takes several skills (`"python, sql"`) and shows the language, the length and the whole address of each course, and `skill` names the command.
- Errors go to stderr as plain text, and redirected output is UTF-8 on any Windows code page. **A script that read errors from stdout has to read stderr.**
- The terminal app no longer ends when Up or Page Up is pressed in an empty list, keeps no numbers of another filter or market after a slow or failed answer, and shows one half of the data when the other half did not load. `?` lists all keys.
- `seen mark 1 3-5` takes numbers and ranges of the last listing. Several programs can write the lists of seen vacancies at once. A search renamed on the site keeps its history.
- `logout` works without a network. The sign-in for careerflow.live is not sent to the server named in `CAREERFLOW_API_URL`.
- `update` knows `uvx` and environments made by `uv`, and says so when the version did not change.
- Settings and CSV files saved with a byte order mark (Notepad, Excel) are read correctly.
- `skills --trend` with `--place` or `--level`, and numbers outside the documented range, are refused instead of being silently changed. `new --watch` prints to the terminal only.
- `missing-max` above 3: when the list was not read to the end the total is shown as "at least" (`total_at_least` in `--json`).
- Shell completion is built from the CLI itself and offers every flag.
- `salaries` and `profession` show every level from junior to lead: how many vacancies are open and what they pay.
- New command `skill <name>`: how many open vacancies ask for a skill, in which professions, with which other skills, and what they pay in total and by level. In the terminal app the key `n` opens the same for any skill, with free courses; `1`-`3` open a course. MCP: `skill_brief`, with free courses in the language `lang`, and `levels` in `salary_stats`.
- `profession` and MCP `role_brief` name the professions closest by skills: what is in common and what is left to learn.
- New command `city <name>`: who is wanted in a city, with which skills, in what format, and what it pays next to the whole country.
- `salaries` without a profession compares all of them, for one `--level` if asked; also with `--json`, `--csv` and `--md`.
- `salaries [profession] --offer 650k` says where an offer stands among them: below, within or above the middle half, and how far from the median.
- A command the site does not know yet says so, instead of "Not Found".
- A job open in several cities is one vacancy that every city has: `--city` finds it in each, the list shows "Almaty +1", `show`, `--csv` and MCP name every city, `cities` counts it in both and its shares are of vacancies.
- A job you applied to is recognised when the employer publishes it again under a new id: `vacancies` writes `same job: applied` next to it, the terminal app marks it with `≈`, MCP returns `applied_to_same_job`. It is never hidden for that.
- The terminal app shows all five tabs from 48 columns on.
- A mistyped command gets a suggestion instead of the list of all commands, and a profession typed as a command the command to use. `doctor` and `breakdown` are translated in full; **`breakdown --md` prints its values in words ("no experience" for `none`)**, `--json` and `--csv` keep the names.
- `report`, `skills --trend`, `market` and `professions` measure a change from the first comparable day and show "—" (an empty `change_pp` in CSV, `null` in `professions --json` and MCP `market_overview`) while there is none; a change of the counting rules no longer reads as growth. The charts mark the days when a source was added or the rules changed.
- New cities: 6 in Kazakhstan and 25 in Russia, as on careerflow.live.
- `compare-cities` and MCP `compare_cities` count formats, salaries, skills and roles over every vacancy of a city; with a filter they use the newest ones and say so. Formats are shown as shares, and `hourly` is empty where the whole city was counted. **Two markets are no longer added up, because a remote job may be open to both: `total_open` is then empty and the new `open_by_country` has each.**
- "New for 7 days" is shown only after seven days were really counted. `skill` and `city` say how many of the open vacancies appeared in the last 7 days instead.
- A misspelt city, or a city of the other market, is named as the reason of an empty answer, with similar names, on stderr next to `--json` and `--csv`; MCP answers carry a `note`. `--place kz` next to the Russian market is refused.
- Mistakes in options are explained in the chosen language, and `careerflow commands` describes the commands in Russian and Kazakh.
- `init` speaks the language chosen first, asks again after a mistake instead of ending, understands names of several words ("data engineer, ml") and the options given before the command. It asks again for a city it does not know, and for another name when a saved search has it already. With options, `init` changes nothing when one of them is wrong, and `--json` has `replaced` when a saved search was written over.
- `show` compares with the skills the list was made for; its `--json` then has no `fit.skills_used`, because the list keeps only what matched. An empty search, `search run` included, no longer replaces the last list. `search save` says when it replaced a search, `config --rm-skills` when there was no such skill, `logout` when nobody was signed in.
- `careerflow` without a terminal ends with an error instead of starting the terminal app.
- The terminal app: the arrows and Enter work on the table from the start, a resized window is drawn to its new size, the help scrolls and fits a small one, the header never cuts a number, and pages open in the chosen market.
- `compare`, MCP `compare_professions` and `role_brief` show junior shares for languages too, and `null` instead of 0 where they are not known. Shell completion offers professions and cities to every command that takes them.

## [0.5.4] - 2026-12-24

- Developers by language: `java`, `python`, `go`, `c#`, `php` and `c++` work wherever a profession does, with their own vacancies, salaries, skills and history. Shell completion offers them too.
- `vacancies` and `me` lay the list out for the window: as many columns as fit, or two lines per vacancy below 72 columns. Salary, fit and age are never cut.
- Every command prints its tables, labels and hints in the chosen language, and `--lang` works after the command too. So do the `--md` and `--html` reports; `--json` and `--csv` keep their English keys.
- `me` against a server without skill matching sends `--min-salary` and `--exclude` too.
- When a filter finds nothing, the answer names the filters and a city with a similar name.
- `vacancies --sort fit` with a local feed no longer ends in a traceback.
- New: Ekibastuz, Temirtau and Konaev, and the other names of cities and professions that careerflow.live knows.
- The terminal app: readable charts with marked axes, tables that use the width they have, translated labels and footer, and a reason with "r: retry" in each panel when the server is out of reach. It needs Textual 5 or newer.
- `vacancies`, `search run`, `new`, `digest` and MCP `search_vacancies` / `saved_searches`: `--min-salary` and `--exclude` are applied by the server to the whole market instead of to the first page of results. Hourly rates no longer count towards `--min-salary`, as in the skill-fit commands.
- `--country ru` with `--min-salary`: the threshold is sent in roubles. It was sent in tenge, so `200k` asked the server for 1,000,000 ₽.
- Saved searches run the same query as `careerflow vacancies` (including skill fit), and `new`, `digest` and MCP `check_new` read back to the vacancies already seen (up to 200), so a day with more new vacancies than the search's `--limit` loses none.
- MCP `saved_searches`: honours the search's `skills`, `missing_max`, `hide_applied` and `dedupe`.
- `search save --missing-max 0` keeps the zero.
- `search sync`: one list of saved searches here and in your account on careerflow.live. Search names may have spaces and any letters.
- `companies` counts every open posting of the market. **`--limit` is now the number of companies** (1-50, like `--top`), not the number of sampled postings, and `--json` has no `sampled`.
- `whatif` and MCP `what_if_skills`: the unlocked vacancies are only those that did not fit before the new skills.
- Trends stay available when one collection in ten days was missed; `comparable_days` still shows how many were counted.
- When the server is slow to answer, the CLI says so after 5 seconds and on every new attempt (on stderr, also with `--json`). `--timeout SECONDS` gives up sooner.
- `match` names the skills it did not recognise and says so when none was.
- A tracked application is not sent twice when the server does not answer in time.
- A damaged `config.toml`, `searches.json` or seen list is copied to `<name>.bak` with a warning instead of being silently replaced, and files are written whole.
- Titles, companies and cities are printed as they are: square brackets in one no longer end a command or the terminal app in a traceback or vanish (`[Remote]`), and control characters from another site never reach the terminal.
- `--since` longer than 365 days and a closed pipe (`careerflow vacancies --json | head -1`) no longer end in a traceback.

## [0.5.3] - 2026-12-21

- `careerflow compare-cities <city1> <city2> [...]` & MCP `compare_cities`: compare 2–6 cities side by side across KZ and/or RU (auto-detects known KZ/RU cities when `--country`/`country` is omitted, or accepts explicit `city:kz`/`city:ru` suffixes; open vacancies, country market share, office/hybrid/remote split, monthly salary medians with `min_sample=5`, top skills, top roles, and sources; `--csv`/`--md`/`--json`).
- `careerflow report [profession ...]`: generate shareable IT market reports in Markdown (`--md`), self-contained single-file HTML with inline SVG trend charts (`--html` / `-o report.html --open`), or JSON (`--json`); supports comparing multiple roles (`report ds ml`) and markets side by side (`--country kz,ru` / `--country all`).
- `careerflow vacancies`: support optional local JSON vacancy feeds (`<config_dir>/local_vacancies.json`, `local_sources/*.json`, or `CAREERFLOW_LOCAL_VACANCIES`) with `--source <local_name>` and `--no-local` (never uploaded to remote APIs).
- MCP & CLI trends: add `profession_trend` (`careerflow trend`), `skill_trend`, and `rising_skills` (`careerflow rising`) with 7–90 day history, `±1.0 pp` rising/falling rules, `min_sample=5`, `days_counted`, and `insufficient_history` guards; update `skills/careerflow/SKILL.md` with trend routing and small-sample rules.
- MCP & CLI historical analytics: add `salary_trend` (`careerflow salary-trend`), `market_breakdown_trend` (`careerflow breakdown`), `hiring_velocity` (`careerflow velocity`), and `top_companies_weekly` (`careerflow companies --weekly`) backed by daily/weekly snapshots with `min_sample=5`, `days_counted`/`weeks_counted`, and `insufficient_history` guards.
- MCP & CLI (`what_if_skills` / `careerflow whatif <skills...>`): simulate adding skills to your stack via `/market/vacancies/match` and see exact before/after full-market counts and newly unlocked postings.
- MCP (`search_vacancies`, `match_skills_to_vacancies`): add `since` (`24h`/`3d`/`7d`/`2w`), `min_salary` (`500k`, `200k₽`, `$3k`), `exclude` (negative keywords), and `dedupe` (cross-board deduplication reporting `filters.deduped_skipped`), bringing MCP vacancy filters to parity with the CLI while omitting server-root `sources`/`with_salary` from `aggregates` whenever client-side filtering narrows the pool.
- MCP: extract shared read-only market tool registration into `careerflow_cli.mcp_readonly` (`create_readonly_mcp_server` / `register_readonly_market_tools`) so local stdio and hosted remote HTTP (`https://careerflow.live/mcp`) share one contract; add `packaging/mcp-registry/server.json` (remote + stdio) and document Remote MCP + `career-ops` pairing in `README.md`, `docs/MCP.md`, and `SKILL.md`.
- MCP: lock response key schemas for every tool in `tests/test_mcp_contract.py` (policy: field renames/removals only in minor releases with a `CHANGELOG.md` entry); mark application-tracking and seen tools (`track_application`, `list_applications`, `manage_seen`) as maintenance.
- CLI (`mcp install|uninstall codex`): add Codex support via `codex mcp add|remove` (with manual command and `~/.codex/config.toml` fallback snippet when `codex` is not on PATH), matching `docs/MCP.md`.
- CLI (`completion`): sync PowerShell, Bash, and Zsh completions with `init`, `show`, `vacancies --dedupe`, `digest --short`, `compare-cities`, `report`, `whatif`, `trend`, `rising`, `salary-trend`, `breakdown`, `velocity`, and `mcp install|uninstall` (`claude-desktop`, `cursor`, `claude-code`, `codex`, `--mode`).

## [0.5.2] - 2026-12-19

**MCP field names changed.** Scripts that read MCP responses need an update; AI clients pick up the new names themselves.

- `match_skills_to_vacancies`: `counts` is now `all`, `missing_0`, `missing_1`, `missing_2_3` (was `exact`, `one`, `almost`, `matched`); `scanned` is gone and the applied `missing_max` is returned.
- `search_vacancies` and `match_skills_to_vacancies`: `aggregates` describes every matching vacancy, so it no longer changes with `limit`. Numbers for the returned page are in `page_aggregates`; `seen_skipped`, `applied_skipped`, `marked_seen` and `seen_bucket` are in `filters`.
- `market_overview` and `compare_professions`: the duplicate `kz`/`ru` field is removed, use `in_country`.
- Vacancy `level` is `junior`, `middle`, `senior` or `lead`, the same values the filter takes; an empty `company` is left out.

Other changes:

- MCP and `careerflow vacancies --json` return `updated`, the day the data was collected.
- City breakdowns (`careerflow cities` and MCP) count monthly and annual salaries like `salary_stats`, show hourly pay separately and give a median only from 5 salaries per currency.
- MCP tool schemas list the allowed values; other letter case and synonyms still work. Unknown-profession errors list the valid names.
- `careerflow doctor` shows how many skills the account and the config hold and which ones `--fit` uses.
- Fixed the spelling of skill names such as MLOps, MongoDB, XML, BPMN and A/B testing.
- Docs: which commands share the seen-vacancies list, and why `--dedupe` skips postings without a company.

## [0.5.1] - 2026-12-19

- MCP: skills are matched against every open posting on the server, not only the loaded page, with exact ready and missing-skill counts.
- MCP: new tools `role_brief`, `get_cities_breakdown`, `get_my_profile` and `saved_searches`; shorter tool descriptions that use less of the model's context.
- `careerflow mcp install` and `mcp uninstall` set up the server in AI clients; `careerflow init` is a setup wizard.
- Faster start of the CLI and MCP server, one connection per MCP session, and a disk cache for public market data.
- `careerflow show <N>`, `apply` with several numbers or a range, `digest --short`, skill aliases, and `--dedupe` for the same vacancy on several boards.
- Fixed: `roi` and `me` label sample sizes honestly; the Agent Skill installs with `npx skills add`; special characters in titles no longer break the output.
- Docs: shorter README with the MCP server first, new demos, and the benchmark of web search against the MCP server.
- MCP: hh.kz and hh.ru postings now return the same fields as other sources (city, work format, level, salary, date, skills and fit). Descriptions are still never returned.

## [0.5.0] - 2026-12-19

- Russia's IT market: `--country KZ|RU` (and a saved default in config) across market, vacancy, salary, skill, company and city commands, a TUI country switch (`g`), a `country` parameter on every MCP tool, Russian cities, salaries in RUB and the `ru`/`worldwide`/`ru_listed` eligibility values.
- MCP server: application tracking and an optional seen-vacancies store; `salary_period`, queries over several professions, and `updated`/percentiles in comparisons.
- Installable Agent Skill for the CareerFlow MCP server and CLI, plus a reproducible Web Search vs CareerFlow MCP benchmark report.
- Several professions at once in `vacancies`, saved searches, `me`, `roi`, `companies` and `cities`.
- `careerflow last` replays the last listing; open postings by several numbers or a range; run a saved search with `search run`.
- New commands: `careerflow roi` (marginal impact of a skill), `careerflow cities` (city and work-format breakdown), `careerflow doctor` (self-diagnostics), `careerflow commands` (live command and flag catalog), `careerflow apps stats` and `apps export`.
- `--min-salary`, `-x/--exclude` and `--eligibility` filters across vacancies, saved searches, `me` and MCP; active skills in `whoami` and incremental skill flags in `config`.
- Distribution templates prepared under `packaging/homebrew/` (Homebrew tap formula) and `packaging/winget/` (WinGet v1.6.0 manifest), plus prominent `uvx --from careerflow-cli careerflow` quick-try in `README.md`.
- Read-only stdio MCP server (`careerflow mcp`) via optional extra `careerflow-cli[mcp]` for Claude Desktop, Cursor, and other MCP clients (6 tools: `market_overview`, `search_vacancies`, `top_skills`, `salary_stats`, `compare_professions`, `match_skills_to_vacancies`; strict title/company/url-only projection for `hh` postings).
- New `careerflow me` command: weekly personal market snapshot without login (matching count now vs 7 days ago via `published_after`, top missing skills, top 5 new postings by fit, and median monthly salary per currency, with `--json` and `--md`).
- Display optional vacancy `eligibility` reason (`kz` -> `KZ`, `worldwide` -> `World`, `kz_listed` -> `KZ listed`, localized in `en`/`ru`/`kk`) across CLI tables, TUI, and `--json`/`--csv`/`--md`/file exports; gracefully omitted on older API responses.

## [0.4.2] - 2026-12-18

- Interactive self-update prompt on `careerflow` startup: update immediately and restart, skip once, or skip until the next release (`en`/`ru`/`kk`).
- New `careerflow update` (alias `upgrade`) command with `--check`, `--yes`, `--json`, and automatic detection of `uv tool`, Scoop, `pipx`, `pip`, and editable installs.
- TUI `U` shortcut to install an available update and restart cleanly.

## [0.4.1] - 2026-12-18

- Documented upgrade commands for `uv`, `uvx`, Scoop, `pipx`, and `pip` in `README.md`.
- Accompanied the `careerflow login` browser confirmation fix on `careerflow.live` (`danialyermekov/careerflow#148`).

## [0.4.0] - 2026-12-18

- City (`--city`), work format (`--format office|hybrid|remote`), and full seniority (`--level junior|junior-1-3|middle|senior|lead`) filters across CLI and TUI (`c`, `w`, level pill).
- Vacancy export (`-o/--output` for `.csv`, `.json`, `.jsonl`, `.md` with `--append` deduplication), compact `Lvl`/`Place`/`Salary`/`Age` columns, `--since`, `--sort date|salary|fit`, `--hide-applied`, and `careerflow apply <N>` by listing number.
- New `careerflow digest` (morning summary), `careerflow companies` (hiring companies ranking), `careerflow skills --trend` (daily demand sparklines), filtered `salaries`/`compare` (`--place`, `--level`), source breakdowns, `--md` tables, and interactive stderr cold-start spinner.
- TUI `Ready <=1` filter (`f`), saved search picker (`S`), applied badges, localized table headers, and fixed language-switch layout clipping.
- Native shell tab completions (`careerflow completion powershell|bash|zsh`) and full command reference in `docs/COMMANDS.md`.

## [0.3.0] - 2026-12-18

- Server-side vacancy search (`-q`, `--source`, `--salary-only`), automatic pagination up to `--limit 200`, `careerflow open <N>`, and TUI search/source filtering.
- Profile skill fit across CLI and TUI: `matched/total` column, missing skills summary, `--skills`, `--fit`, and `--missing-max`.
- Saved searches (`careerflow search save|list|rm`), `careerflow new` (unseen postings cache), `--watch`, and OS desktop notifications (`--notify`).
- Market analytics commands: `careerflow compare`, `careerflow skills`, and `careerflow salaries` with `--json` and `--csv`.

## [0.2.0] - 2026-12-18

- Ordered learning plan in the TUI **Match** tab with next free course, `+N vacancies`, hours, ready-vacancies summary, and `d`/`D` progress marking.
- Localized personal commands (`roadmap`, `applications`, `history`, `whoami`, `telegram`, `courses`) in English, Russian, and Kazakh (`--lang` or `config.toml`).
- Daily PyPI update check with 24-hour cache, TUI footer banner, CLI stderr notice, and `CAREERFLOW_NO_UPDATE_CHECK=1` opt-out.
- Clear network and Render cold-start error messages without tracebacks.

## [0.1.1] - 2026-12-18

- Ordered `careerflow roadmap` matching `careerflow.live`: next step with free course, `--done`/`--undone` progress impact, `--pace 3|5|10`, and `--remind` Telegram reminders.
- Scoop package manifest (`bucket/careerflow.json`) and step-by-step installation guide.

## [0.1.0] - 2026-12-18

- Initial release of `careerflow-cli`: 5-tab interactive terminal dashboard (Market, Juniors, Vacancies, Match, Applications) and scriptable CLI commands powered by `careerflow.live`.

[Unreleased]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.6...HEAD
[0.5.6]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.5...v0.5.6
[0.5.5]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.4...v0.5.5
[0.5.4]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.3...v0.5.4
[0.5.3]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.2...v0.5.3
[0.5.2]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.1...v0.5.2
[0.5.1]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/danialyermekov/careerflow-cli/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/danialyermekov/careerflow-cli/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/danialyermekov/careerflow-cli/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/danialyermekov/careerflow-cli/releases/tag/v0.1.0
