"""`careerflow cities`: Kazakhstan city and remote-bucket breakdown with work format, salary, and top skills."""
import argparse
import asyncio
import csv
import io
import json
import sys
from collections import Counter
from typing import Any

from rich.console import Console
from rich.markup import escape as markup_escape
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import MAX_VACANCIES_LIMIT, ApiError, CareerFlowClient, city_label, city_slugs, source_name
from careerflow_cli.charts import GREEN, TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.console import print_error
from careerflow_cli.fit import normalize_skill
from careerflow_cli.i18n import country_market_label, country_short, tr_cli
from careerflow_cli.me import (
    MIN_SALARY_SAMPLE,
    compute_salary_medians,
    is_hourly_salary,
    is_monthly_or_annual_salary,
)
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import format_professions, local_profession, profession_value, resolve_professions

DEFAULT_CITIES_LIMIT = 200
DEFAULT_CITIES_TOP = 15

_BUCKET_LABELS: dict[str, dict[str, str]] = {
    'en': {
        '__kz_other__': 'KZ (other)',
        '__ru_other__': 'Russia (other)',
        '__worldwide__': 'Worldwide',
        '__kz_listed__': 'KZ listed (remote)',
        '__ru_listed__': 'Russia listed (remote)',
        '__remote__': 'Remote',
    },
    'ru': {
        '__kz_other__': 'КЗ (другие)',
        '__ru_other__': 'Россия (другие)',
        '__worldwide__': 'Мир (удалённо)',
        '__kz_listed__': 'КЗ в списке (удал.)',
        '__ru_listed__': 'Россия в списке (удал.)',
        '__remote__': 'Удалённо',
    },
    'kk': {
        '__kz_other__': 'ҚЗ (басқа)',
        '__ru_other__': 'Ресей (басқа)',
        '__worldwide__': 'Әлем (қашықтан)',
        '__kz_listed__': 'ҚЗ тізімде (қаш.)',
        '__ru_listed__': 'Ресей тізімде (қаш.)',
        '__remote__': 'Қашықтан',
    },
}


def _bucket_key(item: dict[str, Any]) -> str:
    raw_city = str(item.get('location_city') or '').strip().lower()
    if raw_city:
        return raw_city
    raw_elig = str(item.get('eligibility') or '').strip().lower()
    if raw_elig == 'worldwide' or (item.get('is_remote') and item.get('worldwide')):
        return '__worldwide__'
    if raw_elig == 'kz_listed':
        return '__kz_listed__'
    if raw_elig == 'ru_listed':
        return '__ru_listed__'
    loc_country = str(item.get('location_country') or '').strip().upper()
    if loc_country == 'RU' or raw_elig == 'ru':
        return '__ru_other__'
    if loc_country == 'KZ' or raw_elig == 'kz':
        return '__kz_other__'
    return '__remote__'


def _bucket_label(key: str, lang: str) -> str:
    specials = _BUCKET_LABELS.get(lang, _BUCKET_LABELS['en'])
    if key in specials:
        return specials[key]
    return city_label(key, lang) or key.capitalize()


async def fetch_location_counts(
    client: CareerFlowClient,
    listing: dict[str, Any],
    *,
    profession: str | list[str] | None,
    level: str | None,
    source: str | None,
    country: str,
) -> dict[str, int]:
    """Open postings of every city and remote bucket in the whole market. `listing` is the answer the sample came from:
    it counts the cities, and the remote buckets are the totals of their eligibility filters."""
    counts: Counter[str] = Counter()
    for entry in listing.get('cities') or []:
        if isinstance(entry, dict) and (slug := str(entry.get('city') or '').strip().lower()):
            counts[slug] += int(entry.get('count') or entry.get('open') or 0)
    in_cities = counts.total()
    code = country.lower()
    answers = await asyncio.gather(*(
        client.market_vacancies_all(
            profession=profession, level=level, source=source, country=country, eligibility=eligibility, limit=1,
        )
        for eligibility in ('worldwide', f'{code}_listed', code)
    ))
    worldwide, listed, _ = (int(answer.get('total') or 0) for answer in answers)
    # A job open in several cities is in each of them, so what is left after the cities says nothing; an older server
    # names one city per job and does not count those without.
    unnamed = answers[2].get('no_city')
    other = int(unnamed) if unnamed is not None else int(listing.get('total') or 0) - in_cities - worldwide - listed
    counts.update({'__worldwide__': worldwide, f'__{code}_listed__': listed, f'__{code}_other__': max(0, other)})
    return {key: count for key, count in counts.items() if count > 0}


async def fetch_city_facts(client: CareerFlowClient, country: str) -> dict[str, dict[str, Any]]:
    """What is counted over every vacancy of a city: `junior`, the most wanted `profession` and the median `salary`.
    Only for the market as a whole; empty when the server does not count them or does not answer."""
    try:
        data = await client.market_cities(country=country)
    except ApiError:  # the counts are worth showing without them
        return {}
    return {str(row['city']): {name: row.get(name) for name in ('junior', 'profession', 'salary')}
            for row in data.get('items') or [] if 'junior' in row}


def compute_city_breakdown(
    items: list[dict[str, Any]],
    *,
    lang: str = 'en',
    top: int = DEFAULT_CITIES_TOP,
    counts: dict[str, int] | None = None,
    total: int | None = None,
) -> list[dict[str, Any]]:
    """Postings by city or remote bucket: how many are open (`counts`, or the sample itself without them), and the work
    formats, medians and top skills of the `sampled` ones. Shares are of `total` vacancies."""
    total = total or len(items)
    if total == 0:
        return []

    buckets: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        for key in dict.fromkeys((_bucket_key(item), *city_slugs(item))):
            buckets.setdefault(key, []).append(item)
    if counts is not None:
        buckets = {key: buckets.get(key, []) for key in counts}

    rows: list[dict[str, Any]] = []
    for key, group in buckets.items():
        office = 0
        hybrid = 0
        remote = 0
        skill_counts: Counter[str] = Counter()
        skill_display: dict[str, str] = {}
        with_salary = 0
        hourly = 0

        for item in group:
            raw_fmt = str(item.get('work_format') or '').strip().lower()
            if raw_fmt == 'office':
                office += 1
            elif raw_fmt == 'hybrid':
                hybrid += 1
            elif raw_fmt == 'remote' or item.get('is_remote'):
                remote += 1

            if is_monthly_or_annual_salary(item):
                with_salary += 1
            elif is_hourly_salary(item):
                hourly += 1

            seen_in_item: set[str] = set()
            for raw_skill in item.get('skills') or []:
                norm = normalize_skill(str(raw_skill))
                if not norm or norm in seen_in_item:
                    continue
                seen_in_item.add(norm)
                skill_counts[norm] += 1
                if norm not in skill_display:
                    skill_display[norm] = skill_label(str(raw_skill))

        top_skills = [
            skill_display[norm]
            for norm, _cnt in sorted(skill_counts.items(), key=lambda kv: (-kv[1], skill_display[kv[0]]))[:3]
        ]
        rows.append({
            'key': key,
            'location': _bucket_label(key, lang),
            'open': (opened := counts[key] if counts is not None else len(group)),
            'share_pct': round(opened / total * 100.0, 1),
            'sampled': len(group),
            'office': office,
            'hybrid': hybrid,
            'remote': remote,
            'with_salary': with_salary,
            'hourly': hourly,
            'medians': compute_salary_medians(
                group,
                min_sample=MIN_SALARY_SAMPLE,
                include_hourly=False,
                require_currency=True,
                require_period=True,
            ),
            'top_skills': top_skills,
        })

    rows.sort(key=lambda r: (-r['open'], r['location']))
    return rows[: max(1, top)]


def _shown_medians(row: dict[str, Any]) -> list[dict[str, Any]]:
    """The median over every vacancy of the city where the server has it, else the one of the sample."""
    return [row['salary']] if row.get('salary') else [] if 'salary' in row else row['medians']


def _format_formats(row: dict[str, Any]) -> str:
    return f"{row['office']} / {row['hybrid']} / {row['remote']}" if row['sampled'] else '—'


def _format_medians(medians: list[dict[str, Any]]) -> str:
    if not medians:
        return '—'
    return ' · '.join(f"{fmt_money(m['median'], m['currency'])} (n={m['count']})" for m in medians[:2])


async def run_cities(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    """Compare cities and remote buckets by open count, work format, salary, and top skills."""
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    limit = int(getattr(args, 'limit', DEFAULT_CITIES_LIMIT) or DEFAULT_CITIES_LIMIT)
    if limit < 1 or limit > MAX_VACANCIES_LIMIT:
        print_error(console, cli, cli['vac_limit_range'].format(max_limit=MAX_VACANCIES_LIMIT))
        return 2
    top = int(getattr(args, 'top', DEFAULT_CITIES_TOP) or DEFAULT_CITIES_TOP)
    if top < 1 or top > 30:
        print_error(console, cli, cli['cities_top_range'])
        return 2

    professions = resolve_professions(getattr(args, 'profession', None))
    profession = profession_value(professions)
    level = getattr(args, 'level', None)
    source = getattr(args, 'source', None)

    data = await client.market_vacancies_all(
        profession=profession,
        level=level,
        source=source,
        country=eff_country,
        limit=limit,
        fresh=False,
    )
    items = list(data.get('items') or [])
    total_open = int(data.get('total') or len(items))
    counts = await fetch_location_counts(
        client, data, profession=profession, level=level, source=source, country=eff_country,
    ) if total_open else {}
    facts = {} if profession or level or source or not total_open else await fetch_city_facts(client, eff_country)
    rows = [{**row, **facts.get(row['key'], {})}
            for row in compute_city_breakdown(items, lang=lang, top=top, counts=counts, total=total_open)]

    payload: dict[str, Any] = {
        'country': eff_country.upper(),
        'profession': profession,
        'level': level,
        'source': source,
        'scanned': len(items),
        'total_open': total_open,
        'locations': rows,
    }

    if getattr(args, 'as_json', False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if getattr(args, 'as_csv', False):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['location', 'open', 'share_pct', 'office', 'hybrid', 'remote', 'with_salary', 'median_salary', 'top_skills', 'sampled',
                         'junior', 'top_profession', 'median_basis'])
        for r in rows:
            writer.writerow([
                r['location'],
                r['open'],
                r['share_pct'],
                r['office'],
                r['hybrid'],
                r['remote'],
                r['with_salary'],
                _format_medians(_shown_medians(r)),
                ', '.join(r['top_skills']),
                r['sampled'],
                r.get('junior', ''),
                r.get('profession') or '',
                'all' if r.get('salary') else 'sample' if _shown_medians(r) else '',
            ])
        sys.stdout.write(buf.getvalue())
        return 0

    say = phrases(lang)
    footnote = cli['cities_footnote'] + ' ' + (cli['cities_facts'] if facts else cli['cities_sampled'].format(count=fmt_count(len(items))))
    if facts and any('salary' not in row and row['medians'] for row in rows):
        footnote += ' ' + cli['cities_no_facts'].format(count=fmt_count(len(items)))

    def details(row: dict[str, Any]) -> tuple[str, str, str]:
        if not facts:
            return _format_formats(row), _format_medians(row['medians']), ', '.join(row['top_skills']) or '—'
        junior, wanted = row.get('junior'), row.get('profession')
        return ('—' if junior is None else fmt_count(junior), _format_medians(_shown_medians(row)),
                local_profession(wanted, lang) if wanted else '—')

    if getattr(args, 'as_md', False):
        lines = [
            (f"| # | {cli['cities_col_location']} | {say('Open')} | {say('Share')} | {cli['cities_col_junior'] if facts else say('O / H / R')} "
            f"| {cli['cities_col_salary']} | {cli['cities_col_wanted'] if facts else say('Top skills')} |"),
            '| ---: | --- | ---: | ---: | ---: | --- | --- |',
        ]
        for idx, r in enumerate(rows, start=1):
            lines.append(f"| {idx} | {r['location']} | {r['open']} | {r['share_pct']}% | {' | '.join(details(r))} |")
        lines += ['', f'_{footnote}_']
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    if not rows:
        if eff_country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        else:
            console.print(f"[{TEXT_MUTED}]{cli['cities_empty']}[/]")
        return 0

    scope_parts: list[str] = []
    if eff_country != 'kz':
        scope_parts.append(country_short(eff_country, lang))
    if profession:
        scope_parts.append(format_professions(profession, lang))
    if level:
        scope_parts.append(level)
    if source:
        scope_parts.append(source_name(source, country=eff_country))
    scope = ' · '.join(scope_parts)
    title = f"{cli['cities_title']} · {scope}" if scope else cli['cities_title']
    title += f' ({fmt_count(total_open)})'

    tbl = Table(title=title, border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column('#', justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['cities_col_location'], style='bold #FAFAFA')
    tbl.add_column(cli['col_open'], justify='right')
    tbl.add_column(cli['col_share'], justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['cities_col_junior' if facts else 'col_formats'], justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['cities_col_salary'])
    tbl.add_column(cli['cities_col_wanted' if facts else 'col_skills'], max_width=28, style=TEXT_MUTED)

    for idx, r in enumerate(rows, start=1):
        middle, sal_str, last = details(r)
        sal_cell = Text(sal_str, style=GREEN if sal_str != '—' else TEXT_MUTED)
        tbl.add_row(
            str(idx),
            markup_escape(r['location']),
            fmt_count(r['open']),
            f"{r['share_pct']}%",
            middle,
            sal_cell,
            markup_escape(last),
        )

    console.print(tbl)
    console.print(f"[{TEXT_MUTED}]{footnote}[/]")
    return 0
