"""Market analytics subcommands: compare, skills, salaries (with --json and --csv)."""
import argparse
import asyncio
import csv
import io
import json
import sys
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.charts import (
    GREEN,
    TEXT_MUTED,
    fmt_count,
    fmt_money,
    pixel_bars,
    skill_label,
)
from careerflow_cli.config import UserConfig
from careerflow_cli.i18n import fmt_short_day, tr_cli
from careerflow_cli.professions import local_profession, normalize_place, resolve_profession


def _write_csv(headers: list[str], rows: list[list[Any]]) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    sys.stdout.write(buf.getvalue())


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
) -> int:
    cli = tr_cli(lang)
    resolved: list[str] = []
    for raw in args.professions:
        canonical = resolve_profession(raw)
        if canonical not in resolved:
            resolved.append(canonical)
    if len(resolved) < 2:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['compare_need_two']}")
        return 2

    place = normalize_place(args.place) if args.place else (cfg.default_place or None)

    juniors_task = client.market_juniors()
    hist_tasks = [client.market_history(profession=p, days=7, place=place) for p in resolved]
    sal_tasks = [client.market_salaries(p) for p in resolved]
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
        entries.append({
            'profession': prof,
            'local_name': local_profession(prof, lang),
            'open': int(snap.get('open', 0)),
            'in_kz': int(snap.get('country', 0)),
            'remote': int(snap.get('remote', 0)),
            'new_7d': new_7d,
            'junior_open': int(j_row['junior']) if j_row and j_row.get('junior') is not None else None,
            'junior_share': round(float(j_row['share']), 4) if j_row and j_row.get('share') is not None else None,
            'with_salary': int(sal.get('with_salary', 0)),
            'salaries': groups,
            'top_skills': top_skills,
        })

    if args.as_json:
        print(json.dumps({'place': place or 'all', 'professions': entries}, ensure_ascii=False, indent=2))
        return 0

    if args.as_csv:
        rows = [
            [
                e['profession'],
                e['open'],
                e['in_kz'],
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

    tbl = Table(title=cli['compare_title'], border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['compare_metric'], style='bold #A1A1AA')
    for e in entries:
        tbl.add_column(e['local_name'], style='#FAFAFA')

    tbl.add_row(cli['compare_open'], *[f"[bold {GREEN}]{fmt_count(e['open'])}[/]" for e in entries])
    tbl.add_row(
        cli['compare_place_split'],
        *[f"{fmt_count(e['in_kz'])} / {fmt_count(e['remote'])}" for e in entries],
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
    tbl.add_row(
        cli['compare_top_skills'],
        *[', '.join(e['top_skills']) or '—' for e in entries],
    )
    console.print(tbl)
    return 0


async def run_skills(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    cli = tr_cli(lang)
    profession = resolve_profession(args.profession) if args.profession else None
    place = normalize_place(args.place) if args.place else (cfg.default_place or None)
    limit = max(1, min(int(args.limit), 50))

    data = await client.market_history(profession=profession, days=30, place=place, level=args.level)
    snap = data.get('snapshot') or {}
    raw_skills = list(data.get('skills') or [])[:limit]

    if args.as_json:
        print(
            json.dumps(
                {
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

    if not raw_skills:
        console.print(f"[{TEXT_MUTED}]{cli['skills_empty']}[/]")
        return 0

    scope = local_profession(profession, lang) if profession else cli['skills_all_market']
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
) -> int:
    cli = tr_cli(lang)
    profession = resolve_profession(args.profession)
    data = await client.market_salaries(profession)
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

    pct = round(with_sal / open_cnt * 100) if open_cnt else 0
    console.print(
        f"[bold #FAFAFA]{local_profession(profession, lang)}[/] · "
        + cli['salaries_header'].format(with_salary=fmt_count(with_sal), open=fmt_count(open_cnt), pct=pct)
    )
    if not groups:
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
