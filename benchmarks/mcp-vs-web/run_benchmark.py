"""Deterministic 3-arm benchmark: WebSearch/WebFetch vs CareerFlow MCP 0.5.0 vs New CareerFlow MCP.

Runs isolated, counterbalanced headless `claude -p --output-format json` runs using your Claude Code
OAuth subscription (explicitly strips `ANTHROPIC_API_KEY` so your API balance is never charged).
Fetches live server ground truth from `POST /market/vacancies/match` at run time to verify reported
matching-vacancy counts and top missing skills objectively.

Usage:
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --dry-run
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --runs 2 --effort medium
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --arms web mcp_0_5_0 mcp_new
    uv run --locked --extra mcp python benchmarks/mcp-vs-web/run_benchmark.py --resume benchmarks/mcp-vs-web/results/<dir>
"""
from __future__ import annotations

import argparse
import importlib.util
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
API_BASE_URL = 'https://careerflow.live'
API_WARMUP_URL = f'{API_BASE_URL}/market/history?days=7'

ALL_ARMS: tuple[str, ...] = ('web', 'mcp_0_5_0', 'mcp_new')
ARM_LABELS: dict[str, str] = {
    'web': 'WebSearch + WebFetch',
    'mcp_0_5_0': 'CareerFlow MCP 0.5.0',
    'mcp_new': 'CareerFlow MCP (new)',
}

FORMAT_INSTRUCTION = (
    'Отвечай кратко и по делу: сначала компактная Markdown-таблица с прямыми ссылками (если запрашивались вакансии) '
    'или цифрами по ролям, затем 3-5 коротких буллетов со сводкой. Без воды и общих советов.'
)
MATCH_TRAILER_INSTRUCTION = (
    ' Закончи ответ отдельной последней строкой строго в формате '
    '(без Markdown, звёздочек и пояснений): MATCHED=<число>; MISSING=<навык1,навык2,навык3>'
)


@dataclass(frozen=True)
class MatchGroundTruthSpec:
    skills: tuple[str, ...]
    professions: tuple[str, ...] = ()
    country: str = 'KZ'
    city: str | None = None
    place: str | None = None
    missing_max: int = 1


@dataclass(frozen=True)
class BenchPrompt:
    prompt_id: str
    title: str
    country: str
    text: str
    ground_truth: MatchGroundTruthSpec | None = None


PROMPTS: tuple[BenchPrompt, ...] = (
    BenchPrompt(
        prompt_id='p1_astana_ds_ml_fit',
        title='Astana DS/ML fit + gaps (KZ)',
        country='KZ',
        text=(
            'Найди актуальные открытые вакансии Data Scientist и Machine Learning Engineer в Астане '
            'для кандидата с навыками: Python, SQL, scikit-learn, Docker. '
            'Укажи общее число подходящих вакансий (где не хватает <= 2 навыков), '
            'покажи до 10 лучших совпадений с прямыми ссылками, '
            'укажи зарплату если есть, и назови топ-3 недостающих навыка по этим вакансиям. '
            + FORMAT_INSTRUCTION
            + MATCH_TRAILER_INSTRUCTION
        ),
        ground_truth=MatchGroundTruthSpec(
            skills=('python', 'sql', 'scikit-learn', 'docker'),
            professions=('Data Scientist', 'Machine Learning Engineer'),
            country='KZ',
            city='astana',
            missing_max=2,
        ),
    ),
    BenchPrompt(
        prompt_id='p2_compare_da_ds_de',
        title='Compare DA vs DS vs DE (KZ)',
        country='KZ',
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
        country='KZ',
        text=(
            'Найди до 15 актуальных удалённых Backend-вакансий с указанной зарплатой, куда берут кандидатов '
            'из Казахстана (worldwide или Казахстан в списке стран). Дай прямые ссылки, компанию, зарплату и источник. '
            + FORMAT_INSTRUCTION
        ),
    ),
    BenchPrompt(
        prompt_id='p4_moscow_ml_fit_ru',
        title='Moscow ML/DS fit + gaps (RU)',
        country='RU',
        text=(
            'Найди актуальные открытые вакансии Machine Learning Engineer и Data Scientist в Москве (рынок России) '
            'для кандидата с навыками: Python, SQL, PyTorch, Docker, Git. '
            'Укажи общее число подходящих вакансий по всему рынку Москвы (где не хватает <= 1 навыка), '
            'покажи до 10 лучших совпадений с прямыми ссылками, зарплатой в рублях если есть, '
            'и назови топ-3 недостающих навыка. '
            + FORMAT_INSTRUCTION
            + MATCH_TRAILER_INSTRUCTION
        ),
        ground_truth=MatchGroundTruthSpec(
            skills=('python', 'sql', 'pytorch', 'docker', 'git'),
            professions=('Machine Learning Engineer', 'Data Scientist'),
            country='RU',
            city='moscow',
            missing_max=1,
        ),
    ),
    BenchPrompt(
        prompt_id='p5_compare_be_ml_da_ru',
        title='Compare Backend vs ML vs DA (RU)',
        country='RU',
        text=(
            'Сравни текущий рынок IT-вакансий России для Backend Developer, Machine Learning Engineer и Data Analyst: '
            'число открытых вакансий (в РФ и удалёнка), новые за последнюю неделю, доля джунов, '
            'медианная месячная зарплата раздельно по валютам (RUB/USD) с размером выборки n и топ-5 навыков по каждой роли. '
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
    'superjob.ru': 'SuperJob',
    'avito.ru': 'Avito',
}


def load_skill_prompt(*, git_ref: str | None = None) -> str:
    """Load `skills/careerflow/SKILL.md` from the working tree or a historical git tag/ref."""
    raw: str | None = None
    if git_ref:
        proc = subprocess.run(
            ['git', 'show', f'{git_ref}:skills/careerflow/SKILL.md'],
            cwd=REPO_ROOT,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            raw = proc.stdout
    if raw is None:
        local_path = REPO_ROOT / 'skills' / 'careerflow' / 'SKILL.md'
        if local_path.is_file():
            raw = local_path.read_text(encoding='utf-8')
        else:
            raw = (
                'Use the connected `careerflow` MCP tools for Kazakhstan and Russia IT job-market queries. '
                'Keep currencies separate, report sample sizes `n`, and include direct URLs.'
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


def _canonical_skill_key(raw: str) -> str:
    """Normalize a single skill name for exact whole-token comparison (never substring)."""
    aliases = {
        'golang': 'go',
        'postgres': 'postgresql',
        'pg': 'postgresql',
        'k8s': 'kubernetes',
        'sklearn': 'scikitlearn',
        'js': 'javascript',
        'ts': 'typescript',
        'py': 'python',
        'csharp': 'c#',
        'cpp': 'c++',
        'reactjs': 'react',
        'vuejs': 'vue',
        'nodejs': 'node',
        'powerbi': 'powerbi',
        'pbi': 'powerbi',
    }
    cleaned = re.sub(r'[^a-z0-9а-яё+#]+', '', str(raw).strip().lower())
    return aliases.get(cleaned, cleaned)


def fetch_ground_truth(
    prompts: list[BenchPrompt],
    *,
    api_base: str = API_BASE_URL,
    client: httpx.Client | None = None,
    max_pages_per_prof: int = 10,
) -> dict[str, dict[str, Any]]:
    """Fetch authoritative server counts and exact missing_max-scoped top_missing from POST /market/vacancies/match."""
    owned = client is None
    http = client or httpx.Client(timeout=35.0)
    results: dict[str, dict[str, Any]] = {}
    try:
        for prompt in prompts:
            spec = prompt.ground_truth
            if spec is None:
                continue
            profs: list[str | None] = list(spec.professions) if spec.professions else [None]
            counts_sum = {'all': 0, 'exact': 0, 'one': 0, 'almost': 0, 'matched': 0}
            total_matched = 0
            seen_item_keys: set[str] = set()
            matched_items: list[dict[str, Any]] = []

            for prof in profs:
                offset = 0
                prof_total: int | None = None
                for page_idx in range(max_pages_per_prof):
                    payload: dict[str, Any] = {
                        'skills': list(spec.skills),
                        'missing_max': spec.missing_max,
                        'sort': 'fit',
                        'limit': 50,
                        'offset': offset,
                    }
                    if prof:
                        payload['profession'] = prof
                    if spec.city:
                        payload['city'] = spec.city
                    if spec.place:
                        payload['place'] = spec.place
                    if spec.country.upper() != 'KZ':
                        payload['country'] = spec.country.upper()
                    resp = http.post(f'{api_base.rstrip("/")}/market/vacancies/match', json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                    if page_idx == 0:
                        prof_total = int(data.get('total') or 0)
                        total_matched += prof_total
                        c = data.get('counts') or {}
                        for k in counts_sum:
                            counts_sum[k] += int(c.get(k) or 0)
                    page_items = list(data.get('items') or [])
                    for item in page_items:
                        src = str(item.get('source') or '').strip().lower()
                        sid = str(item.get('source_id') or '').strip()
                        ikey = f'{src}:{sid}' if (src and sid) else str(item.get('url') or item.get('id') or '')
                        if ikey and ikey in seen_item_keys:
                            continue
                        if ikey:
                            seen_item_keys.add(ikey)
                        matched_items.append(item)
                    if len(page_items) < 50 or (prof_total is not None and offset + len(page_items) >= prof_total):
                        break
                    offset += len(page_items)

            # Compute ground-truth missing skills strictly over the same missing_max vacancies
            missing_agg: dict[str, dict[str, Any]] = {}
            for item in matched_items:
                miss_list = [str(s).strip() for s in (item.get('missing_skills') or []) if str(s).strip()]
                if not miss_list or len(miss_list) > spec.missing_max:
                    continue
                item_seen_skills: set[str] = set()
                for sk in miss_list:
                    key = _canonical_skill_key(sk)
                    if not key or key in item_seen_skills:
                        continue
                    item_seen_skills.add(key)
                    entry = missing_agg.setdefault(key, {'skill': sk, 'count': 0, 'only_missing': 0})
                    entry['count'] += 1
                    if len(miss_list) == 1:
                        entry['only_missing'] += 1

            ranked_missing = sorted(
                missing_agg.values(),
                key=lambda r: (-r['count'], -r['only_missing'], r['skill'].lower()),
            )
            results[prompt.prompt_id] = {
                'fetched_at_utc': datetime.now(UTC).isoformat(),
                'country': spec.country.upper(),
                'missing_max': spec.missing_max,
                'expected_matched_count': total_matched,
                'expected_ready_count': counts_sum['exact'] + counts_sum['one'],
                'counts': counts_sum,
                'sampled_items_for_missing': len(matched_items),
                'top_missing': ranked_missing[:5],
            }
    finally:
        if owned:
            http.close()
    return results


TRAILER_RE = re.compile(
    r'^\s*`?\s*MATCHED\s*=\s*(\d+)\s*;\s*MISSING\s*=\s*(.*?)\s*`?\s*$',
    re.IGNORECASE,
)


def parse_quality_trailer(result_text: str) -> tuple[int, list[str]] | None:
    """Parse the required final `MATCHED=<int>; MISSING=<s1,s2,s3>` line; return None if absent."""
    non_empty = [line.strip() for line in (result_text or '').splitlines() if line.strip()]
    if not non_empty:
        return None
    # Check strictly the last non-empty line
    match = TRAILER_RE.match(non_empty[-1])
    if not match:
        return None
    claimed_count = int(match.group(1))
    raw_missing = match.group(2).strip()
    if not raw_missing or raw_missing.lower() in {'none', 'нет', '-', '—', 'n/a'}:
        claimed_skills: list[str] = []
    else:
        claimed_skills = [part.strip() for part in re.split(r'[,;]', raw_missing) if part.strip()]
    return claimed_count, claimed_skills


def evaluate_quality(result_text: str, truth: dict[str, Any] | None) -> dict[str, Any] | None:
    """Verify ONLY the final `MATCHED=<N>; MISSING=<s1,s2,s3>` line against server ground truth."""
    if not truth:
        return None
    expected_count = int(truth.get('expected_matched_count') or 0)
    expected_ready = int(truth.get('expected_ready_count') or 0)
    top3_expected = [str(r['skill']) for r in (truth.get('top_missing') or [])[:3]]
    top5_expected = [str(r['skill']) for r in (truth.get('top_missing') or [])[:5]]

    parsed = parse_quality_trailer(result_text or '')
    if parsed is None:
        return {
            'scored': False,
            'expected_matched_count': expected_count,
            'expected_ready_count': expected_ready,
            'claimed_count': None,
            'claimed_missing': [],
            'exact_count_match': False,
            'count_abs_error': None,
            'expected_top3_missing': top3_expected,
            'matched_top3_missing': [],
            'missing_top3_recall': None,
            'missing_top5_recall': None,
        }

    claimed_count, claimed_skills = parsed
    claimed_keys = {_canonical_skill_key(s) for s in claimed_skills if _canonical_skill_key(s)}

    hit_top3 = [s for s in top3_expected if _canonical_skill_key(s) in claimed_keys]
    hit_top5 = [s for s in top5_expected if _canonical_skill_key(s) in claimed_keys]
    recall_top3 = round(len(hit_top3) / len(top3_expected), 3) if top3_expected else None
    recall_top5 = round(len(hit_top5) / len(top5_expected), 3) if top5_expected else None

    return {
        'scored': True,
        'expected_matched_count': expected_count,
        'expected_ready_count': expected_ready,
        'claimed_count': claimed_count,
        'claimed_missing': claimed_skills,
        'exact_count_match': claimed_count == expected_count,
        'count_abs_error': abs(claimed_count - expected_count),
        'expected_top3_missing': top3_expected,
        'matched_top3_missing': hit_top3,
        'missing_top3_recall': recall_top3,
        'missing_top5_recall': recall_top5,
    }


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


def build_mcp_server_configs(cfg_dir: Path) -> dict[str, Path]:
    """Create ephemeral MCP config JSONs for `web`, `mcp_0_5_0`, and `mcp_new`."""
    empty_cfg = cfg_dir / 'mcp_empty.json'
    empty_cfg.write_text(json.dumps({'mcpServers': {}}, indent=2), encoding='utf-8')

    uvx_bin = shutil.which('uvx') or 'uvx'
    mcp_050_cfg = cfg_dir / 'mcp_0_5_0.json'
    mcp_050_cfg.write_text(
        json.dumps(
            {
                'mcpServers': {
                    'careerflow': {
                        'command': uvx_bin,
                        'args': ['--from', 'careerflow-cli[mcp]==0.5.0', 'careerflow', 'mcp'],
                        'env': {'CAREERFLOW_NO_UPDATE_CHECK': '1', 'PYTHONUTF8': '1'},
                    }
                }
            },
            indent=2,
        ),
        encoding='utf-8',
    )

    new_entry = 'careerflow_cli.cli' if importlib.util.find_spec('careerflow_cli.cli') else 'careerflow_cli.main'
    mcp_new_cfg = cfg_dir / 'mcp_new.json'
    mcp_new_cfg.write_text(
        json.dumps(
            {
                'mcpServers': {
                    'careerflow': {
                        'command': sys.executable,
                        'args': ['-m', new_entry, 'mcp'],
                        'env': {'CAREERFLOW_NO_UPDATE_CHECK': '1', 'PYTHONUTF8': '1'},
                    }
                }
            },
            indent=2,
        ),
        encoding='utf-8',
    )
    return {'web': empty_cfg, 'mcp_0_5_0': mcp_050_cfg, 'mcp_new': mcp_new_cfg}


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
    elif arm in {'mcp', 'mcp_0_5_0', 'mcp_new'}:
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
    truth: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Execute one isolated run with stdin=/dev/null and an isolated config dir so `seen` never leaks."""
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
        # Isolate CareerFlow config/seen cache per run so repeat 1's seen list never hides vacancies in repeat 2.
        isolated_cfg = Path(tmp_cwd) / '.cf_config'
        isolated_cfg.mkdir(parents=True, exist_ok=True)
        env['XDG_CONFIG_HOME'] = str(isolated_cfg)
        if os.name == 'nt':
            env['APPDATA'] = str(isolated_cfg)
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
    quality = evaluate_quality(result_text, truth)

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
        'country': prompt.country,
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
        'quality': quality,
        'has_salary_figures': bool(re.search(r'(KZT|₸|RUB|₽|руб|USD|\$|EUR|€|\b[0-9]{3}\s?[0-9]{3}\b)', result_text, flags=re.IGNORECASE)),
        'has_sample_size_n': bool(re.search(r'\bn\s*=\s*\d+', result_text, flags=re.IGNORECASE)),
        'answer_file': answer_file.name,
        'stderr_preview': (proc.stderr or '').strip()[:300],
    }
    return record, quota_hit


def _med(values: list[float]) -> float:
    return float(statistics.median(values)) if values else 0.0


def _delta_tag(old_val: float, new_val: float, *, lower_is_better: bool) -> str:
    if old_val == 0 and new_val == 0:
        return 'SAME (0)'
    if old_val == 0:
        verdict = 'REGRESSED' if lower_is_better else 'IMPROVED'
        return f'{verdict} ({old_val:.2f} -> {new_val:.2f})'
    pct = ((new_val - old_val) / abs(old_val)) * 100.0
    if abs(pct) < 1.0:
        return f'SAME ({pct:+.1f}%)'
    improved = (new_val < old_val) if lower_is_better else (new_val > old_val)
    tag = 'IMPROVED' if improved else 'REGRESSED'
    return f'{tag} ({pct:+.1f}%)'


def generate_report(
    records: list[dict[str, Any]],
    *,
    out_dir: Path,
    kzt_rate: float,
    ground_truth: dict[str, dict[str, Any]] | None = None,
) -> str:
    ok = [r for r in records if not r.get('is_error')]
    present_arms = [a for a in ALL_ARMS if any(r['arm'] == a for r in records)] or ['web', 'mcp_0_5_0', 'mcp_new']
    by_arm = {arm: [r for r in ok if r['arm'] == arm] for arm in present_arms}

    models = sorted({m for r in ok for m in (r.get('resolved_models') or [])})
    efforts = sorted({str(r.get('effort', '')) for r in ok if r.get('effort')})
    arm_counts = ', '.join(f'{arm}: {len(by_arm[arm])}' for arm in present_arms)

    lines: list[str] = [
        '# CareerFlow MCP Benchmark: Web vs MCP 0.5.0 vs New MCP',
        '',
        f'- **Generated (UTC):** {datetime.now(UTC).strftime("%Y-%m-%d %H:%M")}',
        f'- **Model(s):** {", ".join(models) or "unknown"}',
        f'- **Effort:** {", ".join(efforts) or "unknown"}',
        f'- **Completed runs:** {len(ok)} ok / {len(records)} total ({arm_counts})',
        f'- **Exchange rate for KZT display:** 1 USD = {kzt_rate:.0f} KZT',
        '',
        '## Overall medians (all prompts combined)',
        '',
        '| Metric | ' + ' | '.join(ARM_LABELS.get(a, a) for a in present_arms) + ' |',
        '| --- | ' + ' | '.join('---:' for _ in present_arms) + ' |',
    ]

    def _overall_row(label: str, extractor: Any, fmt: str) -> str:
        cells: list[str] = []
        for arm in present_arms:
            vals = [float(extractor(r)) for r in by_arm[arm] if extractor(r) is not None]
            cells.append(fmt.format(_med(vals)) if vals else '—')
        return f'| {label} | ' + ' | '.join(cells) + ' |'

    lines.extend([
        _overall_row('Wall time (s)', lambda r: r['wall_seconds'], '{:.1f}s'),
        _overall_row('Agent turns', lambda r: r['num_turns'], '{:.1f}'),
        _overall_row('Total tokens (incl. cache)', lambda r: r['total_tokens'], '{:,.0f}'),
        _overall_row('Output tokens', lambda r: r['output_tokens'], '{:,.0f}'),
        _overall_row('API-equivalent cost (USD)', lambda r: r['total_cost_usd'], '${:.4f}'),
        _overall_row('API-equivalent cost (KZT)', lambda r: r['total_cost_usd'] * kzt_rate, '{:.0f} ₸'),
        _overall_row('Unique URLs returned', lambda r: r['urls_count'], '{:.1f}'),
        _overall_row('Unique job boards', lambda r: len(r['sources']), '{:.1f}'),
        _overall_row(
            'Quality trailer scored (%)',
            lambda r: (100.0 if (r.get('quality') or {}).get('scored') else 0.0)
            if isinstance(r.get('quality'), dict)
            else None,
            '{:.0f}%',
        ),
        _overall_row(
            'Ground-truth count abs error',
            lambda r: (r.get('quality') or {}).get('count_abs_error'),
            '{:.1f}',
        ),
        _overall_row(
            'Top-3 missing skills recall',
            lambda r: ((r.get('quality') or {}).get('missing_top3_recall') * 100.0)
            if (r.get('quality') or {}).get('missing_top3_recall') is not None
            else None,
            '{:.0f}%',
        ),
    ])

    # Explicit honest comparison of mcp_new vs mcp_0_5_0 (including regressions!)
    if by_arm.get('mcp_0_5_0') and by_arm.get('mcp_new'):
        old_runs = by_arm['mcp_0_5_0']
        new_runs = by_arm['mcp_new']
        lines.extend([
            '',
            '## New MCP vs MCP 0.5.0 (improvements & regressions)',
            '',
            '| Metric | MCP 0.5.0 | New MCP | Verdict |',
            '| --- | ---: | ---: | --- |',
        ])
        comparisons: list[tuple[str, Any, str, bool]] = [
            ('Wall time (s)', lambda r: r['wall_seconds'], '{:.1f}s', True),
            ('Agent turns', lambda r: r['num_turns'], '{:.1f}', True),
            ('Total tokens (incl. cache)', lambda r: r['total_tokens'], '{:,.0f}', True),
            ('Output tokens', lambda r: r['output_tokens'], '{:,.0f}', True),
            ('API-equivalent cost (USD)', lambda r: r['total_cost_usd'], '${:.4f}', True),
            ('Unique URLs returned', lambda r: r['urls_count'], '{:.1f}', False),
            ('Ground-truth count abs error', lambda r: (r.get('quality') or {}).get('count_abs_error'), '{:.1f}', True),
            (
                'Top-3 missing skills recall (%)',
                lambda r: ((r.get('quality') or {}).get('missing_top3_recall') * 100.0)
                if (r.get('quality') or {}).get('missing_top3_recall') is not None
                else None,
                '{:.0f}%',
                False,
            ),
        ]
        for label, ext, fmt, lower_better in comparisons:
            ov = [float(ext(r)) for r in old_runs if ext(r) is not None]
            nv = [float(ext(r)) for r in new_runs if ext(r) is not None]
            if not ov or not nv:
                continue
            om, nm = _med(ov), _med(nv)
            lines.append(f'| {label} | {fmt.format(om)} | {fmt.format(nm)} | {_delta_tag(om, nm, lower_is_better=lower_better)} |')

    lines.extend([
        '',
        '## Per-prompt breakdown (medians)',
        '',
        '| Prompt | Arm | Runs | Time (s) | Turns | Total tokens | Cost (USD) | URLs | Quality (count err / top-3 gaps) | Sources |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |',
    ])

    for prompt in PROMPTS:
        for arm in present_arms:
            sub = [r for r in ok if r['prompt_id'] == prompt.prompt_id and r['arm'] == arm]
            if not sub:
                continue
            src_union = sorted({s for r in sub for s in r.get('sources', [])})
            q_all = [r['quality'] for r in sub if isinstance(r.get('quality'), dict)]
            q_unscored = sum(1 for q in q_all if not q.get('scored'))
            q_errs = [float(q['count_abs_error']) for q in q_all if q.get('scored') and q.get('count_abs_error') is not None]
            q_recalls = [float(q['missing_top3_recall']) * 100.0 for q in q_all if q.get('scored') and q.get('missing_top3_recall') is not None]
            q_cell = '—'
            if q_all:
                if q_errs or q_recalls:
                    err_s = f'err={_med(q_errs):.0f}' if q_errs else 'err=n/a'
                    rec_s = f'gaps={_med(q_recalls):.0f}%' if q_recalls else 'gaps=n/a'
                    q_cell = f'{err_s} / {rec_s}' + (f' ({q_unscored} unscored)' if q_unscored else '')
                else:
                    q_cell = f'UNSCORED ({q_unscored}/{len(q_all)})'
            lines.append(
                f"| {prompt.title} | `{arm}` | {len(sub)} "
                f"| {_med([r['wall_seconds'] for r in sub]):.1f}s "
                f"| {_med([r['num_turns'] for r in sub]):.1f} "
                f"| {_med([r['total_tokens'] for r in sub]):,.0f} "
                f"| ${_med([r['total_cost_usd'] for r in sub]):.4f} "
                f"| {_med([r['urls_count'] for r in sub]):.1f} "
                f"| {q_cell} "
                f"| {', '.join(src_union) or '—'} |"
            )

    if ground_truth:
        lines.extend(['', '## Server ground truth snapshot (POST /market/vacancies/match)', ''])
        for pid, gt in ground_truth.items():
            gaps_str = ', '.join(
                f"{r['skill']} ({r['count']}, only={r['only_missing']})" for r in (gt.get('top_missing') or [])[:5]
            ) or '—'
            lines.append(
                f"- `{pid}` ({gt['country']}, `missing_max={gt['missing_max']}`): "
                f"matched={gt['expected_matched_count']}, ready(<=1)={gt['expected_ready_count']}, "
                f"counts={gt.get('counts') or {}}, top_missing: {gaps_str}"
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
    if ground_truth is not None:
        (out_dir / 'ground_truth.json').write_text(json.dumps(ground_truth, ensure_ascii=False, indent=2), encoding='utf-8')
    return report_text


def build_schedule(
    prompts: list[BenchPrompt],
    arms: list[str],
    runs: int,
    done_keys: set[tuple[str, str, int]],
) -> list[tuple[BenchPrompt, str, int]]:
    """Counterbalance arm order across repeats using cyclic rotation (Latin-square style)."""
    schedule: list[tuple[BenchPrompt, str, int]] = []
    for repeat in range(1, runs + 1):
        shift = (repeat - 1) % max(1, len(arms))
        arm_order = arms[shift:] + arms[:shift]
        for prompt in prompts:
            for arm in arm_order:
                if (prompt.prompt_id, arm, repeat) not in done_keys:
                    schedule.append((prompt, arm, repeat))
    return schedule


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Deterministic 3-arm Claude Code benchmark: Web vs MCP 0.5.0 vs New MCP.'
    )
    parser.add_argument('--model', default='opus', help='Claude model alias or full ID (default: opus)')
    parser.add_argument('--effort', choices=('low', 'medium', 'high', 'xhigh', 'max'), default='medium', help='Claude effort level (default: medium)')
    parser.add_argument('--runs', type=int, default=2, help='Repeats per prompt per arm (default: 2)')
    parser.add_argument('--arms', nargs='+', choices=ALL_ARMS, default=list(ALL_ARMS), help='Arms to run (default: web mcp_0_5_0 mcp_new)')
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
    selected_arms = list(dict.fromkeys(args.arms))
    skill_prompts = {
        'web': '',
        'mcp_0_5_0': load_skill_prompt(git_ref='v0.5.0'),
        'mcp_new': load_skill_prompt(),
    }

    if args.resume:
        out_dir = args.resume.resolve()
    else:
        stamp = datetime.now().strftime('%Y-%m-%d_%H%M%S')
        out_dir = DEFAULT_OUT_ROOT / f'{stamp}_{args.model}_{args.effort}'

    answers_dir = out_dir / 'answers'
    raw_log = out_dir / 'raw_runs.jsonl'
    gt_file = out_dir / 'ground_truth.json'

    with tempfile.TemporaryDirectory(prefix='cf-bench-cfg-') as cfg_tmp:
        arm_cfgs = build_mcp_server_configs(Path(cfg_tmp))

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
        print(
            f'Model: {args.model} | Effort: {args.effort} | Arms: {", ".join(selected_arms)} '
            f'| Prompts: {len(selected_prompts)} | Runs/prompt: {args.runs}'
        )

        schedule = build_schedule(selected_prompts, selected_arms, args.runs, done_keys)

        if args.dry_run:
            print(f'Dry run: {len(schedule)} runs planned (0 Claude tokens spent).')
            for prompt, arm, repeat in schedule[:6]:
                cmd = build_claude_command(
                    claude_bin=claude_bin,
                    prompt_text='<prompt>',
                    arm=arm,
                    model=args.model,
                    effort=args.effort,
                    mcp_config_path=arm_cfgs[arm],
                    skill_prompt='<SKILL.md>' if arm != 'web' else '',
                )
                print(f'  [{prompt.prompt_id} | {arm} | r{repeat}] {" ".join(cmd)}')
            return 0

        out_dir.mkdir(parents=True, exist_ok=True)
        answers_dir.mkdir(parents=True, exist_ok=True)

        print('Warming up careerflow.live API...')
        warm_s = warmup_api()
        print(f'API warm ({warm_s:.2f}s). Fetching server ground truth...')
        if gt_file.is_file():
            ground_truth = json.loads(gt_file.read_text(encoding='utf-8'))
        else:
            ground_truth = fetch_ground_truth(selected_prompts)
            gt_file.write_text(json.dumps(ground_truth, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Ground truth captured for {len(ground_truth)} match prompt(s). Starting {len(schedule)} isolated runs...\n')

        for idx, (prompt, arm, repeat) in enumerate(schedule, start=1):
            print(f'[{idx}/{len(schedule)}] {prompt.prompt_id} | arm={arm} | repeat={repeat} ...', flush=True)
            rec, quota_hit = run_single(
                claude_bin=claude_bin,
                prompt=prompt,
                arm=arm,
                repeat=repeat,
                model=args.model,
                effort=args.effort,
                mcp_config_path=arm_cfgs[arm],
                skill_prompt=skill_prompts[arm],
                timeout_s=args.timeout,
                check_urls=not args.no_url_check,
                answers_dir=answers_dir,
                truth=ground_truth.get(prompt.prompt_id),
            )
            records.append(rec)
            with raw_log.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + '\n')

            status = 'ERR' if rec['is_error'] else 'OK'
            q = rec.get('quality') or {}
            q_part = (
                f" | q_err={q.get('count_abs_error')} gaps={round((q.get('missing_top3_recall') or 0) * 100)}%"
                if q
                else ''
            )
            print(
                f"   -> {status} | {rec['wall_seconds']:.1f}s | turns={rec['num_turns']} | "
                f"tokens={rec['total_tokens']:,} | cost=${rec['total_cost_usd']:.4f} | "
                f"urls={rec['urls_count']} ({', '.join(rec['sources']) or 'none'}){q_part}",
                flush=True,
            )
            generate_report(records, out_dir=out_dir, kzt_rate=args.kzt_rate, ground_truth=ground_truth)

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
