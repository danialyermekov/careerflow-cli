---
name: careerflow
description: Query daily-updated Kazakhstan (KZ) and Russia (RU) IT job-market data via CareerFlow MCP or CLI. Use for IT vacancy search (country, role, city, work format, eligibility, level, salary), skill-gap fit, single-role briefs, city breakdowns, salary percentiles (KZT/RUB/USD/EUR), saved searches, and profession comparisons.
---

Daily-updated Kazakhstan (`KZ`, default) and Russia (`RU`) IT job-market data from `careerflow.live` (`hh.kz`/`hh.ru`, `freehire.me`, `himalayas.app`, `remoteok.com`). Market tools require no login; `track_application`, `list_applications`, and `hide_applied` use `careerflow login`.

## 1-question -> 1-tool routing (prefer MCP when connected)

Pick the single best MCP tool instead of chaining exploratory `market_overview` calls:

| User intent | Call this tool first |
| --- | --- |
| Full analytics for **one** role (demand, juniors, salary, skills, cities, sources) | `role_brief` |
| Side-by-side comparison of **2-6** roles | `compare_professions` |
| Best matching jobs for candidate skills (or saved profile when `skills` omitted) | `match_skills_to_vacancies` |
| Filtered vacancy search (city, remote, salary, keyword, source) | `search_vacancies` |
| City & remote-bucket distribution (office/hybrid/remote, medians) | `get_cities_breakdown` |
| Market-wide snapshot or overall trend | `market_overview` |
| Top skills list only | `top_skills` |
| Salary percentiles only (`p25`, `median`, `p75`, `n`) | `salary_stats` |
| User's saved skills, default country, and saved search names | `get_my_profile` |
| Check saved CLI searches for newly posted vacancies | `saved_searches` |
| Mark/list/clear shown vacancy URLs to avoid repeats | `manage_seen` |
| Track or update an application (only on explicit user confirmation) | `track_application` / `list_applications` |

### CLI fallback (`--json`)

Use `careerflow ... --json` when MCP is unavailable or for `me`, `roi`, `companies`, `digest`, `show`, `apply`, and file exports (`-o out.csv --append`). Run `careerflow commands <cmd> --json` (offline) for exact flags. For installation or MCP setup, see [`references/setup.md`](references/setup.md).

## Domain rules

- **Country auto-routing**: default is `country="KZ"`. When the user mentions any Russian city (`Moscow`, `Москва`, `SPb`, `СПб`, `Kazan`, `Novosibirsk`, `Yekaterinburg`, `Innopolis`, etc.) or Russia/RUB, pass `country="RU"` immediately on the first call.
- **Profession aliases**: `da`, `ds`, `de`, `ba`, `ml`, `qa`, `pm`, `proj`, `ux`, `mobile`, `fe`, `fs`, `be`, `1c`, `cloud` (`devops`), `sec`, `sysadmin`, `support`, `architect`, `se`.
- **Eligibility**: KZ -> `kz`, `worldwide`, `kz_listed`. RU -> `ru`, `worldwide`, `ru_listed`. Never mix `kz` eligibility with `country="RU"` or `ru` with `country="KZ"`.
- **Formats & levels**: `office | hybrid | remote`; `junior | junior-1-3 | middle | senior | lead`.
- **Readiness bar**: `missing_max=1` means the candidate can apply now. Omit `skills` in `match_skills_to_vacancies` to auto-use the user's saved profile/config skills.

## Output & compliance rules

- **Cite exact market coverage**: state the `updated` date, sample size `n` for salary percentiles, and both shown and total/ready counts (e.g. "shown 10 of 52 ready vacancies") so page size is never confused with market total. Keep currencies (`KZT`, `RUB`, `USD`, `EUR`) separate; do not fabricate medians when `groups` is empty.
- **Respect `hh` boundaries**: `source="hh"` (`hh.kz`/`hh.ru`) rows are strictly title, company, original URL, and aggregates. Never scrape `hh` pages or send `hh` descriptions to third-party services.
- **Rate limit**: 240 GET/min per IP on `/market/*`; avoid per-vacancy loops.
- **Seen & applied hygiene**: `exclude_seen=True` by default; pass `exclude_seen=False` for market analysis or full listings. Call `manage_seen(action="mark", urls=[...])` only with URLs included in your final answer. Call `track_application` only when the user explicitly confirms they applied or asks to track/update.
