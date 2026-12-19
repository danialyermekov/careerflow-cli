# Benchmark (v1, KZ-only): Standard Web Search vs CareerFlow MCP + Agent Skill

> **Newer benchmark available:** see **[`benchmarks/mcp-vs-web-v2/README.md`](../mcp-vs-web-v2/README.md)** for the 30-run **KZ + RU 3-arm benchmark** (`WebSearch + WebFetch` vs `MCP 0.5.0` vs `New MCP`) with objective server ground-truth verification, auth/keyring isolation, and pre/post drift checks. This folder preserves the original v1 KZ-only 12-run benchmark untouched.

Controlled A/B benchmark measuring **latency, agent turns, token consumption, API-equivalent cost, market coverage, and repeatability** when answering realistic Kazakhstan IT job-search and market-analytics prompts in Claude Code.

## TL;DR (medians across 12 isolated runs)

| Metric | WebSearch + WebFetch | CareerFlow MCP + Skill | Delta |
| --- | ---: | ---: | ---: |
| Wall-clock time | 104.8 s | **23.7 s** | **4.4x faster** |
| Agent turns | 25.0 | **5.0** | **5.0x fewer turns** |
| Total tokens (incl. prompt cache) | 92,866 | **22,358** | **4.2x fewer tokens** |
| Output tokens | 6,456 | **1,918** | **3.4x shorter** |
| API-equivalent cost (USD) | \$0.3623 | **\$0.1103** | **3.3x cheaper** |
| API-equivalent cost (KZT, 520 ₸/USD) | 188 ₸ | **57 ₸** | **3.3x cheaper** |
| Unique job boards covered | 1.0 | **2.0** | **2.0x broader** |

- **Run date:** 2026-12-18 UTC / 2026-12-19 UTC+5 (`careerflow-cli` `main` @ `8c5821f`, post-PR #51)
- **Model & effort:** `claude-opus-5-5` (Claude Code `2.1.346`, `--effort medium`; `web` arm also invokes `claude-haiku-5-5` internally for web page summarization)
- **Raw artifacts:** [`results/2026-12-19_opus_medium/raw_runs.jsonl`](results/2026-12-19_opus_medium/raw_runs.jsonl), [`summary.json`](results/2026-12-19_opus_medium/summary.json), [`report.md`](results/2026-12-19_opus_medium/report.md), and all 12 verbatim answers in [`results/2026-12-19_opus_medium/answers/`](results/2026-12-19_opus_medium/answers/)

---

## Methodology & determinism controls

Every run is executed by [`run_benchmark.py`](run_benchmark.py) via Claude Code headless mode (`claude -p ... --output-format json`) with strict isolation between arms:

1. **Zero context leakage:** each run executes in a fresh empty temporary directory with `--no-session-persistence`, `--disable-slash-commands`, `--no-chrome`, `--setting-sources=local`, and `--strict-mcp-config`. Personal `CLAUDE.md`, memory, plugins, and other MCP servers are excluded.
2. **Strict tool separation:**
   - **`web` (baseline):** `--tools=WebSearch,WebFetch --allowedTools WebSearch,WebFetch` with an empty MCP config (`{"mcpServers": {}}`).
   - **`mcp` (treatment):** `--tools=` (all built-in tools disabled), `--allowedTools mcp__careerflow__*`, `careerflow mcp` running over stdio from the local venv, and [`skills/careerflow/SKILL.md`](../../skills/careerflow/SKILL.md) passed via `--append-system-prompt`.
3. **Counterbalanced schedule:** 3 prompts x 2 repeats = 12 runs in one 12.5-minute window; odd repeats run `web -> mcp`, even repeats run `mcp -> web` to cancel out ordering and time-of-day drift.
4. **Warm API pre-check:** one warm-up `GET /market/history?days=7` runs before the series (`1.12 s`) so Render cold-start latency does not skew run 1.
5. **Exact telemetry:** `duration_ms`, `num_turns`, `usage` (input, cache creation, cache read, output tokens), `modelUsage`, and `total_cost_usd` come directly from Claude Code's JSON output. Every URL in each answer is checked politely via HTTP `HEAD`/`GET` (distinguishing live `2xx/3xx`, bot-walled `401/403/429`, and dead `404`/connection errors).

---

## Benchmark prompts (verbatim)

Each prompt appends the same formatting instruction:
> *Отвечай кратко и по делу: сначала компактная Markdown-таблица с прямыми ссылками (если запрашивались вакансии) или цифрами по ролям, затем 3-5 коротких буллетов со сводкой. Без воды и общих советов.*

1. **`p1_astana_ds_ml_fit` — Astana DS/ML fit + gaps**
   > Найди актуальные открытые вакансии Data Scientist и Machine Learning Engineer в Астане для кандидата с навыками: Python, SQL, scikit-learn, Docker. Покажи до 10 лучших совпадений (предпочтительно где не хватает <= 2 навыков) с прямыми ссылками, укажи зарплату если есть, и назови топ-3 недостающих навыка по этим вакансиям.

2. **`p2_compare_da_ds_de` — Compare DA vs DS vs DE (KZ)**
   > Сравни текущий рынок IT-вакансий Казахстана для Data Analyst, Data Scientist и Data Engineer: число открытых вакансий (КЗ и удалёнка), новые за последнюю неделю, доля джунов, медианная месячная зарплата раздельно по валютам (KZT/USD) с размером выборки n и топ-5 навыков по каждой роли.

3. **`p3_remote_backend_kz` — Remote Backend open to KZ with salary**
   > Найди до 15 актуальных удалённых Backend-вакансий с указанной зарплатой, куда берут кандидатов из Казахстана (worldwide или Казахстан в списке стран). Дай прямые ссылки, компанию, зарплату и источник.

---

## Per-prompt medians

| Prompt | Arm | Time | Turns | Total tokens | Cost (USD) | URLs | Live / Bot-wall / Dead | Sources |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1. Astana DS/ML fit + gaps | `web` | 109.2 s | 28.0 | 162,435 | \$0.4156 | 13.0 | 11 / 2 / 0 | astanahub.com, dsml.kz, hh.kz, qsamruk.kz, t.me |
| 1. Astana DS/ML fit + gaps | `mcp` | **23.7 s** | **5.0** | **35,212** | **\$0.1174** | 8.0 | 8 / 0 / 0 | freehire.me, hh.kz |
| 2. Compare DA vs DS vs DE (KZ) | `web` | 112.3 s | 26.5 | 92,866 | \$0.3809 | 5.5 | 6 / 0 / 0 | hh.kz only |
| 2. Compare DA vs DS vs DE (KZ) | `mcp` | **15.8 s** | **5.0** | **18,108** | **\$0.0662** | 0.0* | 0 / 0 / 0 | freehire.me, hh.kz, Himalayas |
| 3. Remote Backend + salary (KZ) | `web` | 68.1 s | 8.0 | 42,407 | \$0.1941 | 14.0 | 14 / 0 / 0 | Habr Career, Himalayas |
| 3. Remote Backend + salary (KZ) | `mcp` | **25.9 s** | **3.0** | **22,358** | **\$0.1192** | **19.0** | **19 / 0 / 0** | Himalayas, freehire.me, hh.kz |

*\* Prompt 2 asks for aggregate market analytics rather than vacancy links; the `web` arm included `hh.kz` search-page URLs as footnotes.*

---

## All 12 individual runs

| # | Prompt | Arm | Repeat | Wall time | Turns | Total tokens | Output tokens | Cost (USD) | URLs (live) | Answer |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | `p1_astana_ds_ml_fit` | `web` | 1 | 120.7 s | 31 | 189,774 | 7,126 | \$0.4783 | 13 (9 live, 4 wall) | [p1_web_r1](results/2026-12-19_opus_medium/answers/p1_astana_ds_ml_fit_web_r1.md) |
| 2 | `p1_astana_ds_ml_fit` | `mcp` | 1 | 23.7 s | 5 | 39,992 | 1,935 | \$0.1328 | 8 (8 live) | [p1_mcp_r1](results/2026-12-19_opus_medium/answers/p1_astana_ds_ml_fit_mcp_r1.md) |
| 3 | `p2_compare_da_ds_de` | `web` | 1 | 112.7 s | 28 | 84,492 | 9,188 | \$0.3900 | 4 (4 live) | [p2_web_r1](results/2026-12-19_opus_medium/answers/p2_compare_da_ds_de_web_r1.md) |
| 4 | `p2_compare_da_ds_de` | `mcp` | 1 | 16.2 s | 5 | 18,091 | 1,044 | \$0.0662 | 0 | [p2_mcp_r1](results/2026-12-19_opus_medium/answers/p2_compare_da_ds_de_mcp_r1.md) |
| 5 | `p3_remote_backend_kz` | `web` | 1 | 63.8 s | 8 | 38,960 | 3,407 | \$0.1775 | 14 (14 live) | [p3_web_r1](results/2026-12-19_opus_medium/answers/p3_remote_backend_kz_web_r1.md) |
| 6 | `p3_remote_backend_kz` | `mcp` | 1 | 26.3 s | 3 | 22,401 | 2,627 | \$0.1200 | 19 (19 live) | [p3_mcp_r1](results/2026-12-19_opus_medium/answers/p3_remote_backend_kz_mcp_r1.md) |
| 7 | `p1_astana_ds_ml_fit` | `mcp` | 2 | 23.7 s | 5 | 30,433 | 1,901 | \$0.1021 | 8 (8 live) | [p1_mcp_r2](results/2026-12-19_opus_medium/answers/p1_astana_ds_ml_fit_mcp_r2.md) |
| 8 | `p1_astana_ds_ml_fit` | `web` | 2 | 97.8 s | 25 | 135,096 | 5,785 | \$0.3529 | 13 (13 live) | [p1_web_r2](results/2026-12-19_opus_medium/answers/p1_astana_ds_ml_fit_web_r2.md) |
| 9 | `p2_compare_da_ds_de` | `mcp` | 2 | 15.3 s | 5 | 18,125 | 1,022 | \$0.0662 | 0 | [p2_mcp_r2](results/2026-12-19_opus_medium/answers/p2_compare_da_ds_de_mcp_r2.md) |
| 10 | `p2_compare_da_ds_de` | `web` | 2 | 111.9 s | 25 | 101,240 | 7,633 | \$0.3718 | 7 (7 live) | [p2_web_r2](results/2026-12-19_opus_medium/answers/p2_compare_da_ds_de_web_r2.md) |
| 11 | `p3_remote_backend_kz` | `mcp` | 2 | 25.5 s | 3 | 22,315 | 2,550 | \$0.1184 | 19 (19 live) | [p3_mcp_r2](results/2026-12-19_opus_medium/answers/p3_remote_backend_kz_mcp_r2.md) |
| 12 | `p3_remote_backend_kz` | `web` | 2 | 72.5 s | 8 | 45,854 | 3,464 | \$0.2107 | 14 (14 live) | [p3_web_r2](results/2026-12-19_opus_medium/answers/p3_remote_backend_kz_web_r2.md) |

---

## Qualitative audit & honest trade-offs

1. **Analytics accuracy & repeatability (`p2`):**
   - `mcp` ran **7.1x faster** and **5.8x cheaper** (`15.8 s` / `$0.0662` vs `112.3 s` / `$0.3809`), returning identical full-market counts across 3 boards (`64 DA / 28 DS / 70 DE`, snapshot date `2026-12-18`), exact `p25` / `median` / `p75` (`800,000 KZT`, `n=7`), and refusing to fabricate medians where `n=3`.
   - `web` hit HTTP 403 on `hh.kz`'s API, scraped search pages manually for `hh.kz` only, missed `freehire.me` and `Himalayas` completely, sampled skills from just 3–6 cards, and reported noisy medians on `n=1..2`.
2. **Remote KZ coverage & salary periods (`p3`):**
   - `mcp` returned **19/19 live links** across 3 boards (`Himalayas`, `freehire.me`, `hh.kz`) in `25.9 s` / `3 turns` with explicit salary periods (`$177–199k/yr`, `$60–110/hr`, `€35/hr`).
   - `web` returned 14 links (mostly `Himalayas`, missing `freehire.me` entirely) in `68.1 s` / `8 turns`.
3. **Honest limitation on `hh.kz` descriptions (`p1`):**
   - `mcp` ran **4.6x faster** and **3.5x cheaper** (`23.7 s` / `$0.1174` vs `109.2 s` / `$0.4156`) with 100% repeat consistency (`8/8` clean Astana DS/ML/AI postings across `hh.kz` + `freehire.me`, `23.7 s` on both runs).
   - However, to comply with `hh.kz` usage boundaries, `careerflow mcp` deliberately restricts `source="hh"` items sent to LLMs to `{title, company, url, source}` without descriptions, per-vacancy skill lists, or exact salary amounts. On `p1`, the `web` arm opened `hh.kz` cards directly (and checked `t.me/ml_jobs_kz`), reading exact salaries and requirements at the cost of ~2 minutes, 28 turns, and 162k tokens.
   - **Recommended workflow:** use the local CLI/TUI (`careerflow vacancies --profession ds ml --city astana --fit`) when you want local skill-fit and salary display across all boards including `hh.kz` (nothing is sent to an LLM), and use `careerflow mcp` in AI agents for fast market analytics, remote KZ screening, and structured multi-board discovery.

---

## Reproduce it yourself (v2: 3 arms, KZ + RU, ground-truth quality check)

`run_benchmark.py` runs 3 counterbalanced arms in one run on the same day's data: `web`, `mcp_0_5_0` (pre-installed into a reusable venv so `uvx` overhead does not skew startup), and `mcp_new` (local repo). Key fairness and isolation controls:

- **Non-zero KZ + RU prompts:** Kazakhstan Data Analyst fit (`p1_kz_da_fit`), KZ compare (`p2`), KZ remote backend (`p3`), Moscow ML/DS fit (`p4_moscow_ml_fit_ru`), and RU compare (`p5_compare_be_ml_da_ru`).
- **Zero credential/state leakage:** `stdin=/dev/null`, isolated config dir per run, `CAREERFLOW_NO_AUTH=1`, `CAREERFLOW_NO_CACHE=1`, and `PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring` so OS keychains (Windows Credential Manager, macOS Keychain, Linux SecretService) and `agent_seen.json` are never read.
- **Fair quality scoring:** MCP arms are verified against `POST /market/vacancies/match` using a required `MATCHED=<N>; MISSING=<s1,s2,s3>` trailer, whole-token skill comparison, and tie-aware top-3 recall; `web` is evaluated on latency, turns, tokens, cost, and verified live URLs/job boards (never penalized against CareerFlow's internal DB counts).
- **Reliability & drift guard:** 600s default timeout, explicit ok/error/timeout counts in reports, git commit + package versions in `run_meta.json`, and pre/post server snapshot checks to flag mid-run data drift. New runs write to a fresh timestamped folder under `results/`.

Requires [Claude Code](https://docs.anthropic.com/en/docs/claude-code) signed in via OAuth (the script strips `ANTHROPIC_API_KEY` from child processes so your API key is never billed) and `uv`:

```bash
# Preview exact commands (0 tokens spent):
uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --dry-run

# Run full 3-arm benchmark (5 prompts x 3 arms x 2 repeats = 30 runs):
uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --runs 2 --model opus --effort medium

# Or run a subset of arms / prompts:
uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --arms web mcp_0_5_0 mcp_new --runs 1

# Resume if interrupted by a rate limit:
uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --resume benchmarks/mcp-vs-web/results/<dir>
```
