# Benchmark: WebSearch vs CareerFlow MCP 0.5.0 vs New CareerFlow MCP

- **Generated:** 2026-12-19 13:18 UTC
- **Resolved model(s):** claude-haiku-5-5, claude-opus-5-5 (effort: medium)
- **Completed runs:** 30 / 30 (errors: 0, timeouts: 0)
- **Arms:** web, mcp_0_5_0, mcp_new
- **Versions:** `mcp_new` v0.5.0 @ `bcc50b6 (dirty)` vs `mcp_0_5_0` v0.5.0 (preinstalled_venv) | timeout=600s
- **Data stability:** verified identical market snapshot before and after the run.

## Overall medians across completed runs

| Metric | WebSearch + WebFetch | CareerFlow MCP 0.5.0 | CareerFlow MCP (new) |
| --- | ---: | ---: | ---: |
| Run status (ok / err / timeout) | 10 ok / 0 err / 0 timeout | 10 ok / 0 err / 0 timeout | 10 ok / 0 err / 0 timeout |
| Wall time (s) | 107.9s | 19.5s | 17.9s |
| Agent turns | 28.5 | 5.0 | 3.0 |
| Total tokens (incl. cache) | 115,968 | 42,772 | 35,694 |
| Output tokens | 8,491 | 1,944 | 1,910 |
| API-equivalent cost (USD) | $0.4236 | $0.1317 | $0.0983 |
| API-equivalent cost (KZT) | 220 ₸ | 68 ₸ | 51 ₸ |
| Unique URLs returned | 16.0 | 6.0 | 10.0 |
| Live URLs verified | 16.0 | 6.0 | 10.0 |
| Unique job boards | 3.0 | 1.5 | 1.5 |
| Quality trailer scored (%) | n/a (web) | 100% | 100% |
| Ground-truth count abs error | n/a (web) | 12.0 | 2.0 |
| Top-3 missing skills recall (tie-aware) | n/a (web) | 50% | 100% |

*Note: ground-truth count and missing-skill accuracy are scored only for MCP arms (web search does not query CareerFlow's database and is compared on speed, turns, tokens, cost, and live URLs/job boards).*

## New MCP vs MCP 0.5.0 (improvements & regressions)

| Metric | MCP 0.5.0 | New MCP | Verdict |
| --- | ---: | ---: | --- |
| Wall time (s) | 19.5s | 17.9s | IMPROVED (-8.2%) |
| Agent turns | 5.0 | 3.0 | IMPROVED (-40.0%) |
| Total tokens (incl. cache) | 42,772 | 35,694 | IMPROVED (-16.5%) |
| Output tokens | 1,944 | 1,910 | IMPROVED (-1.8%) |
| API-equivalent cost (USD) | $0.1317 | $0.0983 | IMPROVED (-25.3%) |
| Unique URLs returned | 6.0 | 10.0 | IMPROVED (+66.7%) |
| Live URLs verified | 6.0 | 10.0 | IMPROVED (+66.7%) |
| Ground-truth count abs error | 12.0 | 2.0 | IMPROVED (-83.3%) |
| Top-3 missing skills recall (%) | 50% | 100% | IMPROVED (+100.0%) |

## Per-prompt breakdown (medians)

| Prompt | Arm | Runs (ok/total) | Time (s) | Turns | Total tokens | Cost (USD) | URLs (live) | Quality (MCP only) | Sources |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| Kazakhstan DA fit + gaps (KZ) | `web` | 2/2 | 131.9s | 31.5 | 140,799 | $0.4854 | 21.0 (20) | n/a (web) | almati.gorodrabot.kz, hh.kz, hirekz.com, kazahstan.gorodrabot.kz, qyzmet.kz |
| Kazakhstan DA fit + gaps (KZ) | `mcp_0_5_0` | 2/2 | 22.1s | 5.0 | 59,446 | $0.1467 | 11.5 (12) | err=3 / gaps=33% | freehire.me, hh.kz, hh.ru |
| Kazakhstan DA fit + gaps (KZ) | `mcp_new` | 2/2 | 18.5s | 3.0 | 35,694 | $0.1198 | 10.0 (10) | err=4 / gaps=100% | freehire.me, hh.kz |
| Compare DA vs DS vs DE (KZ) | `web` | 2/2 | 105.9s | 28.5 | 101,853 | $0.3852 | 11.0 (11) | n/a (web) | hh.kz |
| Compare DA vs DS vs DE (KZ) | `mcp_0_5_0` | 2/2 | 12.1s | 5.0 | 22,948 | $0.0747 | 0.0 (0) | — | — |
| Compare DA vs DS vs DE (KZ) | `mcp_new` | 2/2 | 13.3s | 5.0 | 32,514 | $0.0718 | 0.0 (0) | — | — |
| Remote Backend open to KZ with salary | `web` | 2/2 | 78.8s | 10.0 | 44,624 | $0.2093 | 16.5 (16) | n/a (web) | Himalayas, RemoteOK, Remotive |
| Remote Backend open to KZ with salary | `mcp_0_5_0` | 2/2 | 27.2s | 4.0 | 42,772 | $0.1478 | 14.0 (14) | — | Himalayas, hh.kz, hh.ru |
| Remote Backend open to KZ with salary | `mcp_new` | 2/2 | 27.0s | 4.0 | 42,511 | $0.1473 | 15.0 (15) | — | Himalayas, hh.kz, hh.ru |
| Moscow ML/DS fit + gaps (RU) | `web` | 2/2 | 97.0s | 22.5 | 128,722 | $0.4106 | 17.5 (17) | n/a (web) | Habr Career, getmatch.ru, hh.ru, skillstat.ru, workaem.com |
| Moscow ML/DS fit + gaps (RU) | `mcp_0_5_0` | 2/2 | 20.5s | 4.5 | 59,397 | $0.1488 | 6.0 (6) | err=21 / gaps=67% | freehire.me, hh.ru |
| Moscow ML/DS fit + gaps (RU) | `mcp_new` | 2/2 | 18.2s | 3.0 | 36,533 | $0.1012 | 10.0 (10) | err=0 / gaps=100% | freehire.me, hh.ru |
| Compare Backend vs ML vs DA (RU) | `web` | 2/2 | 178.6s | 43.0 | 242,438 | $0.6056 | 14.0 (14) | n/a (web) | Habr Career, dzen.guru, hh.ru, tproger.ru, xn----8sbag2aehcd5adl2ah.xn--p1ai |
| Compare Backend vs ML vs DA (RU) | `mcp_0_5_0` | 2/2 | 13.3s | 5.0 | 23,531 | $0.0816 | 0.0 (0) | — | — |
| Compare Backend vs ML vs DA (RU) | `mcp_new` | 2/2 | 12.1s | 2.0 | 21,492 | $0.0645 | 0.0 (0) | — | — |

## Server ground truth snapshot (POST /market/vacancies/match)

- `p1_kz_da_fit` (KZ, `missing_max=2`): matched=31, ready(<=1)=23, counts={'all': 71, 'exact': 7, 'one': 16, 'almost': 12, 'matched': 35}, top3_eligible=[tableau, machine learning, etl], top_missing: tableau (5, only=4), machine learning (4, only=2), etl (4, only=1), a/b testing (3, only=2), product analytics (3, only=2)
- `p4_moscow_ml_fit_ru` (RU, `missing_max=1`): matched=27, ready(<=1)=27, counts={'all': 575, 'exact': 1, 'one': 26, 'almost': 129, 'matched': 156}, top3_eligible=[machine learning, llm, prototyping], top_missing: machine learning (97, only=15), llm (67, only=4), prototyping (18, only=0), c++ (13, only=1), computer vision (12, only=0)
