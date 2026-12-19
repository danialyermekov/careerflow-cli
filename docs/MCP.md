# MCP server and Agent Skill

`careerflow mcp` is a stdio MCP server for the IT job markets of Kazakhstan and Russia. Market tools need no sign-in. Application tools work after `careerflow login`. Market tools take `country`: `"KZ"` (default) or `"RU"`.

## Connect a client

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

From version 0.5.1 the CLI can write these settings itself: `careerflow mcp install claude-code` (or `claude-desktop`, `cursor`, `codex`).

## Tools

- `market_overview` — open counts, KZ/RU vs remote split, 7-day new count, sources, top professions, and top skills
- `role_brief` (0.5.1+) — single-turn dossier for one profession: open counts, 7d new, salaries with `n`, top 10 skills, sources, and top cities (with `top_cities_note`)
- `search_vacancies` — search by profession (single or comma-separated aliases), city, work format, eligibility, level, text query, salary, source, plus toggleable `exclude_seen` / `seen_bucket` and `hide_applied`
- `match_skills_to_vacancies` — server-side full-market matching (`POST /market/vacancies/match`): readiness counts, top missing skills, and best matching vacancies (with `exclude_seen` / `seen_bucket` / `hide_applied`)
- `compare_professions` — side-by-side comparison of 2–6 professions
- `top_skills` — most demanded skills across the market or one profession
- `salary_stats` — monthly `p25` / `median` / `p75` by currency (`KZT`/`RUB`/`USD`/`EUR`), filterable by place and level
- `get_cities_breakdown` (0.5.1+) — server open counts per city plus sampled work-format split, salaries, top skills, and `top_cities_note`
- `get_my_profile` (0.5.1+) — read saved local defaults (country, language, place, saved skills, saved search names; no secrets)
- `saved_searches` (0.5.1+) — list saved CLI searches or check unseen new vacancies across them
- `manage_seen` — mark, unmark, list, or clear locally seen vacancy buckets (`agent_seen.json`, shared with `careerflow seen`)
- `track_application` — add or update an application (`applied`, `interview`, `offer`, `rejected`, `no_response`) when signed in via `careerflow login`
- `list_applications` — inspect tracked applications and funnel summary when signed in via `careerflow login`

## Data limits

Responses carry no vacancy descriptions. All sources, hh.kz and hh.ru included, return the same extracted fields: title, company (omitted when empty), link, city, work format, level (`junior`/`middle`/`senior`/`lead`), salary, date, skills and how they match yours. Skills are extracted automatically, so check the original posting before applying.

## Agent Skill

```bash
npx skills add danialyermekov/careerflow-cli
```

Or copy `skills/careerflow/` into your agent's skills folder (`~/.claude/skills/`, `~/.codex/skills/`, `~/.gemini/config/skills/` or `.cursor/skills/`). The [skill](../skills/careerflow/SKILL.md) tells the agent which tool answers which question, and to state sample sizes, dates and currencies.
