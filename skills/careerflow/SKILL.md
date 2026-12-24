---
name: careerflow
description: "Query Kazakhstan (KZ) and Russia (RU) IT job-market data (updated daily) via CareerFlow MCP or CLI: vacancies, skill-gap fit, role briefs, trends, salaries, and velocity."
---

Daily-updated IT job-market data for `KZ` (default) and `RU` from `careerflow.live` (`hh.kz`/`hh.ru`, `freehire.me`, `himalayas.app`, `remoteok.com`). Market tools need no login; tracking needs `careerflow login`.

## Question -> tool routing (prefer MCP)

| Question | Tool |
| --- | --- |
| Role dossier (open, 7d new, salaries, skills, cities, sources) | `role_brief` |
| Compare 2-6 roles | `compare_professions` |
| Skill match, readiness counts & top missing skills (`skills` optional) | `match_skills_to_vacancies` |
| What-if: "if I learn X and Y, how many jobs unlock?" | `what_if_skills` |
| Search vacancies (city, format, eligibility, level, `since`, `min_salary`, `exclude`, `dedupe`) | `search_vacancies` |
| City & remote breakdown (city counts + formats/salaries/skills) | `get_cities_breakdown` |
| Compare 2-6 cities (open, formats, salaries, skills) | `compare_cities` |
| Market snapshot & trend | `market_overview` |
| Daily open-vacancy trend & % change for one role (7-90d) | `profession_trend` |
| Daily demand share & pp change for skills (7-90d) | `skill_trend` |
| Top rising (>=+1 pp) and falling (<=-1 pp) skills | `rising_skills` |
| Monthly salary quantiles & transparency trend (7-365d) | `salary_trend` |
| Daily share trend (`level`/`experience`/`work_format`/`eligibility`/`city`/`source`) | `market_breakdown_trend` |
| Daily hiring velocity (new/closed/net) | `hiring_velocity` |
| Weekly top hiring companies & WoW change (1-52w) | `top_companies_weekly` |
| One skill: demand, pay, roles | `skill_brief` |
| Top skills only | `top_skills` |
| Salary percentiles only (`p25`/`median`/`p75`/`n`) | `salary_stats` |
| Saved skills, market & search names | `get_my_profile` |
| Saved CLI searches & unseen new vacancies | `saved_searches` |
| Mark/unmark/list/clear shown URLs | `manage_seen` |
| Track/update or list applications (only on explicit request) | `track_application`, `list_applications` |

CLI fallback: `careerflow <cmd> --json` (`compare-cities`, `salary-trend`, `breakdown`, `velocity`, `companies --weekly`, `report`, `me`, `roi`, `digest`, `show`, `apply`). Run `careerflow commands <cmd> --json` offline. Setup: [`references/setup.md`](references/setup.md).

## Conventions & rules

- **Country**: default `KZ`. On Russian cities (`Moscow`, `SPb`, `Kazan`, `Novosibirsk`, `Yekaterinburg`) or RUB, pass `country="RU"`.
- **Aliases**: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `proj`, `ux`, `mobile`, `fe`, `fs`, `be`, `1c`, `cloud`/`devops`, `sec`, `sysadmin`, `support`, `architect`, `se`. Languages: `java`, `python`, `go`, `c#`, `php`, `c++` (part of `be`/`se` and overlapping: never sum).
- **Filters**: KZ `kz|worldwide|kz_listed`, RU `ru|worldwide|ru_listed` (never mix). Formats: `office|hybrid|remote`. Levels: `junior|junior-1-3|middle|senior|lead`. Place: `country|remote` (`in_country`). Ready: `missing_max=1`.
- **Accuracy & trends**: cite `updated`, `days_counted`/`comparable_days`, salary `n`, URLs, shown vs total/ready (`matched_count` <= `missing_max`; `counts.missing_0/1/2_3` buckets; `page_aggregates` page-only). Keep currencies separate; search `with_salary` includes hourly, `salary_stats` is month/annual only. Medians need `min_sample=5`; trends over `days=N` need `comparable_days >= N` — if `insufficient_history=True`, state it and never extrapolate.
- **Rows & seen**: all sources (`hh` included) return extracted fields (absent = unknown; no descriptions; never scrape `hh`). `exclude_seen=True` skips shown URLs (`False` for stats). Mark final-answer URLs via `manage_seen(action="mark")`. CLI `seen` and MCP share `agent_seen.json`; saved searches use their own store. Limit: 240 GET/min/IP.
- **With `career-ops`**: `career-ops` scores postings & apps; CareerFlow gives KZ/RU market data.
