---
name: careerflow
description: "Query Kazakhstan (KZ) and Russia (RU) IT job-market data (updated daily) via CareerFlow MCP or CLI: vacancy search, skill-gap fit, role briefs, city splits, salary percentiles, saved searches, and application tracking."
---

Daily-updated IT job-market data for `KZ` (default) and `RU` from `careerflow.live` (`hh.kz`/`hh.ru`, `freehire.me`, `himalayas.app`, `remoteok.com`). Market tools need no login; application tracking needs `careerflow login`.

## Question -> tool routing (prefer MCP)

| Question | Tool |
| --- | --- |
| Full analytics for one role (open, 7d new, salaries, skills, cities, sources) | `role_brief` |
| Compare 2-6 roles side by side | `compare_professions` |
| Skill match, readiness counts & top missing skills (`skills` optional -> uses saved profile) | `match_skills_to_vacancies` |
| What-if skill simulation ("if I learn X and Y, how many jobs unlock?") | `what_if_skills` |
| Search vacancies (city, format, eligibility, level, `since`, `min_salary`, `exclude`, `dedupe`) | `search_vacancies` |
| City & remote breakdown (server city counts + sampled formats/salaries/skills) | `get_cities_breakdown` |
| Overall market snapshot & trend | `market_overview` |
| Daily vacancy trend & % change for one role (30/90d) | `profession_trend` |
| Daily demand share & pp change for specific skills (30/90d) | `skill_trend` |
| Top rising (>= +1 pp) and falling (<= -1 pp) skills | `rising_skills` |
| Top skills list only | `top_skills` |
| Salary percentiles only (`p25`/`median`/`p75`/`n`) | `salary_stats` |
| User's saved skills, default market & saved search names | `get_my_profile` |
| Saved CLI searches & unseen new vacancies | `saved_searches` |
| Mark/unmark/list/clear shown URLs (`agent_seen.json`) | `manage_seen` |
| Track/update or list job applications (only on explicit user request) | `track_application`, `list_applications` |

CLI fallback: `careerflow <cmd> --json` (or `me`, `roi`, `companies`, `digest`, `show`, `apply`, `-o file.csv --append`). Run `careerflow commands <cmd> --json` offline for exact flags. Setup: [`references/setup.md`](references/setup.md).

## Conventions & rules

- **Country**: default `KZ`. On Russian cities (`Moscow`, `SPb`, `Kazan`, `Novosibirsk`, `Yekaterinburg`, `Innopolis`, etc.) or RUB, pass `country="RU"` first.
- **Aliases**: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `proj`, `ux`, `mobile`, `fe`, `fs`, `be`, `1c`, `cloud`/`devops`, `sec`, `sysadmin`, `support`, `architect`, `se`.
- **Filters**: KZ `kz|worldwide|kz_listed`, RU `ru|worldwide|ru_listed` (never mix). Formats: `office|hybrid|remote`. Levels: `junior|junior-1-3|middle|senior|lead`. Place: `country|remote` (field `in_country`). Ready: `missing_max=1`.
- **Accuracy & trends**: cite `updated`, `days_counted` / `comparable_days`, salary `n`, URLs, and shown vs total/ready counts (`matched_count` passes `missing_max`; `counts.missing_0/1/2_3` are buckets; `page_aggregates` is page-only). Keep currencies separate; search `with_salary` includes hourly, `salary_stats` is month/annual only; medians and trends require `min_sample=5` — if `insufficient_history=True` or `comparable_days < 7`, state that explicitly and never extrapolate noise on small samples.
- **Row fields**: every source, `hh` included, returns place, format, level, salary, date, skills and `fit` when known. An absent field means CareerFlow has no value, not that the posting lacks it. No descriptions: link to the posting; never scrape `hh`.
- **Seen & rate limit**: `exclude_seen=True` skips shown URLs (`False` for full market stats). Mark only final-answer URLs via `manage_seen(action="mark")`. CLI `seen` and MCP share `agent_seen.json`; saved searches use their own store. Limit: 240 GET/min/IP.
- **With `career-ops`**: `career-ops` scores individual postings & applications; CareerFlow supplies KZ/RU market data (salaries, skills, cities, trends).
