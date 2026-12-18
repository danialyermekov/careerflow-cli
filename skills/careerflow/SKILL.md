---
name: careerflow
description: Query live Kazakhstan (KZ) and Russia (RU) IT job-market data via CareerFlow MCP or CLI. Use for IT vacancy search (country, role, city, work format, eligibility, level, salary), skill-gap fit and skill ROI, salary percentiles (KZT/RUB/USD/EUR), city or company breakdowns, and profession comparisons.
---

Live Kazakhstan (`KZ`, default) and Russia (`RU`) IT job-market data from `careerflow.live` (aggregating `hh.kz`/`hh.ru`, `freehire.me`, `himalayas.app`, and `remoteok.com`). Read-only market queries require no login.

## Choosing MCP vs CLI

1. **Prefer the `careerflow` MCP server** when connected for fast, structured queries (all 6 market tools accept optional `country`: `"KZ"` default or `"RU"`):
   - `market_overview` — market counts, in-country vs remote split, 7-day new count, sources, top professions/skills.
   - `search_vacancies` — filter by `country`, `profession` (single or comma-separated, e.g. `"ds, ml"`), `city`, `work_format`, `eligibility`, `level`, `query`, `salary_only`, `place`, `source`, `limit`, `exclude_seen` (default `True`), `mark_seen`, `seen_bucket`, `hide_applied`.
   - `top_skills` — most demanded skills across the market or one profession.
   - `salary_stats` — monthly `p25`, `median`, `p75` per currency (`KZT`, `RUB`, `USD`, `EUR`) with sample size `n`.
   - `compare_professions` — 2 to 6 professions side by side (includes `updated`, `p25`/`median`/`p75`, `with_salary`, sources, top skills in one call).
   - `match_skills_to_vacancies` — readiness counts, top missing skills, and best matching vacancies for a candidate's skills (supports `country`, comma-separated `profession`, `exclude_seen`, `seen_bucket`, `hide_applied`).
   - `manage_seen` — manage local seen-vacancy buckets (`action`: `"mark"`, `"unmark"`, `"list"`, `"clear"`; optional `bucket`).
   - `track_application` — track a vacancy as `applied` (or update status/note/reason) in the user's account; requires `careerflow login`.
   - `list_applications` — inspect the user's tracked applications and funnel stats; requires `careerflow login`.
2. **Use the `careerflow` CLI with `--json`** when MCP is unavailable, or for workflows outside the MCP tools (pass `--country ru` for Russia, or configure permanently with `careerflow config --country ru`):
   - Weekly personal snapshot: `careerflow me --skills "python, sql" --city astana --json`
   - Next-skill marginal impact: `careerflow roi ds --skills "python, sql" --json`
   - City & work-format breakdown: `careerflow cities ds --country ru --json`
   - Top hiring companies: `careerflow companies ds --country ru --place country --json`
   - Saved searches, daily digest, exports (`-o file.csv --append`), and application tracking (`digest`, `search`, `new`, `apply`, `apps`).
   - Run `careerflow commands <cmd> --json` (offline) whenever you need exact flags or choices instead of guessing.
   - If `careerflow` is not installed globally, prefix with `uvx --from careerflow-cli careerflow ...`. If installation or MCP setup is needed, read [`references/setup.md`](references/setup.md).

## Domain conventions

- **Country (`KZ` | `RU`)**: default is `KZ`. Pass `country="RU"` in MCP tools or `--country ru` in CLI for the Russian market. Note that Russia market data is collected incrementally, so empty or small initial counts right after launch are expected, not an error.
- **Profession aliases**: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `proj`, `ux`, `mobile`, `fe`, `fs`, `be`, `1c`, `cloud` (`devops`), `sec`, `sysadmin`, `support`, `architect`, `se`.
- **Eligibility**:
  - Kazakhstan (`country="KZ"`): `kz` (in Kazakhstan: `astana`, `almaty`, `shymkent`, `karaganda`, ...), `worldwide` (remote worldwide), `kz_listed` (remote explicitly listing Kazakhstan).
  - Russia (`country="RU"`): `ru` (in Russia: `moscow`, `saint-petersburg`, `novosibirsk`, `yekaterinburg`, `kazan`, `innopolis`, ...), `worldwide` (remote worldwide), `ru_listed` (remote explicitly listing Russia).
  - Do not mix cross-country eligibility (e.g. `eligibility="kz"` with `country="RU"` returns an error).
- **Work formats**: `office`, `hybrid`, `remote`. **Levels**: `junior`, `junior-1-3`, `middle`, `senior`, `lead`.
- **Readiness bar**: `missing_max=1` means the candidate already meets all or all-but-one listed skills and can apply now. Combine `match_skills_to_vacancies` (or `vacancies --fit --missing-max 1`) with `careerflow roi` to show both immediate targets and the highest-leverage next skill to learn.

## Rules and completion criteria

- **Report exact live figures**: cite the `updated` date, sample size `n` for salary percentiles, and direct vacancy URLs returned by CareerFlow. Keep currencies (`KZT`, `RUB`, `USD`, `EUR`) separate; report "too few postings" rather than interpolating when `groups` is empty.
- **Respect `hh` boundaries**: treat `source="hh"` (`hh.kz` and `hh.ru`) rows as title, company, original link, and aggregates only; do not scrape `hh.kz`/`hh.ru` pages or pass `hh` vacancy descriptions to third-party services.
- **Stay within rate limits**: `careerflow.live` allows 240 GET/min per IP to `/market/*`. Batch queries instead of looping one call per vacancy.
- **Seen tracking (avoid repeats)**: `search_vacancies` and `match_skills_to_vacancies` skip already-seen URLs by default (`exclude_seen=True`). Pass `exclude_seen=False` for market analysis or when the user asks to see all postings including previously shown ones. When presenting a shortlist of vacancies to the user, call `manage_seen(action="mark", urls=[...], bucket=...)` with the exact URLs you included in your final answer (avoid `mark_seen=True` on intermediate exploratory calls so you do not hide postings the user never saw).
- **Application tracking (`applied`)**: call `track_application` ONLY when the user explicitly confirms they applied or asks to track/update a vacancy. If it returns an auth error, ask the user to run `careerflow login` once in their terminal.
- **Verify coverage**: before answering a job-search request, confirm you checked the requested country/city/format/eligibility filters and returned clickable original links plus the top missing skills when candidate skills were provided.
