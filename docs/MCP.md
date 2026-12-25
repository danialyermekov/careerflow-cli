# MCP server and Agent Skill

`careerflow mcp` is a stdio MCP server for the IT job markets of Kazakhstan and Russia. Market tools need no sign-in. Application tools work after `careerflow login`. Market tools take `country`: `"KZ"` (default) or `"RU"`.

## Connect a client

### Remote HTTP (no Python required, read-only market tools)

Endpoint: `https://careerflow.live/mcp` (Streamable HTTP, no authentication).

- **claude.ai / ChatGPT**: add custom MCP connector `https://careerflow.live/mcp`.
- **Claude Code**: `claude mcp add --transport http --scope user careerflow https://careerflow.live/mcp`
- **Cursor** (`~/.cursor/mcp.json`): `{"mcpServers": {"careerflow": {"url": "https://careerflow.live/mcp"}}}`

Both the remote HTTP endpoint and local `careerflow mcp` stdio server register the same read-only market functions via `careerflow_cli.mcp_readonly`.

### Local stdio (`uvx`)

**Claude Code**

```bash
claude mcp add --scope user careerflow -- uvx --from "careerflow-cli[mcp]" careerflow mcp
```

**Claude Desktop** (`claude_desktop_config.json`), **Cursor** (`~/.cursor/mcp.json` or `.cursor/mcp.json`) and other stdio clients:

```json
{
  "mcpServers": {
    "careerflow": {
      "command": "uvx",
      "args": ["--from", "careerflow-cli[mcp]", "careerflow", "mcp"]
    }
  }
}
```

**Codex** (`~/.codex/config.toml`):

```toml
[mcp_servers.careerflow]
command = "uvx"
args = ["--from", "careerflow-cli[mcp]", "careerflow", "mcp"]
```

If you installed it with `uv tool install "careerflow-cli[mcp]"`, the command is `careerflow` with the argument `mcp`.

From version 0.5.1 the CLI can write these settings itself: `careerflow mcp install claude-code` (or `claude-desktop`, `cursor`).

## Tools

- `market_overview` — open counts (`open`, `in_country`, `remote`), 7-day new count, sources, top professions, and top skills
- `role_brief` (0.5.1+) — single-turn dossier for one profession: open counts, 7d new, salaries with `n`, top 10 skills, sources, top cities (with `top_cities_note`), and `related_professions`: up to three close by skills, with `shared` and `to_learn`
- `search_vacancies` — search by profession (single or comma-separated aliases), city, work format, eligibility, level, text query, `salary_only`, `min_salary`, `exclude`, `since`, `dedupe`, source, plus toggleable `exclude_seen` / `seen_bucket` and `hide_applied`. Returns `updated`, full-selection `aggregates` (`sources` mapped via `source_name`, `with_salary` including hourly postings; omitted when client-side `min_salary`/`exclude`/`dedupe` narrows the pool), page-scoped `page_aggregates`, and `filters` (`seen_skipped`, `applied_skipped`, `marked_seen`, `deduped_skipped`, `seen_bucket`)
- `match_skills_to_vacancies` — server-side full-market matching (`POST /market/vacancies/match`): `updated`, `counts` (`all`, `missing_0`, `missing_1`, `missing_2_3`), `ready_count` (`missing_0 + missing_1`), `matched_count` (passing `missing_max`) alongside applied `missing_max`, full-selection `aggregates` (`top_missing_skills`, plus server `sources` mapped via `source_name` and `with_salary` including hourly postings; both omitted when `missing_max` is above 3 or `dedupe=True`), `page_aggregates`, and `filters` (supports `since`, `min_salary`, `exclude`, `dedupe`, `exclude_seen`, `seen_bucket`, `hide_applied`)
- `what_if_skills` — simulate adding 1+ skills (`add_skills`) to your current stack (`skills`, optional -> saved profile) via two server `/market/vacancies/match` calls; returns exact before/after `exact`/`ready`/`matched` counts, deltas, and compact newly unlocked vacancies (no descriptions)
- `compare_professions` — side-by-side comparison of 2–6 professions (`open`, `in_country`, `remote`, 7d new, juniors, salaries, sources, top 5 skills)
- `top_skills` — most demanded skills across the market or one profession
- `profession_trend` — daily open-vacancy trend, `%` change, and 7-day new count for one profession (`days=7..90`, returns `days_counted`, `breaks` (days when a source was added or the counting rules changed), `comparable_days`, and `insufficient_history` when comparable days `< 2` or open `< 5`)
- `skill_trend` — daily vacancy share and percentage-point (`change_pp`) trend for specified skills (`days=7..90`, optional profession, `min_sample=5`)
- `rising_skills` — top rising (`>= +1.0 pp`) and falling (`<= -1.0 pp`) skills matching the website & Telegram digest rule (`days=7..90`, `min_sample=5`, `insufficient_history` guard)
- `salary_stats` — monthly `p25` / `median` / `p75` by currency (`KZT`/`RUB`/`USD`/`EUR`), in total and for every level (`levels`), filterable by place and level (includes `updated`, `min_sample_per_currency: 5`; `with_salary` counts month/annual postings only and excludes hourly)
- `skill_brief` — one skill by name or synonym: open vacancies that ask for it and their share, 7-day new, juniors, salaries with `n` in total and by level, the professions that ask for it (`share_pct` of each profession's own vacancies) the skills asked for along with it and up to three free courses (`free_courses`, in the language `lang`)
- `salary_trend` — daily monthly-salary quantiles (`p25`/`median`/`p75`, `min_sample=5`) and salary-transparency share over `days=7..365` (optional profession, level, currency)
- `market_breakdown_trend` — daily open counts and share deltas across `level`, `experience`, `work_format`, `eligibility`, `city`, or `source` (`days=7..365`, optional profession)
- `hiring_velocity` — daily open, new, closed vacancies, net flow, median vacancy lifespan (`median_days_open`, `min_sample=5`), and unique hiring companies (`days=7..365`)
- `top_companies_weekly` — weekly top hiring companies over `weeks=1..52` with open count, week-over-week change, salary transparency count, and top professions
- `get_cities_breakdown` (0.5.1+) — `updated`, server open counts per city plus sampled work-format split, month/annual `sample_with_salary` (with separate `sample_hourly`), `sample_salaries` (only when `n >= 5` per currency, `min_sample_per_currency: 5`), top skills, and `top_cities_note`
- `compare_cities` — compare 2-6 cities side by side (open count, market share, office/hybrid/remote split, month/annual salary medians with `min_sample_per_currency: 5`, top 5 skills, top roles, and sources)
- `get_my_profile` (0.5.1+) — read saved local defaults (country, language, place, saved skills, saved search names; no secrets)
- `saved_searches` (0.5.1+) — list saved CLI searches or check unseen new vacancies across them
- `manage_seen` *(maintenance)* — mark, unmark, list, or clear locally seen vacancy buckets (`agent_seen.json`, shared with `careerflow seen`). Works as before; no new features planned.
- `track_application` *(maintenance)* — add or update an application (`applied`, `interview`, `offer`, `rejected`, `no_response`) when signed in via `careerflow login`. Works as before; no new features planned.
- `list_applications` *(maintenance)* — inspect tracked applications and funnel summary when signed in via `careerflow login`. Works as before; no new features planned.

## Professions and languages

Wherever a tool takes a profession it also takes a language: `java`, `python`, `go`, `c#`, `php`, `c++`. These vacancies are part of Backend Developer and Software Engineer, and one that names two languages is in both, so do not add the numbers up. In the local server this needs 0.5.4 or newer; the remote one has it already. [All names and aliases](COMMANDS.md#professions--aliases).

## Response contract

Every MCP tool's response key structure is locked by snapshot tests in `tests/test_mcp_contract.py`. Field renames or removals happen **only** in a minor release (`0.X.0`) and must be documented in `CHANGELOG.md`; patch releases (`0.X.Y`) only fix bugs or add optional keys.

## Data limits

Responses carry no vacancy descriptions. All sources, hh.kz and hh.ru included, return the same extracted fields: title, company (omitted when empty), link, city, work format, level (`junior`/`middle`/`senior`/`lead`), salary, date, skills and how they match yours. Skills are extracted automatically, so check the original posting before applying.

## Agent Skill

```bash
npx skills add danialyermekov/careerflow-cli
```

Or copy `skills/careerflow/` into your agent's skills folder (`~/.claude/skills/`, `~/.codex/skills/`, `~/.gemini/config/skills/` or `.cursor/skills/`). The [skill](../skills/careerflow/SKILL.md) tells the agent which tool answers which question, and to state sample sizes, dates and currencies.
