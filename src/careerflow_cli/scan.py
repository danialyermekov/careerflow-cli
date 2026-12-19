"""`careerflow scan <resume>`: 100% local resume skill extraction and instant market-fit report.

Never uploads the resume file or prose to any server or LLM: only extracted canonical skill tags
are queried against public CareerFlow market endpoints (`POST /market/vacancies/match`,
`POST /recommend`, `GET /market/history`).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import (
    ApiError,
    CareerFlowClient,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.charts import _SKILL_LABELS, AMBER, GREEN, TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import UserConfig, normalize_country, save_config
from careerflow_cli.export import (
    filter_by_eligibility,
    format_vacancy_age,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
)
from careerflow_cli.fit import _SKILL_ALIASES, canonicalize_skill, fit_from_match_item, normalize_skill
from careerflow_cli.i18n import country_market_label, tr_cli
from careerflow_cli.me import MIN_SALARY_SAMPLE, compute_salary_medians
from careerflow_cli.professions import local_profession, normalize_place, profession_value, resolve_professions
from careerflow_cli.vacancies_store import save_last_vacancies

MAX_RESUME_BYTES = 10 * 1024 * 1024
SUPPORTED_EXTENSIONS = frozenset({'.txt', '.md', '.markdown', '.rst', '.docx', '.pdf'})
TOP_SCAN_VACANCIES = 5

# Core market skill vocabulary beyond `_SKILL_LABELS` (normal lowercase phrases & single words).
_CORE_MARKET_SKILLS: tuple[str, ...] = (
    'python', 'java', 'kotlin', 'swift', 'dart', 'rust', 'ruby', 'scala', 'perl', 'elixir',
    'django', 'flask', 'spring', 'laravel', 'symfony', 'express', 'nestjs', 'react', 'vue',
    'angular', 'svelte', 'redux', 'tailwind', 'bootstrap', 'webpack', 'vite',
    'docker', 'kubernetes', 'terraform', 'ansible', 'jenkins', 'gitlab ci', 'github actions',
    'airflow', 'kafka', 'spark', 'hadoop', 'flink', 'dbt', 'hive', 'trino', 'presto',
    'redis', 'memcached', 'elasticsearch', 'opensearch', 'cassandra', 'neo4j', 'sqlite',
    'oracle', 'sql server', 'mssql', 'snowflake', 'databricks', 'looker', 'tableau',
    'metabase', 'superset', 'excel', 'power query', 'figma', 'sketch', 'jira', 'confluence',
    'git', 'linux', 'bash', 'shell', 'nginx', 'azure', 'helm', 'prometheus', 'grafana',
    'datadog', 'sentry', 'zabbix', 'cisco', 'playwright', 'selenium', 'cypress', 'pytest',
    'postman', 'swagger', 'openapi', 'flutter', 'pandas', 'scipy', 'matplotlib', 'seaborn',
    'xgboost', 'lightgbm', 'catboost', 'keras', 'hugging face', 'langchain', 'langgraph',
    'mlflow', 'dvc', 'feast', 'celery', 'sqlalchemy', 'pydantic', 'alembic',
    'agile', 'scrum', 'kanban', 'machine learning', 'deep learning', 'computer vision',
    'data modeling', 'manual testing', 'test automation', 'microservices', 'penetration testing',
    'product analytics', 'product management', 'risk management', 'stakeholder management',
    'vulnerability management', 'design systems', 'prototyping', 'monitoring', 'networking',
    'firewalls', 'requirements', 'statistics', 'google cloud', '.net', 'asp.net', '1с',
    'google analytics', 'amplitude', 'mixpanel', 'unity', 'unreal engine',
)

# Short / ambiguous tokens handled with stricter case/context boundaries to avoid prose false positives.
_CASE_STRICT_SKILLS: dict[str, re.Pattern[str]] = {
    'R': re.compile(r'(?<![A-Za-z0-9_./+\-&])R(?![A-Za-z0-9_+#&])'),
    'C': re.compile(r'(?<![A-Za-z0-9_./+\-&])C(?![A-Za-z0-9_+#])'),
}
_GO_PATTERN = re.compile(
    r'(?i)(?<![A-Za-z0-9_])golang(?![A-Za-z0-9_])'
    r'|(?<![A-Za-z0-9_])Go(?:\s+(?:developer|engineer|backend|microservices|programming)|(?=\s*[,;/|)\n]))'
)

_PDF_STREAM_RE = re.compile(rb'stream\r?\n(.*?)\r?\nendstream', re.DOTALL)
_PDF_LIT_STR_RE = re.compile(rb'\(((?:\\.|[^()\\])*)\)')
_PDF_HEX_STR_RE = re.compile(rb'<([0-9A-Fa-f\s]{4,})>')


def _try_pypdf(path: Path) -> str | None:
    """Use optional `pypdf` if installed in the user's Python environment."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    parts: list[str] = []
    with contextlib.suppress(Exception):
        reader = PdfReader(str(path))
        parts = [page.extract_text() or '' for page in reader.pages]
    joined = '\n'.join(parts).strip()
    return joined or None


def _unescape_pdf_literal(raw: bytes) -> str:
    out = bytearray()
    i = 0
    n = len(raw)
    escapes = {ord('n'): ord('\n'), ord('r'): ord('\r'), ord('t'): ord('\t'), ord('('): ord('('), ord(')'): ord(')'), ord('\\'): ord('\\')}
    while i < n:
        ch = raw[i]
        if ch == ord('\\') and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if ord('0') <= nxt <= ord('7'):
                oct_digits = raw[i + 1 : i + 4]
                m = re.match(rb'[0-7]{1,3}', oct_digits)
                if m:
                    out.append(int(m.group(0), 8) & 0xFF)
                    i += 1 + len(m.group(0))
                    continue
        out.append(ch)
        i += 1
    for enc in ('utf-8', 'utf-16-be', 'cp1251', 'latin1'):
        try:
            return out.decode(enc)
        except UnicodeDecodeError:
            continue
    return out.decode('latin1', errors='replace')


def _extract_pdf_text_stdlib(data: bytes) -> str:
    """Lightweight stdlib PDF text extractor for uncompressed and FlateDecode text streams."""
    chunks: list[str] = []
    streams = _PDF_STREAM_RE.findall(data)
    candidates = list(streams) if streams else [data]
    for raw_stream in candidates:
        decoded_stream = raw_stream
        try:
            decoded_stream = zlib.decompress(raw_stream)
        except zlib.error:
            with contextlib.suppress(zlib.error):
                decoded_stream = zlib.decompress(raw_stream, -zlib.MAX_WBITS)
        if b'Tj' not in decoded_stream and b'TJ' not in decoded_stream and b'BT' not in decoded_stream:
            continue
        for match in _PDF_LIT_STR_RE.finditer(decoded_stream):
            text = _unescape_pdf_literal(match.group(1)).strip()
            if text:
                chunks.append(text)
        for match in _PDF_HEX_STR_RE.finditer(decoded_stream):
            hex_clean = re.sub(rb'\s+', b'', match.group(1))
            if len(hex_clean) % 2 == 1:
                hex_clean += b'0'
            try:
                raw_bytes = bytes.fromhex(hex_clean.decode('ascii'))
            except ValueError:
                continue
            if raw_bytes.startswith(b'\xfe\xff') or (b'\x00' in raw_bytes and len(raw_bytes) % 2 == 0):
                text = raw_bytes.decode('utf-16-be', errors='ignore').strip()
            else:
                text = raw_bytes.decode('utf-8', errors='ignore').strip()
            if text and any(c.isalpha() for c in text):
                chunks.append(text)
    return '\n'.join(chunks).strip()


def _extract_docx_text(path: Path) -> str:
    """Extract paragraph text from a `.docx` archive using stdlib `zipfile` + ElementTree."""
    try:
        with zipfile.ZipFile(path, 'r') as zf:
            xml_names = [
                n for n in zf.namelist()
                if n == 'word/document.xml' or n.startswith(('word/header', 'word/footer')) and n.endswith('.xml')
            ]
            if not xml_names:
                raise ValueError(f'"{path.name}" does not look like a valid .docx document.')
            lines: list[str] = []
            for name in xml_names:
                root = ET.fromstring(zf.read(name))
                for elem in root.iter():
                    tag = elem.tag.rsplit('}', 1)[-1]
                    if tag == 'p':
                        runs = [
                            node.text
                            for node in elem.iter()
                            if node.tag.rsplit('}', 1)[-1] == 't' and node.text
                        ]
                        line = ''.join(runs).strip()
                        if line:
                            lines.append(line)
            return '\n'.join(lines)
    except (zipfile.BadZipFile, ET.ParseError) as error:
        raise ValueError(f'Could not parse .docx file "{path.name}": {error}') from error


def read_resume_text(path: Path) -> str:
    """Read local resume text from `.txt`, `.md`, `.docx`, or `.pdf` without external network calls."""
    if not path.is_file():
        raise ValueError(f'Resume file not found: {path}')
    size = path.stat().st_size
    if size == 0:
        raise ValueError(f'Resume file is empty: {path.name}')
    if size > MAX_RESUME_BYTES:
        raise ValueError(f'Resume file exceeds {MAX_RESUME_BYTES // (1024 * 1024)} MB limit: {path.name}')

    ext = path.suffix.lower()
    if ext == '.docx':
        text = _extract_docx_text(path)
    elif ext == '.pdf':
        text = _try_pypdf(path) or _extract_pdf_text_stdlib(path.read_bytes())
        if not text.strip():
            raise ValueError(
                f'Could not extract readable text from PDF "{path.name}" (it may be scanned or encrypted). '
                'Export as .txt/.md/.docx or install `pypdf`.'
            )
    elif ext in {'.txt', '.md', '.markdown', '.rst', ''}:
        text = path.read_text(encoding='utf-8', errors='replace')
    else:
        raise ValueError(
            f'Unsupported resume format "{ext}". Supported: .txt, .md, .docx, .pdf.'
        )

    if not text.strip():
        raise ValueError(f'No readable text found in "{path.name}".')
    return text


def _build_skill_vocabulary(extra_skills: Sequence[str] = ()) -> list[str]:
    """Assemble deduplicated candidate tokens for resume matching (known taxonomy + aliases + live skills)."""
    tokens: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        clean = str(raw).strip()
        if not clean:
            return
        low = clean.lower()
        if low in {'c', 'r', 'go'}:
            return
        if low not in seen:
            seen.add(low)
            tokens.append(clean)

    for key in _SKILL_LABELS:
        _add(key)
    for tok in _CORE_MARKET_SKILLS:
        _add(tok)
    for alias in _SKILL_ALIASES:
        # Skip 2-letter ultra-generic aliases except explicit safe ones (`pg`, `js`, `ts`, `tf`, `py`)
        if len(alias) <= 2 and alias not in {'pg', 'js', 'ts', 'k8s', '1c', 'bi', 'ml', 'ai'}:
            continue
        _add(alias)
    for extra in extra_skills:
        _add(extra)
    return tokens


def _token_pattern(token: str) -> re.Pattern[str]:
    escaped = re.escape(token).replace(r'\ ', r'[\s\-]+')
    left = r'(?<![A-Za-z0-9_+#])' if token[0].isalnum() else r'(?<![A-Za-z0-9_])'
    right = r'(?![A-Za-z0-9_+#])' if token[-1].isalnum() else r'(?![A-Za-z0-9_])'
    return re.compile(f'{left}{escaped}{right}', re.IGNORECASE)


def extract_skills_from_text(text: str, *, extra_skills: Sequence[str] = ()) -> list[str]:
    """Extract canonical CareerFlow skill names from raw resume text locally with strict word boundaries."""
    if not text or not text.strip():
        return []

    found_positions: list[tuple[int, str]] = []
    seen_norm: set[str] = set()

    def _record(pos: int, raw_skill: str) -> None:
        canon = canonicalize_skill(raw_skill)
        if not canon:
            return
        norm = normalize_skill(canon)
        if not norm or norm in seen_norm:
            return
        seen_norm.add(norm)
        found_positions.append((pos, skill_label(canon)))

    # 1. Special punctuation / ambiguous short tokens first (so C++ / C# take precedence before standalone C)
    for special in ('c++', 'c#', '.net', 'asp.net', 'node.js', 'next.js', 'react.js', 'vue.js', 'angular.js'):
        m = _token_pattern(special).search(text)
        if m:
            _record(m.start(), special)

    go_match = _GO_PATTERN.search(text)
    if go_match:
        _record(go_match.start(), 'go')

    # Strip C++ / C# before checking standalone uppercase C
    cleaned_for_strict = re.sub(r'(?i)c\+\+|c#', '   ', text)
    for name, pat in _CASE_STRICT_SKILLS.items():
        m = pat.search(cleaned_for_strict)
        if m:
            _record(m.start(), name)

    # 2. General taxonomy & aliases (longer tokens first so e.g. `react native` beats `react` order-wise)
    vocab = sorted(_build_skill_vocabulary(extra_skills), key=lambda s: (-len(s), s.lower()))
    for token in vocab:
        m = _token_pattern(token).search(text)
        if m:
            _record(m.start(), token)

    found_positions.sort(key=lambda pair: (pair[0], pair[1].lower()))
    return [label for _, label in found_positions]


def _render_scan_markdown(payload: dict[str, Any], lang: str) -> str:
    lines: list[str] = [
        f"## Resume Scan: `{payload['file']}` ({payload['country']})",
        f"- **Privacy:** local extraction only — resume file never leaves your device ({len(payload['skills'])} skill tags queried).",
        f"- **Detected skills ({len(payload['skills'])}):** {', '.join(payload['skills'])}",
        (
            f"- **Ready now (<=1 missing):** **{payload['ready_now']}** of {payload['total_open']} open "
            f"({payload['counts']['missing_0']} exact + {payload['counts']['missing_1']} missing 1)"
        ),
    ]
    if payload.get('top_professions'):
        profs = ', '.join(
            f"{local_profession(p['profession'], lang)} ({p['score_pct']}%)"
            for p in payload['top_professions']
        )
        lines.append(f'- **Top matching roles:** {profs}')
    if payload.get('medians'):
        meds = ', '.join(f"{fmt_money(m['median'], m['currency'])}/mo (n={m['count']})" for m in payload['medians'])
        lines.append(f"- **Sampled salaries (sample of {payload['salary_sample_size']}):** {meds}")
    if payload.get('top_missing'):
        gaps = ', '.join(
            f"{g['skill']} ({g['count']}, +{g['only_missing']} exact)" if g.get('only_missing') else f"{g['skill']} ({g['count']})"
            for g in payload['top_missing']
        )
        lines.append(f'- **Top missing skills:** {gaps}')
    if payload.get('top_vacancies'):
        lines.append('')
        lines.append('### Top matching vacancies')
        lines.append('| # | Title | Company | Place | Salary | Fit | Missing | Source |')
        lines.append('| ---: | --- | --- | --- | ---: | ---: | --- | --- |')
        for idx, item in enumerate(payload['top_vacancies'], start=1):
            title = str(item.get('title') or '').replace('|', '\\|')
            url = str(item.get('url') or '').strip()
            tcell = f'[{title}]({url})' if url else title
            comp = str(item.get('company') or '—').replace('|', '\\|')
            place = format_vacancy_place(item, lang=lang)
            sal = format_vacancy_salary(item)
            fit = item['fit']
            fit_str = f"{fit['matched']}/{fit['total']}" if fit['total'] > 0 else '—'
            miss = ', '.join(skill_label(s) for s in fit['missing'][:4]) or '—'
            src = source_name(item.get('source'), url=item.get('url'), country=item.get('location_country'))
            lines.append(f'| {idx} | {tcell} | {comp} | {place} | {sal} | {fit_str} | {miss} | {src} |')
    return '\n'.join(lines) + '\n'


async def run_scan(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    """Locally extract skills from a resume file and compute live CareerFlow market fit."""
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    resume_path = Path(str(args.file)).expanduser()

    try:
        resume_text = read_resume_text(resume_path)
    except ValueError as error:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {markup_escape(str(error))}")
        return 2

    # Optionally enrich local vocabulary with live market skill names (0 resume data sent)
    live_skill_names: list[str] = []
    with contextlib.suppress(ApiError, Exception):
        hist = await client.market_history(days=7, country=eff_country, fresh=False)
        live_skill_names = [str(s.get('skill') or '') for s in (hist.get('skills') or []) if s.get('skill')]

    extracted = extract_skills_from_text(resume_text, extra_skills=live_skill_names)
    if not extracted:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] No known IT skills detected in {markup_escape(resume_path.name)}."
        )
        return 2

    saved_flag = False
    if getattr(args, 'save', False):
        cfg.skills = list(extracted)
        save_config(cfg)
        saved_flag = True

    professions = resolve_professions(getattr(args, 'profession', None))
    profession = profession_value(professions)
    place = normalize_place(args.place) if getattr(args, 'place', None) else (cfg.default_place or None)
    city = normalize_city(getattr(args, 'city', None))
    work_format = getattr(args, 'work_format', None)
    eligibility = validate_eligibility_for_country(getattr(args, 'eligibility', None), eff_country)
    level = getattr(args, 'level', None)
    missing_max = int(getattr(args, 'missing_max', 1))
    if missing_max < 0:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_missing_max_negative']}")
        return 2

    match_task = client.market_vacancies_match_all(
        skills=extracted,
        profession=profession,
        place=place,
        level=level,
        city=city,
        work_format=work_format,
        eligibility=eligibility,
        country=eff_country,
        missing_max=missing_max,
        sort='fit',
        limit=50,
        max_pages=2,
        fresh=False,
    )

    top_professions: list[dict[str, Any]] = []
    if profession is None:
        async def _safe_rec() -> dict[str, Any] | None:
            with contextlib.suppress(ApiError, TimeoutError, OSError):
                return await client.recommend(extracted, lang=lang)
            return None

        match_data, rec_data = await asyncio.gather(match_task, _safe_rec())
        if isinstance(rec_data, dict):
            scores = rec_data.get('final_scores') or {}
            ranked = sorted(
                ((str(k), float(v)) for k, v in scores.items() if isinstance(v, (int, float))),
                key=lambda kv: -kv[1],
            )[:3]
            top_professions = [{'profession': name, 'score_pct': round(score * 100.0, 1)} for name, score in ranked]
    else:
        match_data = await match_task

    items = filter_by_eligibility(list(match_data.get('items') or []), eligibility)
    counts_raw = dict(match_data.get('counts') or {})
    missing_0 = int(counts_raw.get('exact') or 0)
    missing_1 = int(counts_raw.get('one') or 0)
    missing_2_3 = int(counts_raw.get('almost') or 0)
    total_open = int(counts_raw.get('all') or match_data.get('total') or len(items))
    ready_now = missing_0 + missing_1
    matched_count = int(match_data.get('total') if match_data.get('total') is not None else len(items))

    top_missing = [
        {
            'skill': skill_label(str(row.get('skill') or '')),
            'count': int(row.get('count') or 0),
            'only_missing': int(row.get('only_missing') or 0),
        }
        for row in (match_data.get('top_missing') or [])[:5]
        if str(row.get('skill') or '').strip()
    ]

    medians = compute_salary_medians(
        items,
        min_sample=MIN_SALARY_SAMPLE,
        include_hourly=False,
        require_currency=True,
        require_period=True,
    )
    top_items = items[:TOP_SCAN_VACANCIES]
    top_fits = [fit_from_match_item(item, extracted) for item in top_items]
    if top_items:
        save_last_vacancies(top_items)

    payload: dict[str, Any] = {
        'file': resume_path.name,
        'privacy': 'local_only',
        'updated': match_data.get('updated'),
        'country': eff_country.upper(),
        'skills': extracted,
        'saved': saved_flag,
        'missing_max': missing_max,
        'total_open': total_open,
        'ready_now': ready_now,
        'matched_count': matched_count,
        'counts': {
            'all': total_open,
            'missing_0': missing_0,
            'missing_1': missing_1,
            'missing_2_3': missing_2_3,
        },
        'top_professions': top_professions,
        'salary_sample_size': len(items),
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'medians': medians,
        'top_missing': top_missing,
        'top_vacancies': [
            {
                **item,
                'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)},
            }
            for item, fit in zip(top_items, top_fits, strict=True)
        ],
    }

    if getattr(args, 'as_json', False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if getattr(args, 'as_md', False):
        sys.stdout.write(_render_scan_markdown(payload, lang))
        return 0

    summary = Text()
    privacy_line = (
        f'Локальный разбор {resume_path.name} — текст резюме не покидает устройство '
        f'(отправлены только {len(extracted)} навыков)'
        if lang == 'ru'
        else f'Local scan of {resume_path.name} — resume text stays on your device '
        f'(only {len(extracted)} skill tags queried)'
    )
    summary.append(privacy_line + '\n', style=TEXT_MUTED)
    summary.append('Skills: ', style=TEXT_MUTED)
    summary.append(', '.join(extracted) + '\n', style='bold #FAFAFA')
    if top_professions:
        profs_str = ' · '.join(
            f"{local_profession(p['profession'], lang)} ({p['score_pct']}%)"
            for p in top_professions
        )
        summary.append('Top roles: ', style=TEXT_MUTED)
        summary.append(profs_str + '\n', style='bold #FAFAFA')
    summary.append('Ready (<=1 missing): ', style=TEXT_MUTED)
    summary.append(fmt_count(ready_now), style=f'bold {GREEN}')
    summary.append(
        f' / {fmt_count(total_open)} open ({fmt_count(missing_0)} exact + {fmt_count(missing_1)} missing 1)\n',
        style=TEXT_MUTED,
    )
    if medians:
        med_str = ' · '.join(f"{fmt_money(m['median'], m['currency'])}/mo (n={m['count']})" for m in medians)
        summary.append('Salaries: ', style=TEXT_MUTED)
        summary.append(med_str, style=f'bold {GREEN}')
        summary.append(f'  (sample of {fmt_count(len(items))})\n', style=TEXT_MUTED)
    if top_missing:
        gaps_str = ', '.join(
            f"{g['skill']} ({g['count']}, +{g['only_missing']} exact)" if g['only_missing'] else f"{g['skill']} ({g['count']})"
            for g in top_missing
        )
        summary.append('Top gaps: ', style=TEXT_MUTED)
        summary.append(gaps_str + '\n', style=AMBER)
    if saved_flag:
        summary.append('Saved extracted skills to config.toml\n', style=GREEN)

    summary.rstrip()
    title = f'Resume scan · {resume_path.name} · {country_market_label(eff_country, lang)}'
    console.print(Panel(summary, title=title, border_style='#27272A'))

    if top_items:
        tbl = Table(title=f'Top {len(top_items)} matching vacancies', border_style='#27272A', header_style='bold #A1A1AA')
        tbl.add_column('#', justify='right', style=TEXT_MUTED)
        tbl.add_column('Title', max_width=36)
        tbl.add_column('Company', max_width=18)
        tbl.add_column('Lvl', style=TEXT_MUTED)
        tbl.add_column('Place')
        tbl.add_column('Salary', justify='right')
        tbl.add_column('Age', justify='right', style=TEXT_MUTED)
        tbl.add_column('Fit', justify='right')
        tbl.add_column('Missing', max_width=22, style=TEXT_MUTED)
        tbl.add_column('Source')
        for idx, (item, fit) in enumerate(zip(top_items, top_fits, strict=True), start=1):
            url = str(item.get('url') or '')
            title_str = str(item.get('title') or '')
            tcell = Text(title_str, style=f'link {url}') if url else Text(title_str)
            sal_str = format_vacancy_salary(item)
            scell = Text(sal_str, style=GREEN if sal_str != '—' else TEXT_MUTED)
            fstyle = f'bold {GREEN}' if (fit.total > 0 and len(fit.missing) <= missing_max) else AMBER
            miss_str = ', '.join(skill_label(s) for s in fit.missing[:3]) or '—'
            tbl.add_row(
                str(idx),
                tcell,
                Text(str(item.get('company') or '—')),
                format_vacancy_level(item),
                format_vacancy_place(item, lang=lang),
                scell,
                format_vacancy_age(item.get('published_at'), lang),
                Text(fit.label, style=fstyle),
                miss_str,
                source_name(item.get('source'), url=item.get('url'), country=eff_country),
            )
        console.print(tbl)
        console.print(f"[{TEXT_MUTED}]{cli['vac_open_hint']}[/]")
    return 0
