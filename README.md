<!-- mcp-name: io.github.danialyermekov/careerflow-cli -->
<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/logo.svg" width="96" alt="CareerFlow logo">
</p>

<h1 align="center">CareerFlow: MCP server, Agent Skill and CLI</h1>

<p align="center">
  IT vacancies, salaries and in-demand skills in Kazakhstan and Russia,<br>
  for AI agents (Claude, Cursor, Codex) and for your terminal.<br>
  Free and open source. No API key, no account needed, no telemetry.
</p>

<p align="center">
  <a href="https://github.com/danialyermekov/careerflow-cli/actions/workflows/ci.yml"><img src="https://github.com/danialyermekov/careerflow-cli/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/careerflow-cli/"><img src="https://img.shields.io/pypi/v/careerflow-cli?color=22c55e" alt="PyPI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-a1a1aa" alt="Python 3.11+">
  <a href="https://github.com/danialyermekov/careerflow-cli/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-a1a1aa" alt="MIT license"></a>
</p>

<p align="center">
  <a href="#mcp-server">MCP server</a> · <a href="#agent-skill">Agent Skill</a> · <a href="#cli-and-terminal-dashboard">CLI</a> · <a href="#benchmark">Benchmark</a> · <a href="#по-русски">По-русски</a>
</p>

Open vacancies from hh.kz, hh.ru, freehire.me, Himalayas and Remote OK, collected every night by [careerflow.live](https://careerflow.live) and matched to your skills.

## MCP server

<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/demo-mcp.gif" width="960" alt="Claude Code with the CareerFlow MCP server: a question about ML vacancies in Moscow, two tool calls, then five vacancies with links and the three skills missing most">
</p>

### Remote MCP (no Python required)

Read-only market data endpoint: `https://careerflow.live/mcp` (Streamable HTTP, no API key or sign-in).

- **claude.ai** / **ChatGPT**: Settings -> Connectors / MCP -> add custom server URL `https://careerflow.live/mcp` (no authentication).
- **Claude Code**:
  ```bash
  claude mcp add --transport http --scope user careerflow https://careerflow.live/mcp
  ```
- **Cursor** (`~/.cursor/mcp.json`):
  ```json
  {
    "mcpServers": {
      "careerflow": {
        "url": "https://careerflow.live/mcp"
      }
    }
  }
  ```

### Local stdio MCP (`uvx`)

Use local stdio when you also want saved CLI searches, local seen buckets, or signed-in application tracking. Requires [uv](https://docs.astral.sh/uv/getting-started/installation/).

**Claude Code**

```bash
claude mcp add --scope user careerflow -- uvx --from "careerflow-cli[mcp]" careerflow mcp
```

**Claude Desktop, Cursor and other MCP clients**: add this to the client's MCP config.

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

### Pairing with `career-ops`

CareerFlow focuses on being the **KZ/RU market-data layer** for AI agents rather than duplicating application workflow tools. Pair it with [`career-ops`](https://github.com/santifer/career-ops): `career-ops` scores a specific posting and manages your resume/application pipeline, while CareerFlow supplies live market context (salary percentiles, skill frequency, city split, and demand trends).

Example prompt when both are connected:

> *Evaluate this Almaty Data Scientist role in `career-ops`, and check CareerFlow for the KZ median salary, how common Airflow and PyTorch are in KZ DS postings, and whether demand is rising.*

Then ask, for example:

- *Find ML vacancies in Moscow for Python, SQL, PyTorch, Docker and Git. Which skills am I missing?*
- *Compare Data Analyst, Data Scientist and Data Engineer in Kazakhstan: open vacancies, salaries, top skills.*
- *Show remote backend jobs with a salary that hire from Kazakhstan.*

The tools search vacancies, match skills, simulate learning new skills (`what_if_skills`), compare professions and cities (including KZ vs RU), track demand/salary/hiring trends, and give salary percentiles and top skills. [All tools, other clients and data limits](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/MCP.md).

## Agent Skill

Teaches an agent which CareerFlow tool to use and how to read the numbers. Works with Claude Code, Codex, Cursor, Gemini CLI and others:

```bash
npx skills add danialyermekov/careerflow-cli
```

Use it together with the MCP server, or with the CLI alone. Source: [`skills/careerflow/SKILL.md`](https://github.com/danialyermekov/careerflow-cli/blob/main/skills/careerflow/SKILL.md).

## CLI and terminal dashboard

<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/demo-cli.gif" width="960" alt="CareerFlow commands: vacancies with skill fit, profession comparison, salaries, top skills and profession match">
</p>

```bash
uvx --from careerflow-cli careerflow    # try it without installing
uv tool install careerflow-cli          # install, then run: careerflow
```

`careerflow` without arguments opens the dashboard:

<p align="center">
  <img src="https://raw.githubusercontent.com/danialyermekov/careerflow-cli/main/assets/demo-tui.gif" width="960" alt="CareerFlow dashboard: the market of Kazakhstan and Russia, profession match with a learning plan, ML vacancies in Moscow, openings for juniors">
</p>

Scoop, pipx, updating and removing: [install guide](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/INSTALL.md).

`careerflow` opens a full-screen dashboard: market, junior roles, vacancies, skill match and your applications. Every view is also a command, most with `--json`, `--csv` or `--md`:

```bash
careerflow vacancies --profession da --skills "python, sql, excel" --fit --missing-max 1
careerflow vacancies --country ru --city moscow --format hybrid --min-salary 200k
careerflow compare da ds de             # open vacancies, juniors, salaries, top skills
careerflow compare java python go       # developers by language: also c#, php, c++
careerflow compare-cities almaty astana moscow --profession ds   # cross-country city comparison
careerflow whatif airflow docker --profession de                 # simulate adding skills to your stack
careerflow trend ml --days 30           # daily demand trend (also: rising, salary-trend, velocity)
careerflow report ds ml -o report.html --open                    # shareable HTML / Markdown market report
careerflow skill kubernetes             # who asks for a skill, with what, and for what pay
careerflow city astana                  # who is wanted in a city and what it pays next to the country
careerflow salaries --level middle      # all professions side by side
careerflow salaries ml --country ru     # p25, median, p75 with sample size
careerflow match "python, sql, excel"   # which professions fit you
careerflow match --resume cv.pdf        # the same, with the skills of your resume
careerflow roadmap                      # what to learn next, with free courses (after careerflow login)
careerflow search save da-astana --profession da --city astana   # search sync shares it with your account
careerflow new da-astana --watch 300 --notify
```

Kazakhstan is the default market; add `--country ru` for Russia. The interface is in English, Russian and Kazakh (`--lang en|ru|kk`). All commands, keys and aliases: [command reference](https://github.com/danialyermekov/careerflow-cli/blob/main/docs/COMMANDS.md).

## Benchmark

The same five questions about Kazakhstan and Russia, asked in Claude Code (Opus 5.5, medium effort) with web search and with this MCP server and skill. Medians of 10 runs each, 19 December 2026:

| | Web search | CareerFlow MCP | Difference |
| --- | ---: | ---: | --- |
| Time | 107.9 s | **17.9 s** | 6.0x faster |
| Agent turns | 28.5 | **3** | 9.5x fewer |
| Tokens, cache included | 115,968 | **35,694** | 3.2x fewer |
| API-equivalent cost | $0.42 | **$0.10** | 4.3x cheaper |

Measured on a pre-release build of 0.5.1. Web search can open hh postings and read their full text; in this run the MCP server returned only title, company and link for them (it now returns skills, salary and level too). [Method, comparison with 0.5.0, regressions and all 30 answers](https://github.com/danialyermekov/careerflow-cli/blob/main/benchmarks/mcp-vs-web-v2/README.md).

## Privacy

- No telemetry: the app reports nothing about how you use it. Requests to careerflow.live carry your search or skills and the app version, and the server counts how many different users each version has a day, by a hash of the IP address. A daily check asks PyPI for updates.
- Signing in (`careerflow login`) is optional, for tracking applications and learning progress. The token stays in the OS keyring, or in an owner-only file if there is none.
- Settings and saved searches stay in `~/.config/careerflow/` (`%APPDATA%\careerflow\` on Windows), cached market data in `~/.cache/careerflow/` (`%LOCALAPPDATA%\careerflow\`).

## По-русски

CareerFlow: MCP-сервер, скилл для ИИ-агентов и приложение для терминала. Ищет IT-вакансии Казахстана и России (hh.kz, hh.ru, freehire.me, Himalayas, Remote OK), сравнивает их с вашими навыками, сравнивает города (включая KZ vs RU), показывает зарплаты, востребованные навыки и тренды. Данные обновляются каждую ночь. Бесплатно, без API-ключа и регистрации.

Подключение без Python (Remote MCP для Claude, ChatGPT, Cursor, Claude Code): `https://careerflow.live/mcp`. Локальный stdio в Claude Code:

```bash
claude mcp add --scope user careerflow -- uvx --from "careerflow-cli[mcp]" careerflow mcp
```

Интерфейс терминала на русском: `uvx --from careerflow-cli careerflow --lang ru`. То же в браузере: [careerflow.live](https://careerflow.live/ru).

## Development

```bash
git clone https://github.com/danialyermekov/careerflow-cli
cd careerflow-cli
uv sync --extra dev --extra mcp
uv run pytest -q && uv run ruff check .
```

The API and website live in [danialyermekov/careerflow](https://github.com/danialyermekov/careerflow). Releases: [RELEASING.md](https://github.com/danialyermekov/careerflow-cli/blob/main/RELEASING.md). License: [MIT](https://github.com/danialyermekov/careerflow-cli/blob/main/LICENSE).
