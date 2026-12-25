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
    ApiError,
    CareerFlowClient,
    city_country,
    city_label,
    normalize_city,
    source_name,
)
from careerflow_cli.charts import AMBER, TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import COUNTRIES, UserConfig, normalize_country
from careerflow_cli.console import print_error
from careerflow_cli.errors import LocalError
from careerflow_cli.fit import normalize_skill
from careerflow_cli.i18n import city_hint, country_market_label, fmt_short_day, tr_cli
from careerflow_cli.me import (
    MIN_SALARY_SAMPLE,
    compute_salary_medians,
    is_hourly_salary,
    is_monthly_or_annual_salary,
)
from careerflow_cli.phrases import phrases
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


_VALID_MARKETS = {c.upper() for c in COUNTRIES}


def _parse_city_targets(
    raw: str | list[str] | None,
    *,
    explicit_country: str | None = None,
    default_country: str = 'KZ',
) -> list[tuple[str, str]]:
    """Parse 2-6 city specs into unique `(slug, country_upper)` pairs.

    Supports explicit `city:kz` / `city:ru` suffixes. When `explicit_country` is None,
    auto-detects known KZ/RU cities and falls back to `default_country`.
    """
    if raw is None:
        return []
    chunks = [raw] if isinstance(raw, str) else list(raw)
    fallback = normalize_country(default_country).upper()
    explicit = normalize_country(explicit_country).upper() if explicit_country else None
    out: list[tuple[str, str]] = []
    for chunk in chunks:
        for token in str(chunk).replace(';', ',').split(','):
            cleaned = token.strip()
            if not cleaned:
                continue
            city_part = cleaned
            target_country: str | None = None
            if ':' in cleaned:
                head_part, suffix = cleaned.rsplit(':', 1)
                if suffix.strip().upper() in _VALID_MARKETS:
                    city_part = head_part.strip()
                    target_country = suffix.strip().upper()
            if not city_part:
                continue
            slug = normalize_city(city_part) or city_part.lower()
            if target_country is None:
                if explicit is not None:
                    target_country = explicit
                else:
                    target_country = city_country(slug) or fallback
            pair = (slug, target_country)
            if pair not in out:
                out.append(pair)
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


async def _nothing() -> None:
    return None


async def _city_page(client: CareerFlowClient, slug: str, country: str) -> dict[str, Any] | None:
    """The city counted whole; None for an older server and for a city without a page."""
    if city_country(slug) != country:
        return None
    try:
        return await client.market_city(slug)
    except ApiError as error:
        if error.status_code == 404:
            return None
        raise


def _format_shares(formats: dict[str, int]) -> str:
    """Shares and not counts: a city is counted whole or by its newest vacancies, and cities differ in size."""
    named = [formats['office'], formats['hybrid'], formats['remote']]
    total = sum(named)
    return ' / '.join(f'{round(100 * count / total)}%' for count in named) if total else '—'


def _market_open(data: dict[str, Any]) -> str:
    totals = data['open_by_country']
    return fmt_count(data['total_open']) if len(totals) == 1 else ' · '.join(f'{code} {fmt_count(count)}' for code, count in totals.items())


async def tool_compare_cities(
    client: CareerFlowClient,
    *,
    cities: list[str] | str,
    profession: str | list[str] | None = None,
    level: str | None = None,
    source: str | None = None,
    country: str | None = None,
    default_country: str = 'KZ',
    sample_per_city: int = DEFAULT_CITY_SAMPLE,
) -> dict[str, Any]:
    """Compare 2-6 cities side by side across KZ and/or RU: open counts, formats, salaries (min_sample=5), skills, roles, and sources."""
    city_targets = _parse_city_targets(cities, explicit_country=country, default_country=default_country)
    if len(city_targets) < 2 or len(city_targets) > 6:
        raise LocalError(
            'Pass between 2 and 6 distinct cities to compare (e.g. ["almaty", "astana"] or ["almaty", "moscow"]).', 'err_cities_count'
        )

    profs = _resolve_profs(profession)
    prof_arg = profession_value(profs)
    resolved_level = _normalize_choice(level, VACANCY_LEVELS, 'level')
    resolved_source = _normalize_choice(source, VACANCY_SOURCES, 'source')
    per_city_limit = max(20, min(200, int(sample_per_city)))

    distinct_countries = list(dict.fromkeys(c for _, c in city_targets))
    head_tasks = [
        client.market_vacancies_all(
            profession=prof_arg,
            level=resolved_level,
            source=resolved_source,
            country=c_code.lower(),
            limit=1,
        )
        for c_code in distinct_countries
    ]
    city_tasks = [
        client.market_vacancies_all(
            profession=prof_arg,
            level=resolved_level,
            source=resolved_source,
            city=slug,
            country=c_code.lower(),
            limit=per_city_limit,
        )
        for slug, c_code in city_targets
    ]
    whole = not (prof_arg or resolved_level or resolved_source)
    results, pages = await asyncio.gather(
        asyncio.gather(*head_tasks, *city_tasks),
        asyncio.gather(*(_city_page(client, slug, c_code) if whole else _nothing() for slug, c_code in city_targets)),
    )
    head_payloads = results[:len(distinct_countries)]
    city_payloads = results[len(distinct_countries):]

    country_totals: dict[str, int] = {}
    server_city_counts: dict[tuple[str, str], int] = {}
    updated: str | None = None
    for c_code, head in zip(distinct_countries, head_payloads, strict=True):
        country_totals[c_code] = int(head.get('total') or 0)
        h_upd = head.get('updated')
        if h_upd and (updated is None or str(h_upd) > str(updated)):
            updated = str(h_upd)
        for entry in head.get('cities') or []:
            if isinstance(entry, dict) and entry.get('city'):
                server_city_counts[(str(entry['city']).strip().lower(), c_code)] = int(
                    entry.get('count') or entry.get('open') or 0
                )

    compared: list[dict[str, Any]] = []
    for (slug, c_code), payload, page in zip(city_targets, city_payloads, pages, strict=True):
        items = list(payload.get('items') or [])
        open_count = int(payload.get('total') or server_city_counts.get((slug, c_code), len(items)))
        p_upd = payload.get('updated')
        if p_upd and (updated is None or str(p_upd) > str(updated)):
            updated = str(p_upd)

        office = hybrid = remote = 0
        with_salary = 0
        hourly: int | None = 0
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
                country=c_code.lower(),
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
        sampled = len(items)
        if page:  # every open vacancy of the city, not only the newest ones
            by_format = {str(row.get('format')): int(row.get('open') or 0) for row in page.get('formats') or []}
            office, hybrid, remote = (by_format.get(name, 0) for name in ('office', 'hybrid', 'remote'))
            with_salary, sampled = int(page.get('with_salary') or 0), open_count
            hourly = None  # the site does not count them, and the newest ones are not the whole city
            salaries = [
                {'currency': str(g['currency']), 'count': int(g['count']), 'median': round(float(g['median']))}
                for g in page.get('groups') or []
            ]
            top_skills = [skill_label(str(row['skill'])) for row in (page.get('skills') or [])[:5]]
            top_professions = [str(row['profession']) for row in (page.get('professions') or [])[:3]]
            source_counts = Counter({
                source_name(name, country=c_code.lower()): int(count) for name, count in (payload.get('sources') or {}).items()
            }) or source_counts
        c_total = country_totals[c_code]
        share_pct = round((open_count / c_total) * 100.0, 1) if c_total else 0.0
        compared.append({
            'city': slug,
            'country': c_code,
            'label': city_label(slug, 'en') or slug.capitalize(),
            'open': open_count,
            'share_pct': share_pct,
            'sampled': sampled,
            'formats': {'office': office, 'hybrid': hybrid, 'remote': remote},
            'with_salary': with_salary,
            'hourly': hourly,
            'salaries': salaries,
            'sources': dict(source_counts.most_common()),
            'top_skills': top_skills,
            'top_professions': top_professions,
        })

    return {
        'country': distinct_countries[0] if len(distinct_countries) == 1 else '+'.join(distinct_countries),
        'profession': profs if len(profs) > 1 else (profs[0] if profs else None),
        'level': resolved_level,
        'source': resolved_source,
        'updated': updated,
        # A remote job open to both countries is in both markets, so their totals do not add up to one number.
        'total_open': country_totals[distinct_countries[0]] if len(distinct_countries) == 1 else None,
        'open_by_country': country_totals,
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'top_cities_note': TOP_CITIES_NOTE,
        'cities': compared,
    }


def empty_cities(cities: list[dict[str, Any]], lang: str = 'en') -> list[str]:
    """Why some of the compared cities have no vacancies. Cities of two markets compare only when no market is named."""
    markets = {city_country(row['city']) for row in cities} - {None}
    if len(markets) > 1 and any(not row['open'] and city_country(row['city']) not in {None, row['country']} for row in cities):
        return [tr_cli(lang)['cities_two_markets']]
    return [hint for row in cities if not row['open'] and (hint := city_hint(row['city'], row['country'], lang))]


async def run_compare_cities(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    explicit_country = country or getattr(args, 'country', None)
    try:
        data = await tool_compare_cities(
            client,
            cities=list(getattr(args, 'cities', None) or []),
            profession=getattr(args, 'profession', None),
            level=getattr(args, 'level', None),
            source=getattr(args, 'source', None),
            country=explicit_country,
            default_country=cfg.country,
        )
    except ValueError as err:
        print_error(console, tr_cli(lang), err)
        return 2
    for hint in empty_cities(data['cities'], lang):
        Console(stderr=True).print(Text(hint, style=AMBER))
    sampled = max((row['sampled'] for row in data['cities'] if row['sampled'] < row['open']), default=0)
    sample_note = tr_cli(lang)['cities_sample'].format(count=fmt_count(sampled)) if sampled else ''

    if getattr(args, 'as_json', False):
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return 0

    if getattr(args, 'as_csv', False):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            'city', 'label', 'open', 'share_pct', 'sampled',
            'office', 'hybrid', 'remote', 'with_salary', 'hourly',
            'salaries', 'top_skills', 'top_professions', 'country',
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
                '' if row['hourly'] is None else row['hourly'],
                _format_medians_cell(row['salaries']),
                ', '.join(row['top_skills']),
                ', '.join(row['top_professions']),
                row['country'],
            ])
        sys.stdout.write(buf.getvalue())
        return 0

    distinct_countries = list(dict.fromkeys(str(r.get('country') or 'KZ') for r in data['cities']))
    multi_country = len(distinct_countries) > 1
    if multi_country:
        market_lbl = ' + '.join(distinct_countries)
    else:
        market_lbl = country_market_label(distinct_countries[0].lower(), lang)
    prof_raw = data.get('profession')
    if isinstance(prof_raw, list):
        scope = f'{format_professions(prof_raw, lang)} · {market_lbl}'
    elif isinstance(prof_raw, str):
        scope = f'{local_profession(prof_raw, lang)} · {market_lbl}'
    else:
        scope = market_lbl

    say = phrases(lang)
    if getattr(args, 'as_md', False):
        lines = [
            f"# {tr_cli(lang)['cities_compare_title'].format(scope=scope)}",
            '',
            (
                f'{say("Updated")}: `{data["updated"] or say("n/a")}` | {say("Market open")}: `{_market_open(data)}` '
                f'| {say("Min salary sample")}: `{data["min_sample_per_currency"]}`'
            ),
            '',
            '| ' + ' | '.join((say('City'), say('Open'), say('Share'), say('Office / Hybrid / Remote'), say('Median salary'), say('Top skills'))) + ' |',
            '| --- | ---: | ---: | --- | --- | --- |',
        ]
        for row in data['cities']:
            lbl = city_label(row['city'], lang) or row['label']
            if multi_country:
                lbl = f'{lbl} ({row["country"]})'
            fmt_str = _format_shares(row['formats'])
            lines.append(
                f'| {lbl} | {row["open"]} | {row["share_pct"]:.1f}% | {fmt_str} '
                f'| {_format_medians_cell(row["salaries"])} | {", ".join(row["top_skills"][:4]) or "—"} |'
            )
        if sample_note:
            lines += ['', sample_note]
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    cli = tr_cli(lang)
    subtitle = cli['compare_line'].format(
        day=fmt_short_day(data['updated'], lang) or '—', open=_market_open(data), sample=data['min_sample_per_currency']
    )
    title = cli['cities_compare_title'].format(scope=escape(scope))
    console.print(Panel(Text(subtitle, style=TEXT_MUTED), title=title, border_style='#6B7280'))

    table = Table(show_header=True, header_style='bold', box=None, pad_edge=False)
    table.add_column(cli['col_city'])
    table.add_column(cli['col_open'], justify='right')
    table.add_column(cli['col_share'], justify='right')
    table.add_column(cli['col_formats'], justify='right')
    table.add_column(cli['col_median'], justify='right')
    table.add_column(cli['col_skills'])
    for row in data['cities']:
        lbl = city_label(row['city'], lang) or row['label']
        if multi_country:
            lbl = f'{lbl} ({row["country"]})'
        table.add_row(
            escape(lbl),
            fmt_count(int(row['open'])),
            f'{row["share_pct"]:.1f}%',
            _format_shares(row['formats']),
            escape(_format_medians_cell(row['salaries'])),
            escape(', '.join(row['top_skills'][:4]) or '—'),
        )
    console.print(table)
    if sample_note:
        console.print(Text(sample_note, style=TEXT_MUTED))
    return 0
