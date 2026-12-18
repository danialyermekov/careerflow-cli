# CareerFlow MCP + Skill vs Standard Web Search Benchmark

- **Generated (UTC):** 2026-12-18 19:52
- **Model(s):** claude-haiku-5-5, claude-opus-5-5
- **Effort:** medium
- **Completed runs:** 12 ok / 12 total (Web: 6, MCP: 6)
- **Exchange rate for KZT display:** 1 USD = 520 KZT

## Overall medians (all prompts combined)

| Metric | WebSearch + WebFetch | CareerFlow MCP + Skill | Diff |
| --- | ---: | ---: | ---: |
| Wall time (s) | 104.8s | 23.7s | 4.4x faster/cheaper |
| Agent turns | 25.0 | 5.0 | 5.0x faster/cheaper |
| Total tokens (incl. cache) | 92,866 | 22,358 | 4.2x faster/cheaper |
| Output tokens | 6,456 | 1,918 | 3.4x faster/cheaper |
| API-equivalent cost (USD) | $0.3623 | $0.1103 | 3.3x faster/cheaper |
| API-equivalent cost (KZT) | 188 ₸ | 57 ₸ | 3.3x faster/cheaper |
| Unique URLs returned | 13.0 | 8.0 | 0.6x more |
| Unique job boards | 1.0 | 2.0 | 2.0x more |

## Per-prompt breakdown (medians)

| Prompt | Arm | Runs | Time (s) | Turns | Total tokens | Cost (USD) | URLs | Live / Bot-wall / Dead | Sources |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Astana DS/ML fit + gaps | `web` | 2 | 109.2s | 28.0 | 162,435 | $0.4156 | 13.0 | 11 / 2 / 0 | astanahub.com, dsml.kz, hh.kz, qsamruk.kz, t.me |
| Astana DS/ML fit + gaps | `mcp` | 2 | 23.7s | 5.0 | 35,212 | $0.1174 | 8.0 | 8 / 0 / 0 | freehire.me, hh.kz |
| Compare DA vs DS vs DE (KZ) | `web` | 2 | 112.3s | 26.5 | 92,866 | $0.3809 | 5.5 | 6 / 0 / 0 | hh.kz |
| Compare DA vs DS vs DE (KZ) | `mcp` | 2 | 15.8s | 5.0 | 18,108 | $0.0662 | 0.0 | 0 / 0 / 0 | — |
| Remote Backend open to KZ with salary | `web` | 2 | 68.1s | 8.0 | 42,407 | $0.1941 | 14.0 | 14 / 0 / 0 | Habr Career, Himalayas |
| Remote Backend open to KZ with salary | `mcp` | 2 | 25.9s | 3.0 | 22,358 | $0.1192 | 19.0 | 19 / 0 / 0 | Himalayas, freehire.me, hh.kz |
