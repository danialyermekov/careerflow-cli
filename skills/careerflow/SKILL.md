---
name: careerflow
description: Query daily-updated Kazakhstan (KZ) and Russia (RU) IT job-market data via CareerFlow MCP or CLI (vacancies, skill fit/ROI, salaries in KZT/RUB/USD/EUR, cities, companies, profession comparisons, application tracking).
---

IT job-market data for Kazakhstan (`KZ`, default) and Russia (`RU`), updated daily by `careerflow.live` (`hh.kz`/`hh.ru`, `freehire.me`, `himalayas.app`, `remoteok.com`). Market queries need no login.

## MCP vs CLI

1. **Prefer MCP** (all 6 market tools take `country="KZ"` default or `"RU"`):
   - `market_overview` — counts, in-country/remote, 7d new, sources, top professions/skills.
   - `search_vacancies` — `country`, `profession` (or `"ds, ml"`), `city`, `work_format`, `eligibility`, `level`, `query`, `salary_only`, `place`, `source`, `limit`, `exclude_seen` (default `True`), `mark_seen`, `seen_bucket`, `hide_applied`.
   - `top_skills` — top skills by share (%) and open count.
   - `salary_stats` — monthly `p25`/`median`/`p75` + `n` per currency (`KZT`, `RUB`, `USD`, `EUR`).
   - `compare_professions` — 2–6 professions side by side with `updated`, salaries, sources, top skills.
   - `match_skills_to_vacancies` — readiness counts, top missing skills, best matches (`missing_max=1` default).
   - `manage_seen` — `mark` / `unmark` / `list` / `clear` local seen buckets.
   - `track_application` / `list_applications` — track/update/list applications (requires `careerflow login`).
2. **Use CLI (`--json`)** when MCP is unavailable or for `me`, `roi`, `cities`, `companies`, `digest`, `search`, `new`, `seen`, `commands <cmd> --json`, or exports (`-o file.csv --append`). Fallback without install: `uvx --from careerflow-cli careerflow ...`. Setup: [`references/setup.md`](references/setup.md).

## Conventions & rules

- **Countries**: `KZ` (`kz`, `kz_listed`, `worldwide`; `astana`, `almaty`, `shymkent`, ...) and `RU` (`ru`, `ru_listed`, `worldwide`; `moscow`, `saint-petersburg`, `kazan`, `novosibirsk`, `innopolis`, ...). Never mix cross-country eligibility; small/empty initial RU counts are expected.
- **Aliases**: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `proj`, `ux`, `mobile`, `fe`, `fs`, `be`, `1c`, `cloud`/`devops`, `sec`, `sysadmin`, `support`, `architect`, `se`.
- **Formats / levels**: `office|hybrid|remote`; `junior|junior-1-3|middle|senior|lead`. Readiness bar: `missing_max=1`.
- **Accuracy**: cite `updated`, salary sample `n`, and direct vacancy URLs; keep currencies separate; do not interpolate empty salary groups.
- **`hh` boundary**: for `source="hh"` (`hh.kz`/`hh.ru`) use only title, company, URL, and aggregates; never scrape or pass `hh` descriptions to third-party services.
- **Rate limit**: 240 GET/min per IP to `/market/*`; batch queries.
- **Seen**: `exclude_seen=True` by default; pass `exclude_seen=False` for market analysis or full listings. Call `manage_seen(action="mark", urls=[...])` only with the exact URLs included in your final answer.
- **Applications**: call `track_application` ONLY on explicit user confirmation/request; on auth error ask the user to run `careerflow login`.
