"""Market analytics subcommands: compare, skills, salaries, companies, digest (with --json, --csv, --md)."""
import argparse
import asyncio
import contextlib
import csv
import io
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from rich.console import Console
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import (
    MAX_VACANCIES_LIMIT,
    ApiError,
    CareerFlowClient,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.charts import (
    AMBER,
    GREEN,
    RED,
    TEXT_MUTED,
    fmt_count,
    fmt_money,
    pixel_bars,
    skill_label,
)
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.export import (
    filter_by_eligibility,
    filter_exclude,
    filter_min_salary,
    filter_since,
    parse_exclude_terms,
    parse_min_salary,
    parse_published_at,
    parse_since,
    since_to_published_after,
)
from careerflow_cli.fit import apply_fit_and_filter, normalize_skill, resolve_user_skills
from careerflow_cli.i18n import (
    country_market_label,
    country_short,
    fmt_short_day,
    tr,
    tr_cli,
)
from careerflow_cli.professions import (
    format_professions,
    local_profession,
    normalize_place,
    profession_value,
    resolve_profession,
    resolve_professions,
)
from careerflow_cli.searches import load_searches, load_seen, update_seen, vacancy_id


def _write_csv(headers: list[str], rows: list[list[Any]]) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    sys.stdout.write(buf.getvalue())


def _md_escape(val: Any) -> str:
    return str(val).replace('|', '\\|').replace('\n', ' ').replace('\r', '').strip()


def _write_md(headers: list[str], rows: list[list[Any]], *, aligns: list[str] | None = None) -> None:
    align_cells = aligns or ['---'] * len(headers)
    lines = [
        '| ' + ' | '.join(_md_escape(h) for h in headers) + ' |',
        '| ' + ' | '.join(align_cells) + ' |',
    ]
    for row in rows:
        lines.append('| ' + ' | '.join(_md_escape(c) for c in row) + ' |')
    sys.stdout.write('\n'.join(lines) + '\n')


def format_sources_breakdown(sources: dict[str, Any] | None, *, country: str | None = None) -> str:
    """Format a `snapshot.sources` dict as `hh.kz 45 · freehire.me 30` sorted by count desc."""
    if not isinstance(sources, dict):
        return ''
    ranked = sorted(
        ((str(k), int(v)) for k, v in sources.items() if isinstance(v, (int, float)) and int(v) > 0),
        key=lambda kv: (-kv[1], kv[0]),
    )
    return ' · '.join(f'{source_name(k, country=country)} {fmt_count(v)}' for k, v in ranked)


def _sum_new_recent(series: list[dict[str, Any]], *, days: int = 7) -> int | None:
    """Sum genuinely new vacancies over up to `days` non-reconstructed days."""
    real_days = [pt for pt in series[-days:] if not pt.get('reconstructed')]
    if not real_days:
        return None
    return sum(int(pt.get('new') or 0) for pt in real_days)


def _format_salary_summary(groups: list[dict[str, Any]], *, with_salary: int, lang: str) -> str:
    cli = tr_cli(lang)
    if not groups:
        return cli['analytics_too_few'].format(count=with_salary) if with_salary else '—'
    return ' / '.join(
        f"{fmt_money(g['median'], g['currency'])} (n={g['count']})"
        for g in groups
    )


async def run_compare(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    resolved: list[str] = []
    for raw in args.professions:
        canonical = resolve_profession(raw)
        if canonical not in resolved:
            resolved.append(canonical)
    if len(resolved) < 2:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['compare_need_two']}")
        return 2

    place = normalize_place(args.place) if args.place else (cfg.default_place or None)
    level = getattr(args, 'level', None)

    juniors_task = client.market_juniors(country=eff_country)
    hist_tasks = [
        client.market_history(profession=p, days=7, place=place, level=level, country=eff_country)
        for p in resolved
    ]
    sal_tasks = [client.market_salaries(p, place=place, level=level, country=eff_country) for p in resolved]
    results = await asyncio.gather(juniors_task, *hist_tasks, *sal_tasks)

    juniors_data: dict[str, Any] = results[0]
    histories: list[dict[str, Any]] = list(results[1 : 1 + len(resolved)])
    salaries: list[dict[str, Any]] = list(results[1 + len(resolved) :])

    juniors_by_prof = {
        str(row.get('profession')): row
        for row in (juniors_data.get('professions') or [])
        if row.get('profession')
    }

    entries: list[dict[str, Any]] = []
    for prof, hist, sal in zip(resolved, histories, salaries, strict=True):
        snap = hist.get('snapshot') or {}
        j_row = juniors_by_prof.get(prof)
        new_7d = _sum_new_recent(hist.get('series') or [], days=7)
        top_skills = [skill_label(str(s['skill'])) for s in (hist.get('skills') or [])[:5] if s.get('skill')]
        groups = list(sal.get('groups') or [])
        local_cnt = int(snap.get('country', 0))
        entries.append({
            'profession': prof,
            'local_name': local_profession(prof, lang),
            'open': int(snap.get('open', 0)),
            'in_kz': local_cnt,
            'in_country': local_cnt,
            'remote': int(snap.get('remote', 0)),
            'sources': dict(snap.get('sources') or {}),
            'new_7d': new_7d,
            'junior_open': int(j_row['junior']) if j_row and j_row.get('junior') is not None else None,
            'junior_share': round(float(j_row['share']), 4) if j_row and j_row.get('share') is not None else None,
            'with_salary': int(sal.get('with_salary', 0)),
            'salaries': groups,
            'top_skills': top_skills,
        })

    if args.as_json:
        print(
            json.dumps(
                {'country': eff_country.upper(), 'place': place or 'all', 'professions': entries},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.as_csv:
        rows = [
            [
                e['profession'],
                e['open'],
                e['in_country'],
                e['remote'],
                '' if e['new_7d'] is None else e['new_7d'],
                '' if e['junior_open'] is None else e['junior_open'],
                '' if e['junior_share'] is None else f"{round(e['junior_share'] * 100, 1)}%",
                ' / '.join(f"{g['median']} {g['currency']}" for g in e['salaries']),
                ', '.join(e['top_skills']),
            ]
            for e in entries
        ]
        _write_csv(
            ['profession', 'open', 'in_kz', 'remote', 'new_7d', 'junior_open', 'junior_share', 'median_salary', 'top_skills'],
            rows,
        )
        return 0

    split_label = f"{country_short(eff_country, lang)} / {tr(lang)['remote']}"
    if getattr(args, 'as_md', False):
        headers = [cli['compare_metric'], *[e['local_name'] for e in entries]]
        md_rows = [
            [cli['compare_open'], *[fmt_count(e['open']) for e in entries]],
            [split_label, *[f"{fmt_count(e['in_country'])} / {fmt_count(e['remote'])}" for e in entries]],
            [cli['compare_new_7d'], *[f"+{fmt_count(e['new_7d'])}" if e['new_7d'] is not None else '—' for e in entries]],
            [
                cli['compare_juniors'],
                *[
                    f"{round(e['junior_share'] * 100)}% ({fmt_count(e['junior_open'])})"
                    if e['junior_share'] is not None and e['junior_open'] is not None
                    else '—'
                    for e in entries
                ],
            ],
            [
                cli['compare_salary'],
                *[_format_salary_summary(e['salaries'], with_salary=e['with_salary'], lang=lang) for e in entries],
            ],
            [cli['compare_sources'], *[format_sources_breakdown(e['sources'], country=eff_country) or '—' for e in entries]],
            [cli['compare_top_skills'], *[', '.join(e['top_skills']) or '—' for e in entries]],
        ]
        _write_md(headers, md_rows)
        return 0

    if all(e['open'] == 0 for e in entries) and eff_country != 'kz':
        console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        return 0

    title = f"{cli['compare_title']} · {country_short(eff_country, lang)}" if eff_country != 'kz' else cli['compare_title']
    tbl = Table(title=title, border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['compare_metric'], style='bold #A1A1AA')
    for e in entries:
        tbl.add_column(e['local_name'], style='#FAFAFA')

    tbl.add_row(cli['compare_open'], *[f"[bold {GREEN}]{fmt_count(e['open'])}[/]" for e in entries])
    tbl.add_row(
        split_label,
        *[f"{fmt_count(e['in_country'])} / {fmt_count(e['remote'])}" for e in entries],
    )
    tbl.add_row(
        cli['compare_new_7d'],
        *[f"+{fmt_count(e['new_7d'])}" if e['new_7d'] is not None else '—' for e in entries],
    )
    tbl.add_row(
        cli['compare_juniors'],
        *[
            f"{round(e['junior_share'] * 100)}% ({fmt_count(e['junior_open'])})"
            if e['junior_share'] is not None and e['junior_open'] is not None
            else '—'
            for e in entries
        ],
    )
    tbl.add_row(
        cli['compare_salary'],
        *[_format_salary_summary(e['salaries'], with_salary=e['with_salary'], lang=lang) for e in entries],
    )
    if any(e['sources'] for e in entries):
        tbl.add_row(
            cli['compare_sources'],
            *[format_sources_breakdown(e['sources'], country=eff_country) or '—' for e in entries],
        )
    tbl.add_row(
        cli['compare_top_skills'],
        *[', '.join(e['top_skills']) or '—' for e in entries],
    )
    console.print(tbl)
    return 0


_SPARK_BLOCKS = '▁▂▃▄▅▆▇█'


def _sparkline(values: list[float]) -> str:
    if not values:
        return '—'
    lo = min(values)
    hi = max(values)
    if hi <= lo:
        return _SPARK_BLOCKS[3] * len(values) if hi > 0 else _SPARK_BLOCKS[0] * len(values)
    span = hi - lo
    return ''.join(_SPARK_BLOCKS[min(7, round((v - lo) / span * 7))] for v in values)


def _fmt_pp(change: float) -> tuple[str, str]:
    pp = round(change * 100, 1)
    if pp > 0:
        return f'+{pp:.1f}', GREEN
    if pp < 0:
        return f'{pp:.1f}', RED
    return '0.0', TEXT_MUTED


async def _run_skills_trend(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    profession: str | None,
    limit: int,
    lang: str,
    *,
    country: str = 'kz',
) -> int:
    cli = tr_cli(lang)
    days = max(7, min(int(getattr(args, 'days', 30) or 30), 90))
    skills_filter = getattr(args, 'skills', None)
    data = await client.market_skills_history(
        profession=profession,
        days=days,
        skills=skills_filter,
        limit=min(limit, 20),
        country=country,
    )
    items = list(data.get('skills') or [])
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if args.as_csv:
        rows = [
            [
                skill_label(str(s['skill'])),
                int(s.get('open', 0)),
                f"{round(float(s.get('share', 0.0)) * 100, 1)}%",
                f"{round(float(s.get('change', 0.0)) * 100, 1):+.1f}",
                _sparkline([float(v) for v in (s.get('shares') or [])]),
            ]
            for s in items
        ]
        _write_csv(['skill', 'open', 'share', 'change_pp', 'trend'], rows)
        return 0
    if getattr(args, 'as_md', False):
        rows = [
            [
                skill_label(str(s['skill'])),
                f"{round(float(s.get('share', 0.0)) * 100, 1)}%",
                fmt_count(s.get('open', 0)),
                f"{round(float(s.get('change', 0.0)) * 100, 1):+.1f} pp",
                _sparkline([float(v) for v in (s.get('shares') or [])]),
            ]
            for s in items
        ]
        _write_md(
            [cli['skills_col_skill'], cli['skills_col_share'], cli['skills_col_open'], cli['skills_col_change'], cli['skills_col_trend']],
            rows,
            aligns=['---', '---:', '---:', '---:', '---'],
        )
        return 0
    if not items:
        console.print(f"[{TEXT_MUTED}]{cli['skills_empty']}[/]")
        return 0

    scope = local_profession(profession, lang) if profession else cli['skills_all_market']
    upd = fmt_short_day(data.get('updated'), lang)
    title = f"{cli['skills_trend_title'].format(scope=scope)}" + (f' · {upd}' if upd else '')
    tbl = Table(title=title, border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['skills_col_skill'], style='bold #FAFAFA')
    tbl.add_column(cli['skills_col_share'], justify='right')
    tbl.add_column(cli['skills_col_open'], justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['skills_col_change'], justify='right')
    tbl.add_column(cli['skills_col_trend'])
    for s in items:
        pp_txt, pp_color = _fmt_pp(float(s.get('change', 0.0)))
        spark = _sparkline([float(v) for v in (s.get('shares') or [])])
        tbl.add_row(
            skill_label(str(s['skill'])),
            f"{round(float(s.get('share', 0.0)) * 100, 1)}%",
            fmt_count(s.get('open', 0)),
            Text(pp_txt, style=pp_color),
            Text(spark, style=GREEN if float(s.get('change', 0.0)) >= 0 else AMBER),
        )
    console.print(tbl)
    if data.get('compared_from'):
        console.print(
            f"[{TEXT_MUTED}]{cli['skills_trend_since'].format(day=fmt_short_day(str(data['compared_from']), lang))}[/]"
        )
    return 0


async def run_skills(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    profession = resolve_profession(args.profession) if args.profession else None
    place = normalize_place(args.place) if args.place else (cfg.default_place or None)
    limit = max(1, min(int(args.limit), 50))
    if getattr(args, 'trend', False):
        return await _run_skills_trend(args, console, client, profession, limit, lang, country=eff_country)

    data = await client.market_history(profession=profession, days=30, place=place, level=args.level, country=eff_country)
    snap = data.get('snapshot') or {}
    raw_skills = list(data.get('skills') or [])[:limit]

    if args.as_json:
        print(
            json.dumps(
                {
                    'country': eff_country.upper(),
                    'profession': profession,
                    'place': place or 'all',
                    'level': args.level,
                    'updated': data.get('updated'),
                    'open': int(snap.get('open', 0)),
                    'skills': [
                        {
                            'skill': s['skill'],
                            'label': skill_label(str(s['skill'])),
                            'open': int(s.get('open', 0)),
                            'share': float(s.get('share', 0.0)),
                        }
                        for s in raw_skills
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.as_csv:
        rows = [
            [skill_label(str(s['skill'])), int(s.get('open', 0)), f"{round(float(s.get('share', 0.0)) * 100, 1)}%"]
            for s in raw_skills
        ]
        _write_csv(['skill', 'open', 'share'], rows)
        return 0

    if getattr(args, 'as_md', False):
        rows = [
            [skill_label(str(s['skill'])), fmt_count(s.get('open', 0)), f"{round(float(s.get('share', 0.0)) * 100, 1)}%"]
            for s in raw_skills
        ]
        _write_md(['Skill', 'Open', 'Share'], rows, aligns=['---', '---:', '---:'])
        return 0

    if not raw_skills:
        if eff_country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        else:
            console.print(f"[{TEXT_MUTED}]{cli['skills_empty']}[/]")
        return 0

    scope = local_profession(profession, lang) if profession else cli['skills_all_market']
    if eff_country != 'kz':
        scope = f'{scope} · {country_short(eff_country, lang)}'
    upd = fmt_short_day(data.get('updated'), lang)
    title = (
        f"[bold #FAFAFA]{cli['skills_title'].format(scope=scope)}[/] · "
        f"[bold {GREEN}]{fmt_count(snap.get('open', 0))}[/] {cli['skills_open_word']}"
        + (f' · {upd}' if upd else '')
    )
    items = [
        (
            skill_label(str(s['skill'])),
            float(s.get('share', 0.0)),
            f"{round(float(s.get('share', 0.0)) * 100):>2}% ({fmt_count(s.get('open', 0))})"
            if s.get('open') is not None
            else f"{round(float(s.get('share', 0.0)) * 100):>2}%",
        )
        for s in raw_skills
    ]
    console.print(Panel(pixel_bars(items, label_width=18, bar_width=24, accent=GREEN), title=title, border_style='#27272A'))
    return 0


async def run_salaries(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
    *,
    cfg: UserConfig | None = None,
    country: str | None = None,
) -> int:
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or (cfg.country if cfg else None))
    profession = resolve_profession(args.profession)
    raw_place = getattr(args, 'place', None)
    place = normalize_place(raw_place) if raw_place else (cfg.default_place if cfg and cfg.default_place else None)
    level = getattr(args, 'level', None)
    data = await client.market_salaries(profession, place=place, level=level, country=eff_country)
    groups = list(data.get('groups') or [])
    open_cnt = int(data.get('open', 0))
    with_sal = int(data.get('with_salary', 0))
    period = str(data.get('period') or 'month')

    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    if args.as_csv:
        rows = [
            [
                profession,
                g.get('currency', ''),
                period,
                g.get('count', 0),
                g.get('p25', ''),
                g.get('median', ''),
                g.get('p75', ''),
                open_cnt,
                with_sal,
            ]
            for g in groups
        ]
        _write_csv(
            ['profession', 'currency', 'period', 'count', 'p25', 'median', 'p75', 'open', 'with_salary'],
            rows,
        )
        return 0

    if getattr(args, 'as_md', False):
        rows = [
            [
                f"{g.get('currency', '')} / {period}",
                fmt_count(g['p25']),
                fmt_money(g['median'], str(g.get('currency') or '')),
                fmt_count(g['p75']),
                str(g.get('count', 0)),
            ]
            for g in groups
        ]
        _write_md(
            [cli['salaries_col_currency'], 'p25', cli['salaries_col_median'], 'p75', cli['salaries_col_count']],
            rows,
            aligns=['---', '---:', '---:', '---:', '---:'],
        )
        return 0

    pct = round(with_sal / open_cnt * 100) if open_cnt else 0
    scope_bits = [
        bit
        for bit in (
            country_short(eff_country, lang) if eff_country != 'kz' else None,
            (country_short(eff_country, lang) if place == 'country' else place),
            level,
        )
        if bit
    ]
    scope_bits = list(dict.fromkeys(scope_bits))
    scope_suffix = f" ({' · '.join(scope_bits)})" if scope_bits else ''
    console.print(
        f"[bold #FAFAFA]{local_profession(profession, lang)}{scope_suffix}[/] · "
        + cli['salaries_header'].format(with_salary=fmt_count(with_sal), open=fmt_count(open_cnt), pct=pct)
    )
    if not groups:
        if open_cnt == 0 and eff_country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        else:
            console.print(f"[{TEXT_MUTED}]{cli['salaries_empty'].format(with_salary=with_sal)}[/]")
        return 0

    tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['salaries_col_currency'], style='bold #FAFAFA')
    tbl.add_column('p25', justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['salaries_col_median'], justify='right', style=f'bold {GREEN}')
    tbl.add_column('p75', justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['salaries_col_count'], justify='right')
    for g in groups:
        cur = str(g.get('currency') or '')
        tbl.add_row(
            f'{cur} / {period}',
            fmt_count(g['p25']),
            fmt_money(g['median'], cur),
            fmt_count(g['p75']),
            str(g.get('count', 0)),
        )
    console.print(tbl)
    return 0


async def run_companies(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    limit = int(args.limit)
    if limit < 1 or limit > MAX_VACANCIES_LIMIT:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] "
            + cli['vac_limit_range'].format(max_limit=MAX_VACANCIES_LIMIT)
        )
        return 2
    top_n = max(1, min(int(args.top), 50))
    professions = resolve_professions(args.profession)
    profession = profession_value(professions)
    place = normalize_place(args.place) if args.place else (cfg.default_place or None)

    eligibility = validate_eligibility_for_country(getattr(args, 'eligibility', None), eff_country)
    data = await client.market_vacancies_all(
        profession=profession,
        place=place,
        level=args.level,
        city=getattr(args, 'city', None),
        work_format=getattr(args, 'work_format', None),
        eligibility=eligibility,
        source=args.source,
        country=eff_country,
        limit=limit,
        fresh=False,
    )
    items = filter_by_eligibility(list(data.get('items') or []), eligibility)
    total = int(data.get('total', len(items)))

    buckets: dict[str, dict[str, Any]] = {}
    for item in items:
        raw_name = str(item.get('company') or '').strip()
        if not raw_name:
            continue
        key = raw_name.lower()
        bucket = buckets.get(key)
        if bucket is None:
            bucket = {
                'company': raw_name,
                'open': 0,
                'with_salary': 0,
                'skills': Counter(),
                'skill_display': {},
                'sources': set(),
            }
            buckets[key] = bucket
        bucket['open'] += 1
        if item.get('salary_min') or item.get('salary_max'):
            bucket['with_salary'] += 1
        src = str(item.get('source') or '').strip()
        if src:
            bucket['sources'].add(source_name(src, url=item.get('url'), country=eff_country))
        for raw_skill in (item.get('skills') or []):
            clean = str(raw_skill).strip()
            if not clean:
                continue
            norm = normalize_skill(clean)
            if not norm:
                continue
            bucket['skills'][norm] += 1
            if norm not in bucket['skill_display']:
                bucket['skill_display'][norm] = skill_label(clean)

    ranked_raw = sorted(
        buckets.values(),
        key=lambda b: (-b['open'], -b['with_salary'], b['company'].lower()),
    )[:top_n]
    companies = [
        {
            'company': b['company'],
            'open': b['open'],
            'with_salary': b['with_salary'],
            'top_skills': [
                b['skill_display'][norm]
                for norm, _ in sorted(b['skills'].items(), key=lambda kv: (-kv[1], b['skill_display'][kv[0]]))[:4]
            ],
            'sources': sorted(b['sources']),
        }
        for b in ranked_raw
    ]

    if args.as_json:
        print(
            json.dumps(
                {
                    'country': eff_country.upper(),
                    'profession': profession,
                    'place': place or 'all',
                    'level': args.level,
                    'source': args.source,
                    'sampled': len(items),
                    'total': total,
                    'companies': companies,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.as_csv:
        rows = [
            [
                c['company'],
                c['open'],
                c['with_salary'],
                ', '.join(c['top_skills']),
                ', '.join(c['sources']),
            ]
            for c in companies
        ]
        _write_csv(['company', 'open', 'with_salary', 'top_skills', 'sources'], rows)
        return 0

    if getattr(args, 'as_md', False):
        rows = [
            [
                c['company'],
                fmt_count(c['open']),
                fmt_count(c['with_salary']),
                ', '.join(c['top_skills']) or '—',
                ', '.join(c['sources']) or '—',
            ]
            for c in companies
        ]
        _write_md(
            [
                cli['companies_col_company'],
                cli['companies_col_open'],
                cli['companies_col_salary'],
                cli['companies_col_skills'],
                cli['companies_col_sources'],
            ],
            rows,
            aligns=['---', '---:', '---:', '---', '---'],
        )
        return 0

    if not companies:
        if eff_country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        else:
            console.print(f"[{TEXT_MUTED}]{cli['companies_empty']}[/]")
        return 0

    scope = format_professions(profession, lang) if profession else cli['skills_all_market']
    if eff_country != 'kz':
        scope = f'{scope} · {country_short(eff_country, lang)}'
    tbl = Table(
        title=cli['companies_title'].format(scope=scope),
        border_style='#27272A',
        header_style='bold #A1A1AA',
    )
    tbl.add_column(cli['companies_col_company'], style='bold #FAFAFA', max_width=28)
    tbl.add_column(cli['companies_col_open'], justify='right', style=f'bold {GREEN}')
    tbl.add_column(cli['companies_col_salary'], justify='right')
    tbl.add_column(cli['companies_col_skills'], max_width=34, style=TEXT_MUTED)
    tbl.add_column(cli['companies_col_sources'], style=TEXT_MUTED)
    for c in companies:
        tbl.add_row(
            c['company'],
            fmt_count(c['open']),
            fmt_count(c['with_salary']),
            ', '.join(c['top_skills']) or '—',
            ', '.join(c['sources']) or '—',
        )
    console.print(tbl)
    console.print(f"[{TEXT_MUTED}]{cli['companies_sampled'].format(sampled=fmt_count(len(items)), total=fmt_count(total))}[/]")
    return 0


async def run_digest(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
    now: datetime | None = None,
) -> int:
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    stale_days = max(1, int(getattr(args, 'stale_days', 7) or 7))
    mark_seen = bool(getattr(args, 'mark_seen', False))

    history = await client.market_history(days=7, country=eff_country)
    snap = history.get('snapshot') or {}
    real_series = [pt for pt in (history.get('series') or []) if not pt.get('reconstructed')]
    latest_pt = real_series[-1] if real_series else None

    all_searches = load_searches()
    default_skills = await resolve_user_skills(None, client, cfg)
    sem = asyncio.Semaphore(4)

    async def _evaluate_search(s_name: str, spec: dict[str, Any]) -> dict[str, Any]:
        spec_country = normalize_country(spec.get('country') or 'kz')
        pub_after = None
        if spec.get('since'):
            with contextlib.suppress(ValueError):
                pub_after = since_to_published_after(str(spec['since']), now=ref_now)
        async with sem:
            data = await client.market_vacancies_all(
                profession=spec.get('profession'),
                place=spec.get('place'),
                level=spec.get('level'),
                city=spec.get('city'),
                work_format=spec.get('work_format'),
                eligibility=spec.get('eligibility'),
                published_after=pub_after,
                q=spec.get('query'),
                has_salary=True if (spec.get('salary_only') or spec.get('min_salary')) else None,
                source=spec.get('source'),
                country=spec_country,
                limit=int(spec.get('limit') or 50),
                fresh=False,
            )
            spec_skills = (
                await resolve_user_skills(spec.get('skills'), client, cfg)
                if spec.get('skills')
                else default_skills
            )
        items = filter_by_eligibility(list(data.get('items') or []), spec.get('eligibility'))
        if spec.get('since'):
            with contextlib.suppress(ValueError):
                items = filter_since(items, parse_since(str(spec['since'])), now=ref_now)
        if spec.get('min_salary'):
            with contextlib.suppress(ValueError):
                items = filter_min_salary(items, parse_min_salary(str(spec['min_salary']), default_country=spec_country))
        if spec.get('exclude'):
            items = filter_exclude(items, parse_exclude_terms(str(spec['exclude'])))
        fits = None
        if spec_skills:
            paired = apply_fit_and_filter(
                items,
                spec_skills,
                sort_by_fit=bool(spec.get('fit') or spec.get('sort') == 'fit'),
                missing_max=spec.get('missing_max'),
            )
            items = [p[0] for p in paired]
            fits = [p[1] for p in paired]

        seen = set(load_seen(s_name))
        fetched_ids: list[str] = []
        new_count = 0
        ready_new = 0
        for idx, item in enumerate(items):
            vid = vacancy_id(item)
            fetched_ids.append(vid)
            if vid and vid not in seen:
                new_count += 1
                if fits is not None and fits[idx].total > 0 and len(fits[idx].missing) <= 1:
                    ready_new += 1
        if mark_seen:
            update_seen(s_name, fetched_ids)
        return {
            'name': s_name,
            'new_count': new_count,
            'ready_new': ready_new if fits is not None else None,
        }

    search_reports = list(
        await asyncio.gather(*(_evaluate_search(s_name, spec) for s_name, spec in all_searches.items()))
    )

    apps_summary: dict[str, Any] | None = None
    stale_apps: list[dict[str, Any]] = []
    if client.is_authenticated:
        with contextlib.suppress(ApiError):
            apps_data = await client.list_applications(fresh=False)
            apps_summary = dict(apps_data.get('summary') or {})
            for app in (apps_data.get('items') or []):
                if str(app.get('status') or '') != 'applied':
                    continue
                dt = parse_published_at(app.get('updated_at') or app.get('applied_at') or app.get('created_at'))
                if dt is None:
                    continue
                age_days = max(0, (ref_now.date() - dt.date()).days)
                if age_days >= stale_days:
                    stale_apps.append({
                        'id': str(app.get('id', ''))[:8],
                        'title': str(app.get('title') or ''),
                        'company': str(app.get('company') or '—'),
                        'days': age_days,
                    })
            stale_apps.sort(key=lambda a: -a['days'])

    payload = {
        'country': eff_country.upper(),
        'updated': history.get('updated'),
        'market': {
            'open': int(snap.get('open', 0)),
            'in_kz': int(snap.get('country', 0)),
            'in_country': int(snap.get('country', 0)),
            'remote': int(snap.get('remote', 0)),
            'sources': dict(snap.get('sources') or {}),
            'latest_new': int(latest_pt.get('new', 0)) if latest_pt else None,
            'latest_day': latest_pt.get('day') if latest_pt else None,
        },
        'searches': search_reports,
        'marked_seen': mark_seen,
        'applications': (
            {
                'summary': apps_summary,
                'stale_days': stale_days,
                'stale': stale_apps,
            }
            if apps_summary is not None
            else None
        ),
    }

    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if getattr(args, 'short', False):
        short_lines: list[str] = []
        c_lbl = country_short(eff_country, lang)
        mkt_short = f"{c_lbl}: {fmt_count(payload['market']['open'])} open"
        if latest_pt is not None:
            new_s = cli['digest_market_new'].format(
                count=fmt_count(int(latest_pt.get('new', 0))),
                day=fmt_short_day(str(latest_pt.get('day') or ''), lang),
            )
            mkt_short += f' ({new_s})'
        short_lines.append(mkt_short)
        if search_reports:
            parts: list[str] = []
            for rep in search_reports:
                if rep['new_count'] > 0:
                    entry = f"{rep['name']} +{rep['new_count']}"
                    if rep['ready_new']:
                        entry += f" ({rep['ready_new']} ready)"
                else:
                    entry = f"{rep['name']} 0"
                parts.append(entry)
            short_lines.append(f"{cli['digest_searches_head']}: " + ', '.join(parts))
        if apps_summary is not None:
            reached = apps_summary.get('reached') or {}
            apps_line = (
                f"{cli['digest_apps_head']}: {int(apps_summary.get('total', 0))} total, "
                f"{int(reached.get('interview', 0))} interview, {int(reached.get('offer', 0))} offer"
            )
            if stale_apps:
                apps_line += f', {len(stale_apps)} stale >={stale_days}d'
            short_lines.append(apps_line)
        console.print('\n'.join(short_lines))
        return 0

    lines: list[str] = []
    mkt_line = cli['digest_market_line'].format(
        open=fmt_count(payload['market']['open']),
        country=country_short(eff_country, lang),
        local=fmt_count(payload['market']['in_country']),
        remote=fmt_count(payload['market']['remote']),
    )
    if latest_pt is not None:
        new_str = cli['digest_market_new'].format(
            count=fmt_count(int(latest_pt.get('new', 0))),
            day=fmt_short_day(str(latest_pt.get('day') or ''), lang),
        )
        mkt_line += f' · [bold {GREEN}]{new_str}[/]'
    lines.append(f"[bold #FAFAFA]{cli['digest_market_head']} ({country_market_label(eff_country, lang)})[/]")
    lines.append(f'  {mkt_line}')
    src_str = format_sources_breakdown(payload['market']['sources'], country=eff_country)
    if src_str:
        lines.append(f'  [{TEXT_MUTED}]{src_str}[/]')

    lines.append(f"\n[bold #FAFAFA]{cli['digest_searches_head']}[/]")
    if not search_reports:
        lines.append(f"  [{TEXT_MUTED}]{cli['digest_searches_empty']}[/]")
    else:
        for rep in search_reports:
            if rep['new_count'] > 0:
                badge = f"[bold {GREEN}]{cli['digest_search_new'].format(count=rep['new_count'])}[/]"
                if rep['ready_new']:
                    badge += f" · [{AMBER}]{cli['digest_search_ready'].format(ready=rep['ready_new'])}[/]"
            else:
                badge = f"[{TEXT_MUTED}]{cli['digest_search_none']}[/]"
            lines.append(f"  [bold #FAFAFA]{rep['name']}[/]  {badge}")

    lines.append(f"\n[bold #FAFAFA]{cli['digest_apps_head']}[/]")
    if apps_summary is None:
        lines.append(f"  [{TEXT_MUTED}]{cli['digest_apps_signed_out']}[/]")
    else:
        reached = apps_summary.get('reached') or {}
        lines.append(
            '  '
            + cli['digest_apps_summary'].format(
                total=int(apps_summary.get('total', 0)),
                interviews=int(reached.get('interview', 0)),
                offers=int(reached.get('offer', 0)),
            )
        )
        if stale_apps:
            lines.append(f"  [{AMBER}]{cli['digest_apps_stale_head'].format(days=stale_days)}[/]")
            for st in stale_apps[:6]:
                lines.append(
                    f"    [{TEXT_MUTED}]{markup_escape(str(st['id']))}[/] "
                    f"{markup_escape(str(st['title']))} · {markup_escape(str(st['company']))} "
                    f"[{AMBER}]({st['days']}d)[/]"
                )
        else:
            lines.append(f"  [{TEXT_MUTED}]{cli['digest_apps_no_stale'].format(days=stale_days)}[/]")

    if search_reports:
        hint = cli['digest_marked_seen'] if mark_seen else cli['digest_peek_hint']
        lines.append(f'\n[{TEXT_MUTED}]{hint}[/]')

    upd = fmt_short_day(history.get('updated'), lang)
    title = f"{cli['digest_title']}" + (f' · {upd}' if upd else '')
    console.print(Panel('\n'.join(lines), title=title, border_style='#27272A'))
    return 0
