"""Deterministic A/B benchmark: Claude Code (WebSearch/WebFetch) vs Claude Code (CareerFlow MCP + Skill).

Runs isolated, counterbalanced headless `claude -p --output-format json` pairs using your Claude Code
OAuth subscription (explicitly strips `ANTHROPIC_API_KEY` so your API balance is never charged).

Usage:
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --runs 3 --effort medium
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --dry-run
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --resume benchmarks/mcp-vs-web/results/<dir>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

BENCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = BENCH_DIR.parent.parent
DEFAULT_OUT_ROOT = BENCH_DIR / 'results'
API_WARMUP_URL = 'https://careerflow.live/market/history?days=7'

FORMAT_INSTRUCTION = (
    'Отвечай кратко и по делу: сначала компактная Markdown-таблица с прямыми ссылками (если запрашивались вакансии) '
    'или цифрами по ролям, затем 3-5 коротких буллетов со сводкой. Без воды и общих советов.'
)


@dataclass(frozen=True)
class BenchPrompt:
    prompt_id: str
    title: str
    text: str


PROMPTS: tuple[BenchPrompt, ...] = (
    BenchPrompt(
        prompt_id='p1_astana_ds_ml_fit',
        title='Astana DS/ML fit + gaps',
        text=(
            'Найди актуальные открытые вакансии Data Scientist и Machine Learning Engineer в Астане '
            'для кандидата с навыками: Python, SQL, scikit-learn, Docker. '
            'Покажи до 10 лучших совпадений (предпочтительно где не хватает <= 2 навыков) с прямыми ссылками, '
            'укажи зарплату если есть, и назови топ-3 недостающих навыка по этим вакансиям. '
            + FORMAT_INSTRUCTION
        ),
    ),
    BenchPrompt(
        prompt_id='p2_compare_da_ds_de',
        title='Compare DA vs DS vs DE (KZ)',
        text=(
            'Сравни текущий рынок IT-вакансий Казахстана для Data Analyst, Data Scientist и Data Engineer: '
            'число открытых вакансий (КЗ и удалёнка), новые за последнюю неделю, доля джунов, '
            'медианная месячная зарплата раздельно по валютам (KZT/USD) с размером выборки n и топ-5 навыков по каждой роли. '
            + FORMAT_INSTRUCTION
        ),
    ),
    BenchPrompt(
        prompt_id='p3_remote_backend_kz',
        title='Remote Backend open to KZ with salary',
        text=(
            'Найди до 15 актуальных удалённых Backend-вакансий с указанной зарплатой, куда берут кандидатов '
            'из Казахстана (worldwide или Казахстан в списке стран). Дай прямые ссылки, компанию, зарплату и источник. '
            + FORMAT_INSTRUCTION
        ),
    ),
)

URL_RE = re.compile(r'https?://[^\s<>()\[\]"`\'*]+')
KNOWN_JOB_DOMAINS: dict[str, str] = {
    'hh.kz': 'hh.kz',
    'hh.ru': 'hh.ru',
    'freehire.me': 'freehire.me',
    'himalayas.app': 'Himalayas',
    'remoteok.com': 'RemoteOK',
    'linkedin.com': 'LinkedIn',
    'djinni.co': 'Djinni',
    'habr.com': 'Habr Career',
    'career.habr.com': 'Habr Career',
    'kolesa.kz': 'Kolesa',
    'kaspi.kz': 'Kaspi',
    'wellfound.com': 'Wellfound',
    'weworkremotely.com': 'WWR',
    'remotive.com': 'Remotive',
}


def load_skill_prompt() -> str:
    """Load `skills/careerflow/SKILL.md` from the repository."""
    local_path = REPO_ROOT / 'skills' / 'careerflow' / 'SKILL.md'
    if local_path.is_file():
        raw = local_path.read_text(encoding='utf-8')
    else:
        raw = (
            'Use the connected `careerflow` MCP tools (`market_overview`, `search_vacancies`, `top_skills`, '
            '`salary_stats`, `compare_professions`, `match_skills_to_vacancies`) for live Kazakhstan IT '
            'job-market queries. Keep currencies separate, report sample sizes `n`, and include direct URLs.'
        )
    stripped = re.sub(r'^---\r?\n.*?\r?\n---\r?\n', '', raw, count=1, flags=re.DOTALL).strip()
    return (
        'You have the CareerFlow MCP server connected. Use ONLY the `careerflow` MCP tools to answer.\n\n'
        + stripped
    )


def warmup_api() -> float:
    """Warm up careerflow.live so Render cold start does not skew the first MCP run."""
    t0 = time.perf_counter()
    with httpx.Client(timeout=45.0) as client:
        resp = client.get(API_WARMUP_URL)
        resp.raise_for_status()
    return time.perf_counter() - t0


def extract_urls(text: str) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for raw in URL_RE.findall(text or ''):
        cleaned = raw.rstrip('.,;:!?')
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            urls.append(cleaned)
    return urls


def classify_sources(urls: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for url in urls:
        host = (urlparse(url).hostname or '').lower().removeprefix('www.')
        label = None
        for domain, pretty in KNOWN_JOB_DOMAINS.items():
            if host == domain or host.endswith('.' + domain):
                label = pretty
                break
        if label is None and host:
            label = host
        if label and label not in seen:
            seen.add(label)
            found.append(label)
    return found


def verify_urls(urls: list[str], *, limit: int = 20) -> dict[str, int]:
    """Politely check extracted URLs; distinguish live (2xx/3xx), bot-walled (403/429), and dead (404/err)."""
    counts = {'checked': 0, 'live': 0, 'bot_walled': 0, 'dead': 0}
    if not urls:
        return counts
    headers = {'User-Agent': 'careerflow-benchmark/1.0'}
    with httpx.Client(timeout=8.0, follow_redirects=True, headers=headers) as client:
        for url in urls[:limit]:
            counts['checked'] += 1
            try:
                resp = client.head(url)
                if resp.status_code == 405:
                    resp = client.get(url)
                code = resp.status_code
                if 200 <= code < 400:
                    counts['live'] += 1
                elif code in {401, 403, 429, 999}:
                    counts['bot_walled'] += 1
                else:
                    counts['dead'] += 1
            except httpx.HTTPError:
                counts['dead'] += 1
    return counts


def build_claude_command(
    *,
    claude_bin: str,
    prompt_text: str,
    arm: str,
    model: str,
    effort: str,
    mcp_config_path: Path,
    skill_prompt: str,
) -> list[str]:
    cmd = [
        claude_bin,
        '-p',
        prompt_text,
        '--output-format',
        'json',
        '--model',
        model,
        '--effort',
        effort,
        '--no-session-persistence',
        '--disable-slash-commands',
        '--no-chrome',
        '--setting-sources=local',
        '--strict-mcp-config',
        '--mcp-config',
        str(mcp_config_path),
        '--permission-mode',
        'dontAsk',
        '--permission-prompts',
        'none',
    ]
    if arm == 'web':
        cmd.extend([
            '--tools=WebSearch,WebFetch',
            '--allowedTools',
            'WebSearch,WebFetch',
        ])
    elif arm == 'mcp':
        cmd.extend([
            '--tools=',
            '--allowedTools',
            'mcp__careerflow__*',
            '--append-system-prompt',
            skill_prompt,
        ])
    else:
        raise ValueError(f'Unknown arm: {arm}')
    return cmd


def _is_quota_error(payload: dict[str, Any], stderr: str) -> bool:
    hay = f"{payload.get('result', '')} {stderr}".lower()
    markers = ('rate limit', 'usage limit', 'limit reached', 'quota', 'too many requests', 'overloaded')
    return bool(payload.get('is_error')) and any(m in hay for m in markers)


def run_single(
    *,
    claude_bin: str,
    prompt: BenchPrompt,
    arm: str,
    repeat: int,
    model: str,
    effort: str,
    mcp_config_path: Path,
    skill_prompt: str,
    timeout_s: int,
    check_urls: bool,
    answers_dir: Path,
) -> tuple[dict[str, Any], bool]:
    """Execute one isolated run in a fresh empty temp dir. Returns (record, quota_hit)."""
    cmd = build_claude_command(
        claude_bin=claude_bin,
        prompt_text=prompt.text,
        arm=arm,
        model=model,
        effort=effort,
        mcp_config_path=mcp_config_path,
        skill_prompt=skill_prompt,
    )
    env = dict(os.environ)
    env.pop('ANTHROPIC_API_KEY', None)
    env['CAREERFLOW_NO_UPDATE_CHECK'] = '1'
    env['PYTHONUTF8'] = '1'

    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='cf-bench-') as tmp_cwd:
        try:
            proc = subprocess.run(
                cmd,
                cwd=tmp_cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=timeout_s,
                check=False,
            )
            timed_out = False
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            proc = subprocess.CompletedProcess(
                cmd,
                returncode=124,
                stdout=(exc.stdout or '') if isinstance(exc.stdout, str) else '',
                stderr=(exc.stderr or '') if isinstance(exc.stderr, str) else '',
            )
    wall_s = round(time.perf_counter() - t0, 2)

    raw_json: dict[str, Any] = {}
    stdout_clean = (proc.stdout or '').strip()
    if stdout_clean:
        try:
            raw_json = json.loads(stdout_clean)
        except json.JSONDecodeError:
            for line in reversed(stdout_clean.splitlines()):
                line = line.strip()
                if line.startswith('{') and line.endswith('}'):
                    try:
                        raw_json = json.loads(line)
                        break
                    except json.JSONDecodeError:
                        pass

    usage = raw_json.get('usage') if isinstance(raw_json.get('usage'), dict) else {}
    model_usage = raw_json.get('modelUsage') if isinstance(raw_json.get('modelUsage'), dict) else {}
    resolved_models = sorted(model_usage.keys())
    result_text = str(raw_json.get('result') or '')

    answer_file = answers_dir / f'{prompt.prompt_id}_{arm}_r{repeat}.md'
    answer_file.write_text(result_text, encoding='utf-8')

    urls = extract_urls(result_text)
    sources = classify_sources(urls)
    url_stats = verify_urls(urls) if check_urls else {'checked': 0, 'live': 0, 'bot_walled': 0, 'dead': 0}

    in_tok = int(usage.get('input_tokens') or 0)
    cache_create = int(usage.get('cache_creation_input_tokens') or 0)
    cache_read = int(usage.get('cache_read_input_tokens') or 0)
    out_tok = int(usage.get('output_tokens') or 0)
    total_tok = in_tok + cache_create + cache_read + out_tok
    cost_usd = float(raw_json.get('total_cost_usd') or 0.0)
    quota_hit = _is_quota_error(raw_json, proc.stderr or '')

    record: dict[str, Any] = {
        'timestamp_utc': datetime.now(UTC).isoformat(),
        'prompt_id': prompt.prompt_id,
        'prompt_title': prompt.title,
        'arm': arm,
        'repeat': repeat,
        'requested_model': model,
        'resolved_models': resolved_models,
        'effort': effort,
        'returncode': proc.returncode,
        'timed_out': timed_out,
        'is_error': bool(raw_json.get('is_error')) or proc.returncode != 0,
        'quota_hit': quota_hit,
        'wall_seconds': wall_s,
        'duration_ms': int(raw_json.get('duration_ms') or 0),
        'duration_api_ms': int(raw_json.get('duration_api_ms') or 0),
        'num_turns': int(raw_json.get('num_turns') or 0),
        'input_tokens': in_tok,
        'cache_creation_tokens': cache_create,
        'cache_read_tokens': cache_read,
        'output_tokens': out_tok,
        'total_tokens': total_tok,
        'total_cost_usd': round(cost_usd, 6),
        'urls_count': len(urls),
        'sources': sources,
        'url_check': url_stats,
        'has_salary_figures': bool(re.search(r'(KZT|₸|USD|\$|EUR|€|\b[0-9]{3}\s?[0-9]{3}\b)', result_text)),
        'has_sample_size_n': bool(re.search(r'\bn\s*=\s*\d+', result_text, flags=re.IGNORECASE)),
        'answer_file': answer_file.name,
        'stderr_preview': (proc.stderr or '').strip()[:300],
    }
    return record, quota_hit


def _med(values: list[float]) -> float:
    return float(statistics.median(values)) if values else 0.0


def _fmt_ratio(a: float, b: float) -> str:
    if a <= 0 or b <= 0:
        return '—'
    return f'{a / b:.1f}x'


def generate_report(records: list[dict[str, Any]], *, out_dir: Path, kzt_rate: float) -> str:
    ok = [r for r in records if not r.get('is_error')]
    web_ok = [r for r in ok if r['arm'] == 'web']
    mcp_ok = [r for r in ok if r['arm'] == 'mcp']

    models = sorted({m for r in ok for m in (r.get('resolved_models') or [])})
    efforts = sorted({str(r.get('effort', '')) for r in ok if r.get('effort')})

    lines: list[str] = [
        '# CareerFlow MCP + Skill vs Standard Web Search Benchmark',
        '',
        f'- **Generated (UTC):** {datetime.now(UTC).strftime("%Y-%m-%d %H:%M")}',
        f'- **Model(s):** {", ".join(models) or "unknown"}',
        f'- **Effort:** {", ".join(efforts) or "unknown"}',
        f'- **Completed runs:** {len(ok)} ok / {len(records)} total (Web: {len(web_ok)}, MCP: {len(mcp_ok)})',
        f'- **Exchange rate for KZT display:** 1 USD = {kzt_rate:.0f} KZT',
        '',
        '## Overall medians (all prompts combined)',
        '',
        '| Metric | WebSearch + WebFetch | CareerFlow MCP + Skill | Diff |',
        '| --- | ---: | ---: | ---: |',
    ]

    def _row(label: str, web_vals: list[float], mcp_vals: list[float], fmt: str, ratio_dir: str = 'lower_better') -> str:
        wm, mm = _med(web_vals), _med(mcp_vals)
        w_str = fmt.format(wm) if web_vals else '—'
        m_str = fmt.format(mm) if mcp_vals else '—'
        if ratio_dir == 'lower_better':
            diff = f'{_fmt_ratio(wm, mm)} faster/cheaper' if (wm > 0 and mm > 0) else '—'
        elif ratio_dir == 'higher_better':
            diff = f'{_fmt_ratio(mm, wm)} more' if (wm > 0 and mm > 0) else '—'
        else:
            diff = '—'
        return f'| {label} | {w_str} | {m_str} | {diff} |'

    lines.extend([
        _row('Wall time (s)', [r['wall_seconds'] for r in web_ok], [r['wall_seconds'] for r in mcp_ok], '{:.1f}s'),
        _row('Agent turns', [r['num_turns'] for r in web_ok], [r['num_turns'] for r in mcp_ok], '{:.1f}'),
        _row('Total tokens (incl. cache)', [r['total_tokens'] for r in web_ok], [r['total_tokens'] for r in mcp_ok], '{:,.0f}'),
        _row('Output tokens', [r['output_tokens'] for r in web_ok], [r['output_tokens'] for r in mcp_ok], '{:,.0f}'),
        _row('API-equivalent cost (USD)', [r['total_cost_usd'] for r in web_ok], [r['total_cost_usd'] for r in mcp_ok], '${:.4f}'),
        _row(
            'API-equivalent cost (KZT)',
            [r['total_cost_usd'] * kzt_rate for r in web_ok],
            [r['total_cost_usd'] * kzt_rate for r in mcp_ok],
            '{:.0f} ₸',
        ),
        _row('Unique URLs returned', [r['urls_count'] for r in web_ok], [r['urls_count'] for r in mcp_ok], '{:.1f}', 'higher_better'),
        _row('Unique job boards', [len(r['sources']) for r in web_ok], [len(r['sources']) for r in mcp_ok], '{:.1f}', 'higher_better'),
        '',
        '## Per-prompt breakdown (medians)',
        '',
        '| Prompt | Arm | Runs | Time (s) | Turns | Total tokens | Cost (USD) | URLs | Live / Bot-wall / Dead | Sources |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |',
    ])

    for prompt in PROMPTS:
        for arm in ('web', 'mcp'):
            sub = [r for r in ok if r['prompt_id'] == prompt.prompt_id and r['arm'] == arm]
            if not sub:
                continue
            src_union = sorted({s for r in sub for s in r.get('sources', [])})
            live = round(_med([r['url_check']['live'] for r in sub]))
            walled = round(_med([r['url_check']['bot_walled'] for r in sub]))
            dead = round(_med([r['url_check']['dead'] for r in sub]))
            lines.append(
                f"| {prompt.title} | `{arm}` | {len(sub)} "
                f"| {_med([r['wall_seconds'] for r in sub]):.1f}s "
                f"| {_med([r['num_turns'] for r in sub]):.1f} "
                f"| {_med([r['total_tokens'] for r in sub]):,.0f} "
                f"| ${_med([r['total_cost_usd'] for r in sub]):.4f} "
                f"| {_med([r['urls_count'] for r in sub]):.1f} "
                f"| {live} / {walled} / {dead} "
                f"| {', '.join(src_union) or '—'} |"
            )

    errors = [r for r in records if r.get('is_error')]
    if errors:
        lines.extend(['', '## Failed / interrupted runs', ''])
        for err in errors:
            lines.append(
                f"- `{err['prompt_id']}` `{err['arm']}` r{err['repeat']}: "
                f"rc={err['returncode']}, timed_out={err['timed_out']}, quota_hit={err['quota_hit']} "
                f"({err.get('stderr_preview') or 'see raw_runs.jsonl'})"
            )

    report_text = '\n'.join(lines) + '\n'
    (out_dir / 'report.md').write_text(report_text, encoding='utf-8')
    (out_dir / 'summary.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
    return report_text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Deterministic Claude Code A/B benchmark: Web vs CareerFlow MCP.')
    parser.add_argument('--model', default='opus', help='Claude model alias or full ID (default: opus)')
    parser.add_argument('--effort', choices=('low', 'medium', 'high', 'xhigh', 'max'), default='medium', help='Claude effort level (default: medium)')
    parser.add_argument('--runs', type=int, default=2, help='Repeats per prompt per arm (default: 2 -> 12 runs total)')
    parser.add_argument('--prompts', nargs='*', choices=[p.prompt_id for p in PROMPTS], default=None, help='Subset of prompt IDs to run')
    parser.add_argument('--timeout', type=int, default=180, help='Per-run timeout in seconds (default: 180)')
    parser.add_argument('--kzt-rate', type=float, default=520.0, help='USD to KZT rate for display (default: 520)')
    parser.add_argument('--no-url-check', action='store_true', help='Skip HTTP liveness check on extracted URLs')
    parser.add_argument('--resume', type=Path, default=None, help='Resume an earlier benchmark output directory')
    parser.add_argument('--dry-run', action='store_true', help='Print commands and pre-flight checks without calling Claude')
    args = parser.parse_args(argv)

    claude_bin = shutil.which('claude')
    if not claude_bin:
        print('ERROR: `claude` CLI not found on PATH.', file=sys.stderr)
        return 2

    selected_prompts = [p for p in PROMPTS if not args.prompts or p.prompt_id in args.prompts]
    skill_prompt = load_skill_prompt()

    if args.resume:
        out_dir = args.resume.resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        stamp = datetime.now().strftime('%Y-%m-%d_%H%M%S')
        out_dir = DEFAULT_OUT_ROOT / f'{stamp}_{args.model}_{args.effort}'
        out_dir.mkdir(parents=True, exist_ok=True)

    answers_dir = out_dir / 'answers'
    answers_dir.mkdir(parents=True, exist_ok=True)
    raw_log = out_dir / 'raw_runs.jsonl'

    # Ephemeral MCP configs live inside a temp directory so local interpreter paths never pollute results/.
    with tempfile.TemporaryDirectory(prefix='cf-bench-cfg-') as cfg_tmp:
        cfg_dir = Path(cfg_tmp)
        empty_mcp_cfg = cfg_dir / 'mcp_empty.json'
        empty_mcp_cfg.write_text(json.dumps({'mcpServers': {}}, indent=2), encoding='utf-8')

        cf_mcp_cfg = cfg_dir / 'mcp_careerflow.json'
        cf_mcp_cfg.write_text(
            json.dumps(
                {
                    'mcpServers': {
                        'careerflow': {
                            'command': sys.executable,
                            'args': ['-m', 'careerflow_cli.main', 'mcp'],
                            'env': {'CAREERFLOW_NO_UPDATE_CHECK': '1', 'PYTHONUTF8': '1'},
                        }
                    }
                },
                indent=2,
            ),
            encoding='utf-8',
        )

        records: list[dict[str, Any]] = []
        done_keys: set[tuple[str, str, int]] = set()
        if raw_log.is_file():
            for line in raw_log.read_text(encoding='utf-8').splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                records.append(rec)
                if not rec.get('is_error'):
                    done_keys.add((rec['prompt_id'], rec['arm'], int(rec['repeat'])))

        if os.environ.get('ANTHROPIC_API_KEY'):
            print('Note: ANTHROPIC_API_KEY detected in env — stripping it in child processes so Claude uses OAuth.')

        print(f'Output dir: {out_dir}')
        print(f'Model: {args.model} | Effort: {args.effort} | Prompts: {len(selected_prompts)} | Runs/prompt: {args.runs}')

        schedule: list[tuple[BenchPrompt, str, int]] = []
        for repeat in range(1, args.runs + 1):
            arm_order = ('web', 'mcp') if repeat % 2 == 1 else ('mcp', 'web')
            for prompt in selected_prompts:
                for arm in arm_order:
                    if (prompt.prompt_id, arm, repeat) not in done_keys:
                        schedule.append((prompt, arm, repeat))

        if args.dry_run:
            print(f'Dry run: {len(schedule)} runs planned (0 Claude tokens spent).')
            for prompt, arm, repeat in schedule[:4]:
                cfg_path = empty_mcp_cfg if arm == 'web' else cf_mcp_cfg
                cmd = build_claude_command(
                    claude_bin=claude_bin,
                    prompt_text='<prompt>',
                    arm=arm,
                    model=args.model,
                    effort=args.effort,
                    mcp_config_path=cfg_path,
                    skill_prompt='<SKILL.md>',
                )
                print(f'  [{prompt.prompt_id} | {arm} | r{repeat}] {" ".join(cmd)}')
            return 0

        print('Warming up careerflow.live API...')
        warm_s = warmup_api()
        print(f'API warm ({warm_s:.2f}s). Starting {len(schedule)} isolated runs...\n')

        for idx, (prompt, arm, repeat) in enumerate(schedule, start=1):
            print(f'[{idx}/{len(schedule)}] {prompt.prompt_id} | arm={arm} | repeat={repeat} ...', flush=True)
            cfg_path = empty_mcp_cfg if arm == 'web' else cf_mcp_cfg
            rec, quota_hit = run_single(
                claude_bin=claude_bin,
                prompt=prompt,
                arm=arm,
                repeat=repeat,
                model=args.model,
                effort=args.effort,
                mcp_config_path=cfg_path,
                skill_prompt=skill_prompt,
                timeout_s=args.timeout,
                check_urls=not args.no_url_check,
                answers_dir=answers_dir,
            )
            records.append(rec)
            with raw_log.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')

            status = 'ERR' if rec['is_error'] else 'OK'
            print(
                f"   -> {status} | {rec['wall_seconds']:.1f}s | turns={rec['num_turns']} | "
                f"tokens={rec['total_tokens']:,} | cost=${rec['total_cost_usd']:.4f} | "
                f"urls={rec['urls_count']} ({', '.join(rec['sources']) or 'none'})",
                flush=True,
            )
            generate_report(records, out_dir=out_dir, kzt_rate=args.kzt_rate)

            if quota_hit:
                print(
                    f'\nQuota/rate limit reached. Saved all completed runs to {out_dir / "report.md"}.\n'
                    f'Resume later with: uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --resume "{out_dir}"',
                    file=sys.stderr,
                )
                return 1

    print(f'\nDone! Full report written to: {out_dir / "report.md"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
