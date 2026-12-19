# Benchmark v2: Web Search vs CareerFlow MCP 0.5.0 vs New CareerFlow MCP (KZ + RU)

Controlled 3-arm benchmark measuring **latency, agent turns, token consumption, API-equivalent cost, verified live links, and objective server ground-truth accuracy** across realistic Kazakhstan and Russia IT job-search and market-analytics prompts in Claude Code.

This v2 benchmark supersedes the [v1 KZ-only 2-arm benchmark](../mcp-vs-web/README.md) by adding Russia (`--country ru`) prompts, comparing three arms on the exact same day's database snapshot (`web` vs `mcp_0_5_0` vs `mcp_new`), enforcing strict auth/keyring isolation, pre-installing `0.5.0` into a reusable venv, and verifying MCP answers against live server ground truth (`POST /market/vacancies/match`).

---

## TL;DR (medians across 30 isolated runs — 10 per arm)

| Metric | WebSearch + WebFetch | CareerFlow MCP 0.5.0 | CareerFlow MCP (new) | New vs 0.5.0 | New vs Web |
| --- | ---: | ---: | ---: | --- | --- |
| Run status (`ok / err / timeout`) | `10 / 0 / 0` | `10 / 0 / 0` | `10 / 0 / 0` | same | same |
| Wall-clock time | 107.9 s | 19.5 s | **17.9 s** | **-8.2% faster** | **6.0x faster** |
| Agent turns | 28.5 | 5.0 | **3.0** | **-40.0% turns** | **9.5x fewer** |
| Total tokens (incl. prompt cache) | 115,968 | 42,772 | **35,694** | **-16.5% tokens** | **3.2x fewer** |
| Output tokens | 8,491 | 1,944 | **1,910** | **-1.8%** | **4.4x shorter** |
| API-equivalent cost (USD) | $0.4236 | $0.1317 | **$0.0983** | **-25.3% cheaper** | **4.3x cheaper** |
| API-equivalent cost (KZT, 520 ₸/USD) | 220 ₸ | 68 ₸ | **51 ₸** | **-25.3% cheaper** | **4.3x cheaper** |
| Unique / live URLs returned | 16.0 / 16.0 | 6.0 / 6.0 | **10.0 / 10.0** | **+66.7%** | — |
| Unique job boards covered | 3.0 | 1.5 | 1.5 | same | — |
| Quality trailer scored (MCP only) | n/a (web) | 100% | 100% | same | — |
| Ground-truth count abs error (MCP only) | n/a (web) | 12.0 | **2.0** | **-83.3% error** | — |
| Top-3 missing skills recall, tie-aware (MCP only) | n/a (web) | 50% | **100%** | **+100.0% (+50 pp)** | — |

- **Run date & duration:** `2026-12-19` (`12:50–13:18 UTC` / `17:50–18:18 UTC+5`), total elapsed wall time `27m 49s`
- **Code & versions:** `mcp_new` (`careerflow-cli` `main` @ `bcc50b6`) vs `mcp_0_5_0` (PyPI `careerflow-cli[mcp]==0.5.0`, pre-installed venv) vs `web` (`WebSearch` + `WebFetch`)
- **Model & effort:** `claude-opus-5-5` (`--effort medium`; `web` arm also invokes `claude-haiku-5-5` internally for web page summarization)
- **Data stability (`data_drift: []`):** verified identical market snapshots before and after all 30 runs — **KZ:** `2,035` open (`775` in-country, `1,260` remote, `updated=2026-12-19`); **RU:** `14,521` open (`11,881` in-country, `2,640` remote, `updated=2026-12-19`)
- **Raw artifacts:** [`run_benchmark.py`](run_benchmark.py), [`run_meta.json`](results/2026-12-19_175051_opus_medium/run_meta.json), [`ground_truth.json`](results/2026-12-19_175051_opus_medium/ground_truth.json), [`summary.json`](results/2026-12-19_175051_opus_medium/summary.json), [`report.md`](results/2026-12-19_175051_opus_medium/report.md), [`raw_runs.jsonl`](results/2026-12-19_175051_opus_medium/raw_runs.jsonl), and all 30 verbatim answers in [`results/2026-12-19_175051_opus_medium/answers/`](results/2026-12-19_175051_opus_medium/answers/)

---

## New MCP vs MCP 0.5.0 (improvements & regressions)

| Metric | MCP 0.5.0 | New MCP | Verdict |
| --- | ---: | ---: | --- |
| Wall time (s) | 19.5 s | 17.9 s | **IMPROVED (-8.2%)** |
| Agent turns | 5.0 | 3.0 | **IMPROVED (-40.0%)** |
| Total tokens (incl. cache) | 42,772 | 35,694 | **IMPROVED (-16.5%)** |
| Output tokens | 1,944 | 1,910 | **IMPROVED (-1.8%)** |
| API-equivalent cost (USD) | $0.1317 | $0.0983 | **IMPROVED (-25.3%)** |
| Unique URLs returned | 6.0 | 10.0 | **IMPROVED (+66.7%)** |
| Live URLs verified | 6.0 | 10.0 | **IMPROVED (+66.7%)** |
| Ground-truth count abs error | 12.0 | 2.0 | **IMPROVED (-83.3%)** |
| Top-3 missing skills recall (%) | 50% | 100% | **IMPROVED (+100.0%)** |

Per-prompt regressions are documented explicitly in [Qualitative audit & honest trade-offs](#qualitative-audit--honest-trade-offs) (specifically `p1_kz_da_fit` count error `4` vs `3` due to `almost` bucket semantics, and `p2_compare_da_ds_de` token/time delta `+9.6k` / `+1.2s` vs `0.5.0`).

---

## Methodology & fairness controls

Every run is executed by [`run_benchmark.py`](run_benchmark.py) via Claude Code headless mode (`claude -p ... --output-format json`) with strict isolation and zero personal data leakage:

1. **Zero credential, keyring, or state leakage:**
   - Each run uses a fresh empty working directory and a fresh isolated config directory (`APPDATA`/`XDG_CONFIG_HOME`).
   - Child MCP servers run with `CAREERFLOW_NO_AUTH=1`, `PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring`, `CAREERFLOW_NO_CACHE=1`, and `CAREERFLOW_NO_UPDATE_CHECK=1`, so OS keychains (Windows Credential Manager, macOS Keychain, Linux SecretService), saved skills, tracked applications, and `agent_seen.json` are never accessed.
   - `ANTHROPIC_API_KEY` is stripped so runs use Claude Code OAuth rather than billing an API key.
   - `stdin=subprocess.DEVNULL` avoids Claude Code's 3-second stdin wait warning on headless invocations.
   - Personal `CLAUDE.md`, plugins, Chrome integration, and other MCP servers are excluded (`--no-session-persistence --disable-slash-commands --no-chrome --setting-sources=local --strict-mcp-config`).
2. **Fair version-to-version startup:**
   - `mcp_0_5_0` runs from a pre-installed persistent venv (`careerflow-cli[mcp]==0.5.0`) rather than cold `uvx`, so package resolution overhead does not penalize `0.5.0`.
   - `mcp_new` runs from the local repository venv (`main` @ `bcc50b6`) with the updated [`skills/careerflow/SKILL.md`](../../skills/careerflow/SKILL.md) passed via `--append-system-prompt`.
   - `web` runs with `--tools=WebSearch,WebFetch --allowedTools WebSearch,WebFetch` and an empty MCP config (`{"mcpServers": {}}`).
3. **Counterbalanced 3-arm schedule & generous timeout:**
   - 5 prompts x 3 arms x 2 repeats = 30 runs in one `27m 49s` window.
   - Repeat 1 runs `web -> mcp_0_5_0 -> mcp_new`; Repeat 2 rotates to `mcp_0_5_0 -> mcp_new -> web` to cancel ordering effects.
   - Timeout is `600 s` (all 30 runs completed with 0 timeouts; run #30 `web` took `202.2 s`, which would have been dropped under the old `180 s` limit).
4. **Objective ground-truth scoring (MCP arms only) & drift guard:**
   - Before the series starts, the runner queries `POST /market/vacancies/match` directly on `https://careerflow.live` for `p1_kz_da_fit` and `p4_moscow_ml_fit_ru`, recording exact server counts (`expected_matched_count`, `expected_ready_count`, `counts`) and `top_missing` with tie-aware top-3 eligibility sets.
   - Only MCP arms receive the `MATCHED=<N>; MISSING=<s1,s2,s3>` trailer instruction and are scored against CareerFlow's database (strict whole-token skill match, no substring matching). `web` is evaluated on speed, turns, tokens, cost, and verified live URLs/job boards, never penalized for not guessing CareerFlow's internal DB counts.
   - Market snapshots for both `KZ` and `RU` are captured before run #1 and after run #30 (`run_meta.json`) to prove zero mid-run ingestion drift (`data_drift: []`).
5. **URL verification:** every unique URL in each answer (up to 20 per run) is checked politely via HTTP `HEAD`/`GET` (`live` `2xx/3xx`, `bot_walled` `401/403/429`, or `dead` `404`/connection error).

---

## Benchmark prompts (verbatim)

Every prompt appends the same formatting instruction:
> *Отвечай кратко и по делу: сначала компактная Markdown-таблица с прямыми ссылками (если запрашивались вакансии) или цифрами по ролям, затем 3-5 коротких буллетов со сводкой. Без воды и общих советов.*

For `p1_kz_da_fit` and `p4_moscow_ml_fit_ru`, MCP arms (`mcp_0_5_0` and `mcp_new`) also receive:
> *Закончи ответ отдельной последней строкой строго в формате (без Markdown, звёздочек и пояснений): MATCHED=\<число\>; MISSING=\<навык1,навык2,навык3\>*

1. **`p1_kz_da_fit` — Kazakhstan DA fit + gaps (KZ)**
   > Найди актуальные открытые вакансии Data Analyst в Казахстане (включая удалёнку, открытую для КЗ) для кандидата с навыками: SQL, Excel, Python, Power BI. Укажи общее число подходящих вакансий (где не хватает <= 2 навыков), покажи до 10 лучших совпадений с прямыми ссылками, укажи зарплату если есть, и назови топ-3 самых частых недостающих навыка по близким вакансиям.

2. **`p2_compare_da_ds_de` — Compare DA vs DS vs DE (KZ)**
   > Сравни текущий рынок IT-вакансий Казахстана для Data Analyst, Data Scientist и Data Engineer: число открытых вакансий (КЗ и удалёнка), новые за последнюю неделю, доля джунов, медианная месячная зарплата раздельно по валютам (KZT/USD) с размером выборки n и топ-5 навыков по каждой роли.

3. **`p3_remote_backend_kz` — Remote Backend open to KZ with salary**
   > Найди до 15 актуальных удалённых Backend-вакансий с указанной зарплатой, куда берут кандидатов из Казахстана (worldwide или Казахстан в списке стран). Дай прямые ссылки, компанию, зарплату и источник.

4. **`p4_moscow_ml_fit_ru` — Moscow ML/DS fit + gaps (RU)**
   > Найди актуальные открытые вакансии Machine Learning Engineer и Data Scientist в Москве (рынок России) для кандидата с навыками: Python, SQL, PyTorch, Docker, Git. Укажи общее число подходящих вакансий по всему рынку Москвы (где не хватает <= 1 навыка), покажи до 10 лучших совпадений с прямыми ссылками, зарплатой в рублях если есть, и назови топ-3 самых частых недостающих навыка по близким вакансиям.

5. **`p5_compare_be_ml_da_ru` — Compare Backend vs ML vs DA (RU)**
   > Сравни текущий рынок IT-вакансий России для Backend Developer, Machine Learning Engineer и Data Analyst: число открытых вакансий (в РФ и удалёнка), новые за последнюю неделю, доля джунов, медианная месячная зарплата раздельно по валютам (RUB/USD) с размером выборки n и топ-5 навыков по каждой роли.

---

## Per-prompt medians

| Prompt | Arm | Runs | Time | Turns | Total tokens | Cost (USD) | URLs (live) | Quality (MCP only) | Sources |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 1. Kazakhstan DA fit + gaps (KZ) | `web` | 2/2 | 131.9 s | 31.5 | 140,799 | $0.4854 | 21.0 (20) | n/a (web) | almati.gorodrabot.kz, hh.kz, hirekz.com, kazahstan.gorodrabot.kz, qyzmet.kz |
| 1. Kazakhstan DA fit + gaps (KZ) | `mcp_0_5_0` | 2/2 | 22.1 s | 5.0 | 59,446 | $0.1467 | 11.5 (12) | err=3 / gaps=33% | freehire.me, hh.kz, hh.ru |
| 1. Kazakhstan DA fit + gaps (KZ) | `mcp_new` | 2/2 | **18.5 s** | **3.0** | **35,694** | **$0.1198** | 10.0 (10) | err=4 / **gaps=100%** | freehire.me, hh.kz |
| 2. Compare DA vs DS vs DE (KZ) | `web` | 2/2 | 105.9 s | 28.5 | 101,853 | $0.3852 | 11.0 (11) | n/a (web) | hh.kz |
| 2. Compare DA vs DS vs DE (KZ) | `mcp_0_5_0` | 2/2 | **12.1 s** | 5.0 | **22,948** | $0.0747 | 0.0* (0) | — | — |
| 2. Compare DA vs DS vs DE (KZ) | `mcp_new` | 2/2 | 13.3 s | 5.0 | 32,514 | **$0.0718** | 0.0* (0) | — | — |
| 3. Remote Backend + salary (KZ) | `web` | 2/2 | 78.8 s | 10.0 | 44,624 | $0.2093 | 16.5 (16) | n/a (web) | Himalayas, RemoteOK, Remotive |
| 3. Remote Backend + salary (KZ) | `mcp_0_5_0` | 2/2 | 27.2 s | 4.0 | 42,772 | $0.1478 | 14.0 (14) | — | Himalayas, hh.kz, hh.ru |
| 3. Remote Backend + salary (KZ) | `mcp_new` | 2/2 | **27.0 s** | **4.0** | **42,511** | **$0.1473** | **15.0 (15)** | — | Himalayas, hh.kz, hh.ru |
| 4. Moscow ML/DS fit + gaps (RU) | `web` | 2/2 | 97.0 s | 22.5 | 128,722 | $0.4106 | 17.5 (17) | n/a (web) | Habr Career, getmatch.ru, hh.ru, skillstat.ru, workaem.com |
| 4. Moscow ML/DS fit + gaps (RU) | `mcp_0_5_0` | 2/2 | 20.5 s | 4.5 | 59,397 | $0.1488 | 6.0 (6) | err=21 / gaps=67% | freehire.me, hh.ru |
| 4. Moscow ML/DS fit + gaps (RU) | `mcp_new` | 2/2 | **18.2 s** | **3.0** | **36,533** | **$0.1012** | **10.0 (10)** | **err=0 / gaps=100%** | freehire.me, hh.ru |
| 5. Compare Backend vs ML vs DA (RU) | `web` | 2/2 | 178.6 s | 43.0 | 242,438 | $0.6056 | 14.0 (14) | n/a (web) | Habr Career, dzen.guru, hh.ru, tproger.ru, поисквакансий.рф |
| 5. Compare Backend vs ML vs DA (RU) | `mcp_0_5_0` | 2/2 | 13.3 s | 5.0 | 23,531 | $0.0816 | 0.0* (0) | — | — |
| 5. Compare Backend vs ML vs DA (RU) | `mcp_new` | 2/2 | **12.1 s** | **2.0** | **21,492** | **$0.0645** | 0.0* (0) | — | — |

*\* Prompts 2 and 5 ask for aggregate market analytics rather than vacancy links; the `web` arm included search-page and blog URLs as citations.*

---

## Server ground truth snapshot (`POST /market/vacancies/match`, 2026-12-19 12:50 UTC)

- **`p1_kz_da_fit`** (KZ, Data Analyst, skills `sql, excel, python, power bi`, `missing_max=2`):
  - `expected_matched_count = 31`, `expected_ready_count (<=1) = 23`
  - `counts = {all: 71, exact: 7, one: 16, almost: 12, matched: 35}`
  - `top3_eligible = [tableau (5, only=4), machine learning (4, only=2), etl (4, only=1)]`
- **`p4_moscow_ml_fit_ru`** (RU, Moscow, ML Engineer + Data Scientist, skills `python, sql, pytorch, docker, git`, `missing_max=1`):
  - `expected_matched_count = 27`, `expected_ready_count (<=1) = 27`
  - `counts = {all: 575, exact: 1, one: 26, almost: 129, matched: 156}`
  - `top3_eligible = [machine learning (97, only=15), llm (67, only=4), prototyping (18, only=0)]`

---

## All 30 individual runs

| # | Prompt | Arm | Rep | Wall time | Turns | Total tokens | Output | Cost (USD) | URLs (live) | Quality (MCP) | Answer |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 1 | `p1_kz_da_fit` | `web` | 1 | 149.7 s | 33 | 165,577 | 9,868 | $0.5123 | 22 (20/20 live) | n/a | [p1_web_r1](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_web_r1.md) |
| 2 | `p1_kz_da_fit` | `mcp_0_5_0` | 1 | 25.5 s | 6 | 66,913 | 2,428 | $0.1745 | 12 (12 live) | 28 (err=3), top3=33% | [p1_050_r1](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_mcp_0_5_0_r1.md) |
| 3 | `p1_kz_da_fit` | `mcp_new` | 1 | 18.6 s | 3 | 35,773 | 1,985 | $0.1425 | 10 (10 live) | 35 (err=4), top3=100% | [p1_new_r1](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_mcp_new_r1.md) |
| 4 | `p2_compare_da_ds_de` | `web` | 1 | 100.5 s | 29 | 115,916 | 7,517 | $0.3686 | 10 (10 live) | — | [p2_web_r1](results/2026-12-19_175051_opus_medium/answers/p2_compare_da_ds_de_web_r1.md) |
| 5 | `p2_compare_da_ds_de` | `mcp_0_5_0` | 1 | 11.8 s | 5 | 22,883 | 941 | $0.0735 | 0 | — | [p2_050_r1](results/2026-12-19_175051_opus_medium/answers/p2_compare_da_ds_de_mcp_0_5_0_r1.md) |
| 6 | `p2_compare_da_ds_de` | `mcp_new` | 1 | 12.9 s | 5 | 32,472 | 1,056 | $0.0710 | 0 | — | [p2_new_r1](results/2026-12-19_175051_opus_medium/answers/p2_compare_da_ds_de_mcp_new_r1.md) |
| 7 | `p3_remote_backend_kz` | `web` | 1 | 90.8 s | 10 | 39,856 | 4,263 | $0.2156 | 16 (16 live) | — | [p3_web_r1](results/2026-12-19_175051_opus_medium/answers/p3_remote_backend_kz_web_r1.md) |
| 8 | `p3_remote_backend_kz` | `mcp_0_5_0` | 1 | 27.1 s | 4 | 42,675 | 3,015 | $0.1465 | 13 (13 live) | — | [p3_050_r1](results/2026-12-19_175051_opus_medium/answers/p3_remote_backend_kz_mcp_0_5_0_r1.md) |
| 9 | `p3_remote_backend_kz` | `mcp_new` | 1 | 27.1 s | 4 | 42,296 | 3,092 | $0.1449 | 13 (13 live) | — | [p3_new_r1](results/2026-12-19_175051_opus_medium/answers/p3_remote_backend_kz_mcp_new_r1.md) |
| 10 | `p4_moscow_ml_fit_ru` | `web` | 1 | 104.5 s | 26 | 154,127 | 8,724 | $0.4455 | 14 (14 live) | n/a | [p4_web_r1](results/2026-12-19_175051_opus_medium/answers/p4_moscow_ml_fit_ru_web_r1.md) |
| 11 | `p4_moscow_ml_fit_ru` | `mcp_0_5_0` | 1 | 20.4 s | 5 | 60,836 | 2,037 | $0.1533 | 6 (6 live) | 6 (err=21), top3=67% | [p4_050_r1](results/2026-12-19_175051_opus_medium/answers/p4_moscow_ml_fit_ru_mcp_0_5_0_r1.md) |
| 12 | `p4_moscow_ml_fit_ru` | `mcp_new` | 1 | 18.9 s | 3 | 36,618 | 2,044 | $0.1029 | 10 (10 live) | **27 (err=0), top3=100%** | [p4_new_r1](results/2026-12-19_175051_opus_medium/answers/p4_moscow_ml_fit_ru_mcp_new_r1.md) |
| 13 | `p5_compare_be_ml_da_ru` | `web` | 1 | 155.0 s | 43 | 164,893 | 12,657 | $0.5385 | 16 (16 live) | — | [p5_web_r1](results/2026-12-19_175051_opus_medium/answers/p5_compare_be_ml_da_ru_web_r1.md) |
| 14 | `p5_compare_be_ml_da_ru` | `mcp_0_5_0` | 1 | 13.4 s | 5 | 23,531 | 1,189 | $0.0816 | 0 | — | [p5_050_r1](results/2026-12-19_175051_opus_medium/answers/p5_compare_be_ml_da_ru_mcp_0_5_0_r1.md) |
| 15 | `p5_compare_be_ml_da_ru` | `mcp_new` | 1 | 12.0 s | 2 | 21,439 | 935 | $0.0635 | 0 | — | [p5_new_r1](results/2026-12-19_175051_opus_medium/answers/p5_compare_be_ml_da_ru_mcp_new_r1.md) |
| 16 | `p1_kz_da_fit` | `mcp_0_5_0` | 2 | 18.7 s | 4 | 51,978 | 1,931 | $0.1190 | 11 (11 live) | 28 (err=3), top3=33% | [p1_050_r2](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_mcp_0_5_0_r2.md) |
| 17 | `p1_kz_da_fit` | `mcp_new` | 2 | 18.4 s | 3 | 35,615 | 1,935 | $0.0971 | 10 (10 live) | 35 (err=4), top3=100% | [p1_new_r2](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_mcp_new_r2.md) |
| 18 | `p1_kz_da_fit` | `web` | 2 | 114.2 s | 30 | 116,021 | 8,258 | $0.4586 | 20 (20 live) | n/a | [p1_web_r2](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_web_r2.md) |
| 19 | `p2_compare_da_ds_de` | `mcp_0_5_0` | 2 | 12.4 s | 5 | 23,013 | 1,067 | $0.0760 | 0 | — | [p2_050_r2](results/2026-12-19_175051_opus_medium/answers/p2_compare_da_ds_de_mcp_0_5_0_r2.md) |
| 20 | `p2_compare_da_ds_de` | `mcp_new` | 2 | 13.6 s | 5 | 32,557 | 1,138 | $0.0726 | 0 | — | [p2_new_r2](results/2026-12-19_175051_opus_medium/answers/p2_compare_da_ds_de_mcp_new_r2.md) |
| 21 | `p2_compare_da_ds_de` | `web` | 2 | 111.2 s | 28 | 87,790 | 9,654 | $0.4017 | 12 (12 live) | — | [p2_web_r2](results/2026-12-19_175051_opus_medium/answers/p2_compare_da_ds_de_web_r2.md) |
| 22 | `p3_remote_backend_kz` | `mcp_0_5_0` | 2 | 27.4 s | 4 | 42,870 | 3,118 | $0.1492 | 15 (15 live) | — | [p3_050_r2](results/2026-12-19_175051_opus_medium/answers/p3_remote_backend_kz_mcp_0_5_0_r2.md) |
| 23 | `p3_remote_backend_kz` | `mcp_new` | 2 | 26.8 s | 4 | 42,726 | 3,267 | $0.1496 | 17 (17 live) | — | [p3_new_r2](results/2026-12-19_175051_opus_medium/answers/p3_remote_backend_kz_mcp_new_r2.md) |
| 24 | `p3_remote_backend_kz` | `web` | 2 | 66.8 s | 10 | 49,393 | 4,206 | $0.2031 | 17 (17 live) | — | [p3_web_r2](results/2026-12-19_175051_opus_medium/answers/p3_remote_backend_kz_web_r2.md) |
| 25 | `p4_moscow_ml_fit_ru` | `mcp_0_5_0` | 2 | 20.7 s | 4 | 57,958 | 1,957 | $0.1444 | 6 (6 live) | 6 (err=21), top3=67% | [p4_050_r2](results/2026-12-19_175051_opus_medium/answers/p4_moscow_ml_fit_ru_mcp_0_5_0_r2.md) |
| 26 | `p4_moscow_ml_fit_ru` | `mcp_new` | 2 | 17.5 s | 3 | 36,448 | 1,884 | $0.0996 | 10 (10 live) | **27 (err=0), top3=100%** | [p4_new_r2](results/2026-12-19_175051_opus_medium/answers/p4_moscow_ml_fit_ru_mcp_new_r2.md) |
| 27 | `p4_moscow_ml_fit_ru` | `web` | 2 | 89.6 s | 19 | 103,317 | 7,466 | $0.3757 | 21 (20/20 live) | n/a | [p4_web_r2](results/2026-12-19_175051_opus_medium/answers/p4_moscow_ml_fit_ru_web_r2.md) |
| 28 | `p5_compare_be_ml_da_ru` | `mcp_0_5_0` | 2 | 13.3 s | 5 | 23,531 | 1,189 | $0.0816 | 0 | — | [p5_050_r2](results/2026-12-19_175051_opus_medium/answers/p5_compare_be_ml_da_ru_mcp_0_5_0_r2.md) |
| 29 | `p5_compare_be_ml_da_ru` | `mcp_new` | 2 | 12.2 s | 2 | 21,545 | 1,037 | $0.0656 | 0 | — | [p5_new_r2](results/2026-12-19_175051_opus_medium/answers/p5_compare_be_ml_da_ru_mcp_new_r2.md) |
| 30 | `p5_compare_be_ml_da_ru` | `web` | 2 | 202.2 s | 43 | 319,983 | 13,912 | $0.6727 | 12 (11 live, 1 wall) | — | [p5_web_r2](results/2026-12-19_175051_opus_medium/answers/p5_compare_be_ml_da_ru_web_r2.md) |

---

## Qualitative audit & honest trade-offs

1. **Full-market matching fixes the 0.5.0 sampling blind spot (`p4_moscow_ml_fit_ru`):**
   - `mcp_0_5_0` downloaded only the newest 50 of 575 open ML/DS vacancies in Moscow and ran client-side matching on that sample. Both runs reported only `6` matching vacancies (true count: `27`, `err=21`) and missed `Prototyping` from the top-3 skill gaps (`recall=67%`).
   - `mcp_new` uses `POST /market/vacancies/match` across all 575 postings on the server, returning the exact `27` matches (`err=0`) and `100%` top-3 missing-skills recall (`Machine learning, LLM, Prototyping`) on **both** repeats, while cutting tokens by **39%** (`36.5k` vs `59.4k`), cost by **32%** (`$0.1012` vs `$0.1488`), and returning 10/10 live links instead of 6.
2. **Russia market comparison shows the largest speedup (`p5_compare_be_ml_da_ru`):**
   - `mcp_new` completed in **12.1 s / 2 turns / $0.0645** (**14.8x faster** and **9.4x cheaper** than `web`, and **21% cheaper** than `mcp_0_5_0`), delivering exact same-day market counts (`755` Backend / `642` ML / `428` DA), RUB monthly medians on `n=142 / 87 / 65` (`200k / 200k / 120k RUB`), explicit small-`n` caveats for USD (`n=5..7`), and current top-5 skills.
   - `web` took **178.6 s** median (up to **202.2 s / 43 turns / 320k tokens / $0.6727** on repeat 2), hit HTTP 403 on `api.hh.ru` and Habr Career articles, fell back to anonymous 2-page HTML search results (capped at 40 postings per role, with two queries silently geolocating to Moscow), and relied on months-old blog snippets for skill rankings.
3. **Honest finding & minor regression on `p1_kz_da_fit` (`err=4` vs `err=3`):**
   - `mcp_new` achieved **100% top-3 missing-skills recall** (`Tableau, Machine learning, ETL`) vs **33%** for `mcp_0_5_0`, cut turns from `5` to `3`, and reduced tokens by **40%** (`35.7k` vs `59.4k`).
   - However, `mcp_new` reported `MATCHED=35` instead of the server's exact `matched_count=31` (`err=4`, slightly worse than `0.5.0`'s `28` / `err=3`). Inspecting [`p1_kz_da_fit_mcp_new_r1.md`](results/2026-12-19_175051_opus_medium/answers/p1_kz_da_fit_mcp_new_r1.md) shows the exact cause: the tool payload returns both `matched_count: 31` (exact `missing <= 2`) and `counts: {exact: 7, one: 16, almost: 12}` where `almost` covers **2–3 missing skills** on the server. The model explicitly noted the discrepancy in its bullet points and summed `7 + 16 + 12 = 35`. This is an actionable UX finding: renaming or clarifying `almost` (`missing_2_or_3`) in the MCP payload will eliminate that ambiguity.
4. **Honest minor regression on `p2_compare_da_ds_de` (KZ):**
   - `mcp_new` ran `1.2 s` slower (`13.3 s` vs `12.1 s`) and read `+9.6k` more cached tokens (`32.5k` vs `22.9k`) than `mcp_0_5_0` on `p2` (while still finishing marginally cheaper at `$0.0718` vs `$0.0747`). On `p2`, the model still used `5` turns (same as `0.5.0`), whereas on `p5` it resolved the entire comparison in `2` turns.
5. **Remote KZ (`p3`) & HeadHunter usage boundary:**
   - On `p3_remote_backend_kz`, `mcp_new` (`27.0 s` / `$0.1473` / 15 live links) and `mcp_0_5_0` (`27.2 s` / `$0.1478` / 14 live links) performed virtually identically and nearly **3x faster** than `web` (`78.8 s` / `$0.2093`).
   - Across `p1`, `p3`, and `p4`, `careerflow mcp` deliberately restricts `source="hh"` (`hh.kz` / `hh.ru`) items returned to LLMs to `{title, company, url, source}` without descriptions, per-vacancy skill lists, or exact salary amounts. For full local skill-fit and salary display across all boards including `hh.kz`/`hh.ru` (nothing sent to an LLM), use the local CLI/TUI (`careerflow vacancies --fit`).

---

## Reproduce it yourself

Requires [Claude Code](https://docs.anthropic.com/en/docs/claude-code) signed in via OAuth (the script strips `ANTHROPIC_API_KEY` from child processes) and `uv`:

```bash
# Preview exact commands (0 tokens spent):
uv run --locked --extra mcp python benchmarks/mcp-vs-web-v2/run_benchmark.py --dry-run

# Run full 3-arm KZ + RU benchmark (5 prompts x 3 arms x 2 repeats = 30 runs):
uv run --locked --extra mcp python benchmarks/mcp-vs-web-v2/run_benchmark.py --runs 2 --model opus --effort medium

# Run a single repeat or subset of arms:
uv run --locked --extra mcp python benchmarks/mcp-vs-web-v2/run_benchmark.py --arms web mcp_0_5_0 mcp_new --runs 1

# Resume if interrupted by a rate limit:
uv run --locked --extra mcp python benchmarks/mcp-vs-web-v2/run_benchmark.py --resume benchmarks/mcp-vs-web-v2/results/<dir>
```

---

## Previous benchmark archive

- **v1 (2026-12-18/19, KZ-only, 2 arms, 12 runs):** [`benchmarks/mcp-vs-web/README.md`](../mcp-vs-web/README.md) (`web` vs `mcp`, 3 KZ prompts x 2 repeats).
