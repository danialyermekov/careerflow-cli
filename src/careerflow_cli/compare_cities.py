"""Side-by-side city comparison: CLI (`careerflow compare-cities`) and MCP (`compare_cities`)."""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import sys
from collections import Counter
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import (
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    CareerFlowClient,
    city_label,
    normalize_city,
    source_name,
)
from careerflow_cli.charts import TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.fit import normalize_skill
from careerflow_cli.i18n import country_market_label
from careerflow_cli.me import (
    MIN_SALARY_SAMPLE,
    compute_salary_medians,
    is_hourly_salary,
    is_monthly_or_annual_salary,
)
from careerflow_cli.professions import (
    PROFESSIONS,
    ProfessionNotFoundError,
    format_professions,
    local_profession,
    profession_value,
    resolve_professions,
)

TOP_CITIES_NOTE = 'Employer city; may include remote jobs based abroad that accept this country.'
DEFAULT_CITY_SAMPLE = 100


def _parse_cities(raw: str | list[str] | None) -> list[str]:
    if raw is None:
        return []
    chunks = [raw] if isinstance(raw, str) else list(raw)
    out: list[str] = []
    for chunk in chunks:
        for token in str(chunk).replace(';', ',').split(','):
            cleaned = token.strip()
            if not cleaned:
                continue
            slug = normalize_city(cleaned) or cleaned.lower()
            if slug not in out:
                out.append(slug)
    return out


def _resolve_profs(raw: str | list[str] | None) -> list[str]:
    if not raw:
        return []
    try:
        return resolve_professions(raw)
    except ProfessionNotFoundError as err:
        raise ValueError(f'Unknown profession "{raw}". Valid professions: {", ".join(PROFESSIONS)}.') from err


def _normalize_choice(raw: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    val = str(raw).strip().lower()
    if val in allowed:
        return val
    raise ValueError(f'Invalid {field} "{raw}". Allowed: {", ".join(allowed)}.')


def _format_medians_cell(salaries: list[dict[str, Any]]) -> str:
    if not salaries:
        return '—'
    parts = [
        f'{fmt_money(int(g["median"]), str(g["currency"]))} (n={int(g["count"])})'
        for g in salaries[:2]
    ]
    return ' / '.join(parts)


async def tool_compare_cities(
    client: CareerFlowClient,
    *,
    cities: list[str] | str,
    profession: str | list[str] | None = None,
    level: str | None = None,
    source: str | None = None,
    country: str = 'KZ',
    sample_per_city: int = DEFAULT_CITY_SAMPLE,
) -> dict[str, Any]:
    """Compare 2-6 cities side by side: open counts, formats, salaries (min_sample=5), skills, roles, and sources."""
    target_cities = _parse_cities(cities)
    if len(target_cities) < 2 or len(target_cities) > 6:
        raise ValueError('Pass between 2 and 6 distinct cities to compare (e.g. ["almaty", "astana"]).')

    resolved_country = normalize_country(country)
    profs = _resolve_profs(profession)
    prof_arg = profession_value(profs)
    resolved_level = _normalize_choice(level, VACANCY_LEVELS, 'level')
    resolved_source = _normalize_choice(source, VACANCY_SOURCES, 'source')
    per_city_limit = max(20, min(200, int(sample_per_city)))

    head_task = client.market_vacancies_all(
        profession=prof_arg,
        level=resolved_level,
        source=resolved_source,
        country=resolved_country,
        limit=1,
    )
    city_tasks = [
        client.market_vacancies_all(
            profession=prof_arg,
            level=resolved_level,
            source=resolved_source,
            city=slug,
            country=resolved_country,
            limit=per_city_limit,
        )
        for slug in target_cities
    ]
    results = await asyncio.gather(head_task, *city_tasks)
    head = results[0]
    city_payloads = results[1:]

    total_open = int(head.get('total') or 0)
    updated = head.get('updated')
    server_city_counts: dict[str, int] = {}
    for entry in head.get('cities') or []:
        if isinstance(entry, dict) and entry.get('city'):
            server_city_counts[str(entry['city']).strip().lower()] = int(entry.get('count') or entry.get('open') or 0)

    compared: list[dict[str, Any]] = []
    for slug, payload in zip(target_cities, city_payloads, strict=True):
        items = list(payload.get('items') or [])
        open_count = int(payload.get('total') or server_city_counts.get(slug, len(items)))
        if not updated and payload.get('updated'):
            updated = payload.get('updated')

        office = hybrid = remote = 0
        with_salary = hourly = 0
        skill_counts: Counter[str] = Counter()
        skill_display: dict[str, str] = {}
        prof_counts: Counter[str] = Counter()
        source_counts: Counter[str] = Counter()

        for item in items:
            fmt = str(item.get('work_format') or '').strip().lower()
            if fmt == 'office':
                office += 1
            elif fmt == 'hybrid':
                hybrid += 1
            elif fmt == 'remote' or item.get('is_remote'):
                remote += 1

            if is_monthly_or_annual_salary(item):
                with_salary += 1
            elif is_hourly_salary(item):
                hourly += 1

            if item.get('profession'):
                prof_counts[str(item['profession'])] += 1

            src_lbl = source_name(
                str(item.get('source') or ''),
                url=str(item.get('url') or '') or None,
                country=resolved_country,
            )
            if src_lbl:
                source_counts[src_lbl] += 1

            seen_skills: set[str] = set()
            for raw_sk in item.get('skills') or []:
                norm = normalize_skill(str(raw_sk))
                if not norm or norm in seen_skills:
                    continue
                seen_skills.add(norm)
                skill_counts[norm] += 1
                if norm not in skill_display:
                    skill_display[norm] = skill_label(str(raw_sk))

        salaries = [
            {
                'currency': str(g['currency']),
                'count': int(g['count']),
                'median': round(float(g['median'])),
            }
            for g in compute_salary_medians(
                items,
                min_sample=MIN_SALARY_SAMPLE,
                include_hourly=False,
                require_currency=True,
                require_period=True,
            )
        ]
        top_skills = [
            skill_display[norm]
            for norm, _cnt in sorted(skill_counts.items(), key=lambda kv: (-kv[1], skill_display[kv[0]]))[:5]
        ]
        top_professions = [
            name for name, _cnt in sorted(prof_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        ]
        share_pct = round((open_count / total_open) * 100.0, 1) if total_open else 0.0
        compared.append({
            'city': slug,
            'label': city_label(slug, 'en') or slug.capitalize(),
            'open': open_count,
            'share_pct': share_pct,
            'sampled': len(items),
            'formats': {'office': office, 'hybrid': hybrid, 'remote': remote},
            'with_salary': with_salary,
            'hourly': hourly,
            'salaries': salaries,
            'sources': dict(source_counts.most_common()),
            'top_skills': top_skills,
            'top_professions': top_professions,
        })

    return {
        'country': resolved_country.upper(),
        'profession': profs if len(profs) > 1 else (profs[0] if profs else None),
        'level': resolved_level,
        'source': resolved_source,
        'updated': updated,
        'total_open': total_open,
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'top_cities_note': TOP_CITIES_NOTE,
        'cities': compared,
    }


async def run_compare_cities(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    resolved_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    try:
        data = await tool_compare_cities(
            client,
            cities=list(getattr(args, 'cities', None) or []),
            profession=getattr(args, 'profession', None),
            level=getattr(args, 'level', None),
            source=getattr(args, 'source', None),
            country=resolved_country,
        )
    except ValueError as err:
        console.print(f'[bold #EF4444]Error:[/] {escape(str(err))}')
        return 2

    if getattr(args, 'as_json', False):
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return 0

    if getattr(args, 'as_csv', False):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'city', 'label', 'open', 'share_pct', 'sampled',
            'office', 'hybrid', 'remote', 'with_salary', 'hourly',
            'salaries', 'top_skills', 'top_professions',
        ])
        for row in data['cities']:
            fmts = row['formats']
            writer.writerow([
                row['city'],
                city_label(row['city'], lang) or row['label'],
                row['open'],
                row['share_pct'],
                row['sampled'],
                fmts['office'],
                fmts['hybrid'],
                fmts['remote'],
                row['with_salary'],
                row['hourly'],
                _format_medians_cell(row['salaries']),
                ', '.join(row['top_skills']),
                ', '.join(row['top_professions']),
            ])
        sys.stdout.write(buf.getvalue())
        return 0

    market_lbl = country_market_label(resolved_country, lang)
    prof_raw = data.get('profession')
    if isinstance(prof_raw, list):
        scope = f'{format_professions(prof_raw, lang)} · {market_lbl}'
    elif isinstance(prof_raw, str):
        scope = f'{local_profession(prof_raw, lang)} · {market_lbl}'
    else:
        scope = market_lbl

    if getattr(args, 'as_md', False):
        lines = [
            f'# City comparison: {scope}',
            '',
            (
                f'Updated: `{data["updated"] or "n/a"}` | Market open: `{data["total_open"]}` '
                f'| Min salary sample: `{data["min_sample_per_currency"]}`'
            ),
            '',
            '| City | Open | Share | Office / Hybrid / Remote | Median salary | Top skills |',
            '| --- | ---: | ---: | --- | --- | --- |',
        ]
        for row in data['cities']:
            lbl = city_label(row['city'], lang) or row['label']
            fmts = row['formats']
            fmt_str = f'{fmts["office"]} / {fmts["hybrid"]} / {fmts["remote"]}'
            lines.append(
                f'| {lbl} | {row["open"]} | {row["share_pct"]:.1f}% | {fmt_str} '
                f'| {_format_medians_cell(row["salaries"])} | {", ".join(row["top_skills"][:4]) or "—"} |'
            )
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    subtitle = (
        f'Updated {data["updated"] or "n/a"}  ·  Market open: {fmt_count(int(data["total_open"]))}  ·  '
        f'Min salary sample: n >= {data["min_sample_per_currency"]}'
    )
    console.print(Panel(Text(subtitle, style=TEXT_MUTED), title=f'City comparison: {escape(scope)}', border_style='#6B7280'))

    table = Table(show_header=True, header_style='bold', box=None, pad_edge=False)
    table.add_column('City')
    table.add_column('Open', justify='right')
    table.add_column('Share', justify='right')
    table.add_column('Off / Hyb / Rem', justify='right')
    table.add_column('Median salary', justify='right')
    table.add_column('Top skills')
    for row in data['cities']:
        lbl = city_label(row['city'], lang) or row['label']
        fmts = row['formats']
        table.add_row(
            escape(lbl),
            fmt_count(int(row['open'])),
            f'{row["share_pct"]:.1f}%',
            f'{fmts["office"]} / {fmts["hybrid"]} / {fmts["remote"]}',
            escape(_format_medians_cell(row['salaries'])),
            escape(', '.join(row['top_skills'][:4]) or '—'),
        )
    console.print(table)
    return 0
