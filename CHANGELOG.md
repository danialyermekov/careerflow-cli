# Changelog

All notable changes to `careerflow-cli` are documented in this file.

## [Unreleased]

- MCP (`search_vacancies`, `match_skills_to_vacancies`): move page-scoped `sources` and `with_salary` to `page_aggregates` and move `seen_skipped` / `applied_skipped` / `marked_seen` / `seen_bucket` to `filters`; keep `aggregates` strictly for full-selection server fields (`top_missing_skills`, plus root `sources` translated via `source_name` and `with_salary` including hourly postings when provided by the server; `salary_stats.with_salary` excludes hourly).
- MCP (`match_skills_to_vacancies`): rename `counts` buckets to `all`, `missing_0`, `missing_1`, `missing_2_3` (removing ambiguous `almost`/`matched`), return applied `missing_max`, and drop duplicate `scanned` field.
- MCP (`get_cities_breakdown`, `salary_stats`, `role_brief`, `compare_professions`) & CLI (`cities`): align city salary counting with the server rule (month/annual period, non-empty currency, amount > 0), separate hourly postings into `sample_hourly` (`hourly` in CLI JSON), enforce `MIN_SALARY_SAMPLE = 5` per currency before reporting medians, and include `min_sample_per_currency: 5`.
- MCP (`salary_stats`, `get_cities_breakdown`, `search_vacancies`, `match_skills_to_vacancies`) & CLI (`vacancies --json`): propagate `updated` from the server root response (`null` when absent).
- MCP: expose JSON Schema `enum` hints (derived from shared constants) for `country`, `work_format`, `eligibility`, `level`, `source`, `action`, `status`, `reason`, and `place` while preserving case-insensitive and synonym normalization at runtime (verified on `mcp` 1.x and 2.x).
- MCP: format unknown-profession and missing-skills errors with valid profession aliases/names directly instead of telling agents to run CLI commands (auth errors still mention `careerflow login`).
- MCP (`market_overview`, `compare_professions`): remove duplicate `kz`/`ru` count field in favor of `in_country`.
- CLI (`doctor`): display both account profile skills count and `config.toml` skills count alongside which source is used for `--fit` (using the same resolution helper as `--fit`), and report when the account profile cannot be loaded without failing `doctor`.
- CLI & MCP (`skill_label`): fix capitalization for `MLOps`, `MongoDB`, `XML`, `A/B testing`, `BPMN`, `UML`, `JSON`, `SOAP`, `VPN`, `ITIL`, `TCP/IP`, `Android`, and 24 additional real skills observed in the KZ and RU markets (`NoSQL`, `BigQuery`, `ClickHouse`, `gRPC`, `IAM`, `ISO 27001`, `OWASP`, `PMP`, `RabbitMQ`, `SAP`, `SIEM`, `SOC`, `UX research`, `VMware`, etc.).
- MCP: return canonical filter values for vacancy `level` (`junior`/`middle`/`senior`/`lead` instead of `Jun`/`Mid`/`Sen`; CLI tables keep compact abbreviations), omit empty `company` fields, and add `top_cities_note` to `role_brief` and `get_cities_breakdown`.
- Docs (`SKILL.md`, `COMMANDS.md`, `MCP.md`): document that `vacancies --exclude-seen`/`--mark-seen`/`--seen-bucket`, `careerflow seen`, and MCP `manage_seen` share `agent_seen.json` while saved searches (`new`, `digest --mark-seen`, MCP `saved_searches`) use `seen_vacancies.json`; document that `--dedupe` skips postings with an empty company.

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

[Unreleased]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.1...HEAD
[0.5.1]: https://github.com/danialyermekov/careerflow-cli/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.4.2...v0.5.0
[0.4.2]: https://github.com/danialyermekov/careerflow-cli/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/danialyermekov/careerflow-cli/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/danialyermekov/careerflow-cli/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/danialyermekov/careerflow-cli/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/danialyermekov/careerflow-cli/releases/tag/v0.1.0
