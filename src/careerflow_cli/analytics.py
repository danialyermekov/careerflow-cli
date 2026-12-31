"""Market analytics subcommands: compare, skills, salaries, companies, digest (with --json, --csv, --md)."""
import argparse
import asyncio
import contextlib
import csv
import io
import json
import sys
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from rich.console import Console, RenderableType
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import (
    ApiError,
    CareerFlowClient,
    city_country,
    city_label,
    junior_part,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.charts import (
    AMBER,
    GREEN,
    RED,
    TEXT_MUTED,
    comparable_since,
    fmt_count,
    fmt_money,
    new_in_week,
    pixel_bars,
    salary_line,
    skill_label,
)
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.console import print_error
from careerflow_cli.export import (
    build_applied_map,
    parse_published_at,
)
from careerflow_cli.fit import normalize_skill, resolve_user_skills
from careerflow_cli.i18n import (
    city_hint,
    country_market_label,
    country_short,
    fmt_short_day,
    tr,
    tr_cli,
)
from careerflow_cli.offer import compare_offer, offer_text, parse_offer
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import (
    format_professions,
    local_profession,
    normalize_place,
    profession_value,
    resolve_profession,
    resolve_professions,
)
from careerflow_cli.search_run import fetch_saved_search
from careerflow_cli.searches import load_searches, load_seen, update_seen, vacancy_id

MAX_NAME = 60  # the longest name of a skill or a city the site takes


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
        print_error(console, cli, cli['compare_need_two'])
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

    # The junior count of the server covers the whole market, so it is left out next to filtered numbers.
    juniors_by_prof = {} if place or level else {
        str(row.get('profession')): row
        for row in (juniors_data.get('professions') or [])
        if row.get('profession')
    }

    entries: list[dict[str, Any]] = []
    for prof, hist, sal in zip(resolved, histories, salaries, strict=True):
        snap = hist.get('snapshot') or {}
        junior_open, junior_share = (None, None) if place or level else junior_part(juniors_by_prof.get(prof), sal)
        new_7d = new_in_week(hist.get('series'))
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
            'junior_open': junior_open,
            'junior_share': junior_share,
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
    if any(e['new_7d'] is not None for e in entries):  # a row of dashes compares nothing
        tbl.add_row(
            cli['compare_new_7d'],
            *[f"+{fmt_count(e['new_7d'])}" if e['new_7d'] is not None else '—' for e in entries],
        )
    if any(e['junior_share'] is not None and e['junior_open'] is not None for e in entries):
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
            *[markup_escape(format_sources_breakdown(e['sources'], country=eff_country)) or '—' for e in entries],
        )
    tbl.add_row(
        cli['compare_top_skills'],
        *[markup_escape(', '.join(e['top_skills'])) or '—' for e in entries],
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


def _fmt_pp(change: float | None) -> tuple[str, str]:
    if change is None:
        return '—', TEXT_MUTED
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
    if args.place or args.level:
        print_error(console, cli, cli['skills_trend_unfiltered'])
        return 2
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
    start = comparable_since([str(day) for day in data.get('dates') or []], data.get('compared_from'))

    def points(skill: dict[str, Any]) -> float | None:  # an older server sends no dates, only the change
        return None if data.get('dates') and start is None else float(skill.get('change') or 0.0)

    def line(skill: dict[str, Any]) -> str:
        # Days counted by other rules are left out here as well: a jump of the rules would look like one of the market.
        return '—' if points(skill) is None else _sparkline([float(share) for share in (skill.get('shares') or [])[start or 0:]])

    if args.as_csv:
        rows = [
            [
                skill_label(str(s['skill'])),
                int(s.get('open', 0)),
                f"{round(float(s.get('share', 0.0)) * 100, 1)}%",
                '' if (change := points(s)) is None else f'{round(change * 100, 1):+.1f}',
                line(s),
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
                '—' if (change := points(s)) is None else f"{round(change * 100, 1):+.1f} {phrases(lang)('pp')}",
                line(s),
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
        change = points(s)
        pp_txt, pp_color = _fmt_pp(change)
        tbl.add_row(
            markup_escape(skill_label(str(s['skill']))),
            f"{round(float(s.get('share', 0.0)) * 100, 1)}%",
            fmt_count(s.get('open', 0)),
            Text(pp_txt, style=pp_color),
            Text(line(s), style=TEXT_MUTED if change is None else GREEN if change >= 0 else AMBER),
        )
    console.print(tbl)
    if data.get('compared_from') and (start is not None or not data.get('dates')):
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
        _write_md([cli['skills_col_skill'], cli['skills_col_open'], cli['skills_col_share']], rows, aligns=['---', '---:', '---:'])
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


def levels_table(levels: list[dict[str, Any]] | None, country: str, lang: str) -> Table | None:
    """Open postings and the median salary of every level, in the market's own currency where enough of them state it.
    None when the answer has no levels: an older server, or one level was asked for."""
    rows = [row for row in levels or [] if row.get('open')]
    if not rows:
        return None
    cli = tr_cli(lang)
    own = 'RUB' if country.lower() == 'ru' else 'KZT'
    tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['levels_col'], style='bold #FAFAFA')
    tbl.add_column(cli['col_open'], justify='right')
    tbl.add_column(cli['levels_col_median'], justify='right', style=f'bold {GREEN}')
    tbl.add_column(cli['salaries_col_count'], justify='right', style=TEXT_MUTED)
    for row in rows:
        groups = list(row.get('groups') or [])
        group = next((g for g in groups if g.get('currency') == own), groups[0] if groups else None)
        tbl.add_row(
            cli.get(f"level_{str(row['level']).replace('-', '_')}", str(row['level']).capitalize()),
            fmt_count(row['open']),
            fmt_money(group['median'], str(group.get('currency') or '')) if group else '—',
            str(group.get('count', 0)) if group else '—',
        )
    return tbl


def _share(row: dict[str, Any]) -> str:
    share = float(row.get('share') or 0)
    return '<1%' if 0 < share < .005 else f'{round(share * 100)}%'


def _share_table(name_column: str, share_column: str, rows: list[tuple[str, dict[str, Any]]], cli: dict[str, str]) -> Table:
    tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(name_column, style='bold #FAFAFA')
    tbl.add_column(cli['col_open'], justify='right')
    tbl.add_column(share_column, justify='right', style=TEXT_MUTED)
    for name, row in rows:
        tbl.add_row(markup_escape(name), fmt_count(row.get('open', 0)), _share(row))
    return tbl


def skill_view(data: dict[str, Any], lang: str, country: str) -> list[RenderableType]:
    """One skill on the market, for `careerflow skill` and for its window in the dashboard."""
    cli = tr_cli(lang)
    label, open_count = markup_escape(skill_label(str(data['skill']))), int(data.get('open') or 0)
    scope = f' ({country_short(country, lang)})' if country != 'kz' else ''
    if not open_count:
        return [f"[{TEXT_MUTED}]{cli['skill_none'].format(skill=label)}{scope}[/]"]
    view: list[RenderableType] = [f'[bold #FAFAFA]{label}{scope}[/] · ' + cli['skill_header'].format(
        open=f'[bold #FAFAFA]{fmt_count(open_count)}[/]', share=_share(data)[:-1],
        new=fmt_count(data.get('new_7d', 0)), junior=fmt_count(data.get('junior', 0)))]
    groups = list(data.get('groups') or [])
    view += [salary_line(group, cli) for group in groups]
    if not groups:
        view.append(f"[{TEXT_MUTED}]{cli['salary_few'].format(count=data.get('with_salary', 0))}[/]")
    by_level = levels_table(data.get('levels'), country, lang)
    if by_level is not None:
        view.append(by_level)
    view.append(_share_table(cli['skill_professions'], cli['skill_share_profession'],
                             [(local_profession(row['profession'], lang), row) for row in data.get('professions') or []], cli))
    if data.get('with'):
        view.append(_share_table(cli['skill_with'].format(skill=label), cli['skill_share_vacancies'],
                                 [(skill_label(row['skill']), row) for row in data['with']], cli))
    return view


async def _meant_skill(asked: str, client: CareerFlowClient, lang: str, country: str) -> str | None:
    """The skill the server takes a misspelt name for, the way `match` shows it; None if it has no idea or no answer."""
    if not asked or len(asked) > MAX_NAME or ',' in asked:
        return None
    try:
        answer = await client.recommend([asked], lang=lang, country=country)
    except ApiError:
        return None  # the skill is unknown all the same
    return next((str(name) for name in (answer.get('skill_suggestions') or {}).values() if name), None)


async def run_skill(
    args: argparse.Namespace, console: Console, client: CareerFlowClient, lang: str, *, country: str
) -> int:
    cli = tr_cli(lang)
    asked = ' '.join(args.name).strip()
    try:
        if not asked or len(asked) > MAX_NAME or ',' in asked:  # one skill at a time
            raise ApiError('', status_code=404)
        data = await client.market_skill(asked, country=country)
    except ApiError as error:
        if error.status_code != 404 or error.kind == 'not_offered':
            raise
        message = cli['skill_unknown'].format(skill=asked)
        if meant := await _meant_skill(asked, client, lang, country):
            message += ' ' + cli['cmd_close'].format(names=skill_label(meant))
        print_error(console, cli, message)
        return 2
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    label = markup_escape(skill_label(str(data['skill'])))
    if len(asked.split()) > 1 and normalize_skill(asked) not in (normalize_skill(str(data['skill'])), normalize_skill(label)):
        console.print(f"[{TEXT_MUTED}]{cli['skill_one'].format(skill=label)}[/]")
    for part in skill_view(data, lang, country):
        console.print(part)
    if not data.get('open'):
        return 0
    name = str(data['skill'])
    command = f'careerflow courses "{name}"' if ' ' in name else f'careerflow courses {name}'  # cmd.exe knows only double quotes
    console.print(Text(cli['skill_courses'].format(command=command), style=TEXT_MUTED))
    query = urlencode({'skill': data['skill'], **({'country': country} if country != 'kz' else {})})
    url = f'{client.base_url}/market?{query}'
    console.print(f"{cli['web_page']}: [underline #A1A1AA link={url}]{url}[/]")
    return 0


async def run_city(args: argparse.Namespace, console: Console, client: CareerFlowClient, lang: str, *, country: str) -> int:
    cli = tr_cli(lang)
    asked = ' '.join(args.name).strip()
    try:
        if not asked or len(asked) > MAX_NAME:
            raise ApiError('', status_code=404)
        data = await client.market_city(normalize_city(asked) or asked)
    except ApiError as error:
        if error.status_code != 404 or error.kind == 'not_offered':
            raise
        hint = city_hint(asked, city_country(asked) or country, lang)  # misspelt? a city of either market has its page here
        print_error(console, cli, ' '.join(filter(None, (hint, cli['city_page_unknown'].format(city=asked)))))
        return 2
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    slug, country = str(data['city']), str(data.get('country') or 'KZ').lower()
    label, open_count = markup_escape(city_label(slug, lang)), int(data.get('open') or 0)
    if not open_count:
        console.print(f"[{TEXT_MUTED}]{label}: {cli['city_none']}[/]")
        return 0
    console.print(f'[bold #FAFAFA]{label}[/] · ' + cli['city_header'].format(
        open=f'[bold #FAFAFA]{fmt_count(open_count)}[/]', share=_share(data)[:-1],
        new=fmt_count(data.get('new_7d', 0)), junior=fmt_count(data.get('junior', 0))))
    formats = [f"{cli.get('city_' + str(row['format']), row['format'])}: {fmt_count(row['open'])}" for row in data.get('formats') or [] if row.get('open')]
    if formats:
        console.print(' · '.join(formats), style=TEXT_MUTED, markup=False, highlight=False)
    groups = list(data.get('groups') or [])
    for group in groups:
        console.print(salary_line(group, cli))
    if not groups:
        console.print(f"[{TEXT_MUTED}]{cli['salary_few'].format(count=data.get('with_salary', 0))}[/]")
    whole = data.get('country_salary')
    if whole:
        console.print(f"[{TEXT_MUTED}]{cli['city_country_median'].format(median=fmt_money(whole['median'], whole['currency']), count=fmt_count(whole['count']))}[/]")
    by_level = levels_table(data.get('levels'), country, lang)
    if by_level is not None:
        console.print(by_level)
    console.print(_share_table(cli['col_profession'], cli['skill_share_vacancies'],
                               [(local_profession(row['profession'], lang), row) for row in data.get('professions') or []], cli))
    console.print(_share_table(cli['city_skills'], cli['skill_share_vacancies'],
                               [(skill_label(row['skill']), row) for row in data.get('skills') or []], cli))
    url = f'{client.base_url}/cities/{slug}'
    console.print(f"{cli['web_page']}: [underline #A1A1AA link={url}]{url}[/]")
    return 0


async def run_salaries_overview(
    args: argparse.Namespace, console: Console, client: CareerFlowClient, lang: str, *, country: str, default_place: str = ''
) -> int:
    """`careerflow salaries` without a profession: all of them in the market's own currency, the best paid first."""
    cli = tr_cli(lang)
    if args.place:
        print_error(console, cli, cli['salaries_place_needs_profession'])
        return 2
    data = await client.market_salaries_overview(country=country)
    currency, level = str(data.get('currency') or ''), args.level
    found = [(str(row['profession']), (row.get('levels') or {}).get(level) if level else row.get('salary')) for row in data.get('professions') or []]
    overall = (data.get('levels') or {}).get(level) if level else data.get('salary')
    offer = compare_offer(*parse_offer(args.offer, country), overall) if args.offer else None
    if args.as_json:
        if level:  # the same rows as in the table; without a level, everything the site answers
            data = {**{name: data.get(name) for name in ('country', 'updated', 'currency')}, 'level': level,
                    'professions': [{'profession': name, 'salary': pay} for name, pay in found if pay]}
        print(json.dumps({**data, 'offer': offer} if offer else data, ensure_ascii=False, indent=2))
        return 0
    rows = sorted(((name, pay) for name, pay in found if pay), key=lambda row: (-row[1]['median'], row[0]))
    if args.as_csv:
        _write_csv(['profession', 'level', 'currency', 'count', 'p25', 'median', 'p75'],
                   [[name, level or 'all', currency, pay['count'], pay['p25'], pay['median'], pay['p75']] for name, pay in rows])
        return 0
    if args.as_md:
        _write_md([cli['col_profession'], 'p25', cli['levels_col_median'], 'p75', cli['salaries_col_count']],
                  [[local_profession(name, lang), fmt_count(pay['p25']), fmt_money(pay['median'], currency), fmt_count(pay['p75']), str(pay['count'])]
                   for name, pay in rows], aligns=['---', '---:', '---:', '---:', '---:'])
        return 0
    open_count, stated = int(data.get('open') or 0), int(data.get('with_salary') or 0)
    if not level:  # the counts of the whole market say nothing about one level
        console.print(f"[bold #FAFAFA]{country_short(country, lang)}[/] · " + cli['salaries_all_header'].format(
            with_salary=fmt_count(stated), open=fmt_count(open_count), pct=round(stated / open_count * 100) if open_count else 0, currency=currency))
    if default_place:
        console.print(f"[{TEXT_MUTED}]{cli['salaries_default_place'].format(place=default_place)}[/]")
    title = cli.get(f"level_{level.replace('-', '_')}", level.capitalize()) if level else None
    if not rows:
        console.print(f"[{TEXT_MUTED}]{cli['salaries_all_none_level'].format(level=title) if title else cli['salaries_all_none']}[/]")
        if offer:
            console.print(offer_text(offer, overall, cli))
        return 0
    tbl = Table(title=f'{country_short(country, lang)} · {title}' if title else None, border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['col_profession'], style='bold #FAFAFA')
    tbl.add_column('p25', justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['levels_col_median'], justify='right', style=f'bold {GREEN}')
    tbl.add_column('p75', justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['salaries_col_count'], justify='right')
    for name, pay in rows:
        tbl.add_row(local_profession(name, lang), fmt_count(pay['p25']), fmt_money(pay['median'], currency), fmt_count(pay['p75']), fmt_count(pay['count']))
    console.print(tbl)
    if offer:
        console.print(offer_text(offer, overall, cli))
    url = f"{client.base_url}/salaries{'?country=ru' if country == 'ru' else ''}"
    console.print(f"{cli['web_page']}: [underline #A1A1AA link={url}]{url}[/]")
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
    offer = pay = None
    if args.offer:
        amount, currency = parse_offer(args.offer, eff_country)
        pay = next((group for group in groups if group.get('currency') == currency), None)
        offer = compare_offer(amount, currency, pay)

    if args.as_json:
        print(json.dumps({**data, 'offer': offer} if offer else data, ensure_ascii=False, indent=2))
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
    by_level = levels_table(data.get('levels'), eff_country, lang)
    if not groups:
        if open_cnt == 0 and eff_country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        else:
            console.print(f"[{TEXT_MUTED}]{cli['salaries_empty'].format(with_salary=with_sal)}[/]")
        if by_level is not None:
            console.print(by_level)
        if offer and open_cnt:
            console.print(offer_text(offer, None, cli))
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
    if by_level is not None:
        console.print(by_level)
    if offer:
        console.print(offer_text(offer, pay, cli))
    return 0


MAX_COMPANIES = 50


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
    limit = int(args.top if args.top is not None else args.limit)
    if not 1 <= limit <= MAX_COMPANIES:
        print_error(console, cli, cli['companies_limit_range'].format(max_limit=MAX_COMPANIES))
        return 2
    professions = resolve_professions(args.profession)
    profession = profession_value(professions)
    place = normalize_place(args.place) if args.place else (cfg.default_place or None)
    eligibility = validate_eligibility_for_country(getattr(args, 'eligibility', None), eff_country)
    # The server counts every open posting; for several professions a company's counts are added up.
    answers = await asyncio.gather(*(
        client.market_companies(
            profession=name,
            place=place,
            level=args.level,
            city=getattr(args, 'city', None),
            work_format=getattr(args, 'work_format', None),
            eligibility=eligibility,
            source=args.source,
            limit=limit if len(professions) < 2 else MAX_COMPANIES,
            country=eff_country,
        )
        for name in (professions or [None])
    ))
    total = sum(int(data.get('total') or 0) for data in answers)
    merged: dict[str, dict[str, Any]] = {}
    for data in answers:
        for item in data.get('items') or []:
            name = str(item.get('company') or '')
            row = merged.setdefault(name.casefold(), {'company': name, 'open': 0, 'with_salary': 0, 'top_skills': [], 'sources': []})
            row['open'] += int(item.get('open') or 0)
            row['with_salary'] += int(item.get('with_salary') or 0)
            labels = [skill_label(str(skill)) for skill in item.get('top_skills') or []]
            row['top_skills'] = list(dict.fromkeys([*row['top_skills'], *labels]))[:4]
            row['sources'] = sorted({*row['sources'], *(source_name(src, country=eff_country) for src in item.get('sources') or [])})
    companies = sorted(merged.values(), key=lambda c: (-c['open'], -c['with_salary'], c['company'].lower()))[:limit]

    if args.as_json:
        print(
            json.dumps(
                {
                    'country': eff_country.upper(),
                    'profession': profession,
                    'place': place or 'all',
                    'level': args.level,
                    'source': args.source,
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
            markup_escape(c['company']),
            fmt_count(c['open']),
            fmt_count(c['with_salary']),
            markup_escape(', '.join(c['top_skills'])) or '—',
            markup_escape(', '.join(c['sources'])) or '—',
        )
    console.print(tbl)
    if total:  # a server before this field does not send it
        console.print(f"[{TEXT_MUTED}]{cli['companies_counted'].format(total=fmt_count(total))}[/]")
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

    apps_data: dict[str, Any] | None = None
    if client.is_authenticated:
        with contextlib.suppress(ApiError):
            apps_data = await client.list_applications(fresh=False)
    applied_map = build_applied_map(list((apps_data or {}).get('items') or []))

    all_searches = load_searches()
    default_skills = await resolve_user_skills(None, client, cfg)
    sem = asyncio.Semaphore(4)

    async def _evaluate_search(s_name: str, spec: dict[str, Any]) -> dict[str, Any]:
        seen = set(load_seen(s_name))
        async with sem:
            spec_skills = (
                await resolve_user_skills(spec.get('skills'), client, cfg)
                if spec.get('skills')
                else default_skills
            )
            found = await fetch_saved_search(
                client, spec, user_skills=spec_skills, seen=seen, applied_map=applied_map, now=ref_now,
            )
        items, fits = found.items, found.fits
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
        return {
            'name': s_name,
            'ids': fetched_ids,
            'new_count': new_count,
            'ready_new': ready_new if fits is not None else None,
        }

    search_reports = list(
        await asyncio.gather(*(_evaluate_search(s_name, spec) for s_name, spec in all_searches.items()))
    )
    fetched = {rep['name']: rep.pop('ids') for rep in search_reports}

    def remember() -> None:
        """Called once the digest is on the screen: what a failure kept from being shown is new again."""
        if mark_seen:
            sys.stdout.flush()
            for name, ids in fetched.items():
                update_seen(name, ids)

    apps_summary: dict[str, Any] | None = None
    stale_apps: list[dict[str, Any]] = []
    if apps_data is not None:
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
        remember()
        return 0

    if getattr(args, 'short', False):
        short_lines: list[str] = []
        c_lbl = country_short(eff_country, lang)
        mkt_short = f"{c_lbl}: {cli['digest_short_open'].format(count=fmt_count(payload['market']['open']))}"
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
                        entry += f" ({cli['digest_search_ready'].format(ready=rep['ready_new']).split(' (')[0]})"
                else:
                    entry = f"{rep['name']} 0"
                parts.append(entry)
            short_lines.append(f"{cli['digest_searches_head']}: " + ', '.join(parts))
        if apps_summary is not None:
            reached = apps_summary.get('reached') or {}
            apps_line = (
                f"{cli['digest_apps_head']}: "
                + cli['digest_apps_summary'].format(
                    total=int(apps_summary.get('total', 0)),
                    interviews=int(reached.get('interview', 0)),
                    offers=int(reached.get('offer', 0)),
                )
            )
            if stale_apps:
                apps_line += ' · ' + cli['digest_apps_stale_head'].format(days=stale_days) + f' {len(stale_apps)}'
            short_lines.append(apps_line)
        console.print(markup_escape('\n'.join(short_lines)))
        remember()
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
            lines.append(f"  [bold #FAFAFA]{markup_escape(str(rep['name']))}[/]  {badge}")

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
    remember()
    return 0
