---
name: careerflow
description: Query live Kazakhstan IT job-market data via CareerFlow MCP or CLI. Use for IT vacancy search (role, city, work format, eligibility, level, salary), skill-gap fit and skill ROI, salary percentiles (KZT/USD/EUR), city or company breakdowns, and profession comparisons in Kazakhstan and remote roles open to KZ.
---

Live Kazakhstan IT job-market data from `careerflow.live` (aggregating `hh.kz`, `freehire.me`, `himalayas.app`, and `remoteok.com`). Read-only market queries require no login.

## Choosing MCP vs CLI

1. **Prefer the `careerflow` MCP server** when connected for fast, structured read-only queries:
   - `market_overview` — market counts, KZ vs remote split, 7-day new count, sources, top professions/skills.
   - `search_vacancies` — filter by `profession` (single or comma-separated, e.g. `"ds, ml"`), `city`, `work_format`, `eligibility`, `level`, `query`, `salary_only`, `place`, `source`, `limit`.
   - `top_skills` — most demanded skills across the market or one profession.
   - `salary_stats` — monthly `p25`, `median`, `p75` per currency (`KZT`, `USD`, `EUR`) with sample size `n`.
   - `compare_professions` — 2 to 6 professions side by side (includes `updated`, `p25`/`median`/`p75`, `with_salary`, sources, top skills in one call).
   - `match_skills_to_vacancies` — readiness counts, top missing skills, and best matching vacancies for a candidate's skills (supports comma-separated `profession`, e.g. `"ds, ml"`).
2. **Use the `careerflow` CLI with `--json`** when MCP is unavailable, or for workflows outside the 6 read-only MCP tools:
   - Weekly personal snapshot: `careerflow me --skills "python, sql" --city astana --json`
   - Next-skill marginal impact: `careerflow roi ds --skills "python, sql" --json`
   - City & work-format breakdown: `careerflow cities ds --json`
   - Top hiring companies: `careerflow companies ds --place kz --json`
   - Saved searches, daily digest, exports (`-o file.csv --append`), and application tracking (`digest`, `search`, `new`, `apply`, `apps`).
   - Run `careerflow commands <cmd> --json` (offline) whenever you need exact flags or choices instead of guessing.
   - If `careerflow` is not installed globally, prefix with `uvx --from careerflow-cli careerflow ...`. If installation or MCP setup is needed, read [`references/setup.md`](references/setup.md).

## Domain conventions

- **Profession aliases**: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `proj`, `ux`, `mobile`, `fe`, `fs`, `be`, `1c`, `cloud` (`devops`), `sec`, `sysadmin`, `support`, `architect`, `se`.
- **Eligibility for Kazakhstan candidates**:
  - `kz` — vacancy located in Kazakhstan (cities: `astana`, `almaty`, `shymkent`, `karaganda`, etc.).
  - `worldwide` — remote role open worldwide.
  - `kz_listed` — remote role explicitly listing Kazakhstan.
- **Work formats**: `office`, `hybrid`, `remote`. **Levels**: `junior`, `junior-1-3`, `middle`, `senior`, `lead`.
- **Readiness bar**: `missing_max=1` means the candidate already meets all or all-but-one listed skills and can apply now. Combine `match_skills_to_vacancies` (or `vacancies --fit --missing-max 1`) with `careerflow roi` to show both immediate targets and the highest-leverage next skill to learn.

## Rules and completion criteria

- **Report exact live figures**: cite the `updated` date, sample size `n` for salary percentiles, and direct vacancy URLs returned by CareerFlow. Keep currencies (`KZT`, `USD`, `EUR`) separate; report "too few postings" rather than interpolating when `groups` is empty.
- **Respect `hh.kz` boundaries**: treat `source="hh"` rows as title, company, original link, and aggregates only; do not scrape `hh.kz` pages or pass `hh.kz` vacancy descriptions to third-party services.
- **Stay within rate limits**: `careerflow.live` allows 240 GET/min per IP to `/market/*`. Batch queries instead of looping one call per vacancy.
- **Verify coverage**: before answering a job-search request, confirm you checked the requested city/format/eligibility filters and returned clickable original links plus the top missing skills when candidate skills were provided.
