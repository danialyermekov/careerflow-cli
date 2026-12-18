"""CLI entry point for CareerFlow: launches the pixel TUI or runs fast stdout subcommands."""
import argparse
import asyncio
import contextlib
import csv
import io
import json
import os
import sys
import webbrowser
from typing import Any

import httpx
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli import __version__
from careerflow_cli.api import (
    DEFAULT_API_URL,
    MAX_VACANCIES_LIMIT,
    VACANCY_SOURCES,
    ApiError,
    CareerFlowClient,
    source_name,
)
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.auth_store import get_token
from careerflow_cli.charts import (
    AMBER,
    GREEN,
    TEXT_MUTED,
    fmt_count,
    fmt_money,
    fmt_signed,
    pixel_bars,
    pixel_line_chart,
    skill_label,
)
from careerflow_cli.config import LANGS, UserConfig, config_path, load_config, save_config
from careerflow_cli.fit import (
    VacancyFit,
    apply_fit_and_filter,
    resolve_user_skills,
    top_missing_skills,
)
from careerflow_cli.i18n import fmt_short_day, format_api_error, tr_cli
from careerflow_cli.personal import (
    APPLICATION_STATUSES,
    REJECTION_REASONS,
    extract_profile_skills,
    run_applications,
    run_apply,
    run_ask,
    run_courses,
    run_history,
    run_login,
    run_logout,
    run_roadmap,
    run_telegram,
    run_whoami,
)
from careerflow_cli.professions import (
    ALIASES,
    PROFESSIONS,
    ProfessionNotFoundError,
    local_profession,
    normalize_place,
    profession_slug,
    resolve_profession,
)
from careerflow_cli.update_check import check_for_update, format_update_notice, update_check_disabled
from careerflow_cli.vacancies_store import load_last_vacancies, save_last_vacancies


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='careerflow',
        description='Terminal dashboard and CLI for Kazakhstan IT vacancies (careerflow.live).',
    )
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    parser.add_argument('--api-url', default=None, help=f'API base URL (default: {DEFAULT_API_URL})')
    parser.add_argument('--lang', choices=LANGS, default=None, help='UI/recommendation language (en, ru, kk)')
    parser.add_argument('--no-splash', action='store_true', help='skip the full-screen pixel CF logo splash')
    parser.add_argument('--no-color', action='store_true', help='disable ANSI colors (also honours NO_COLOR)')
    sub = parser.add_subparsers(dest='command')

    p_market = sub.add_parser('market', help='print market snapshot, trend chart and top skills')
    p_market.add_argument('profession', nargs='?', default=None, help='profession name or alias (e.g. "Data Analyst", "da")')
    p_market.add_argument('--place', default=None, help='filter by place: kz (or country) | remote')
    p_market.add_argument('--level', choices=('junior',), default=None)
    p_market.add_argument('--days', type=int, default=30)
    p_market.add_argument('--json', action='store_true', dest='as_json')

    p_juniors = sub.add_parser('juniors', help='print entry-level IT market summary for Kazakhstan')
    p_juniors.add_argument('--experience', choices=('1-3',), default=None, help='include 1-3 years postings on hh.kz')
    p_juniors.add_argument('--json', action='store_true', dest='as_json')

    p_profs = sub.add_parser('professions', help='list all 20 tracked IT professions with live counts and aliases')
    p_profs.add_argument('--json', action='store_true', dest='as_json')

    p_prof = sub.add_parser('profession', help='detailed summary for one IT profession')
    p_prof.add_argument('name', help='profession name, slug, or alias (e.g. "Data Analyst", "da", "аналитик данных")')
    p_prof.add_argument('--json', action='store_true', dest='as_json')

    p_vac = sub.add_parser('vacancies', help='list open IT vacancies with original links')
    p_vac.add_argument('-q', '--query', dest='query', default=None, help='server text search query (up to 100 chars)')
    p_vac.add_argument('--profession', default=None, help='profession name or alias')
    p_vac.add_argument('--place', default=None, help='kz (or country) | remote')
    p_vac.add_argument('--level', choices=('junior', 'junior-1-3'), default=None)
    p_vac.add_argument('--source', choices=VACANCY_SOURCES, default=None, help='filter by source: hh | freehire | himalayas | remoteok')
    p_vac.add_argument('--salary-only', action='store_true', help='keep only postings that state a salary (server filter)')
    p_vac.add_argument('--skills', default=None, help='comma-separated skills for fit calculation (overrides account/config)')
    p_vac.add_argument('--fit', action='store_true', help='sort vacancies by skill match')
    p_vac.add_argument('--missing-max', type=int, default=None, metavar='N', help='keep vacancies missing at most N skills (e.g. 1)')
    p_vac.add_argument('--limit', type=int, default=15, help=f'number of vacancies to fetch (1-{MAX_VACANCIES_LIMIT})')
    p_vac.add_argument('--urls', action='store_true', help='show full URL column instead of clickable titles')
    p_vac.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_vac.add_argument('--watch', type=int, default=0, metavar='SEC', help='poll every SEC seconds (min 60s) and print newly seen vacancies')
    p_vac.add_argument('--json', action='store_true', dest='as_json')

    p_open = sub.add_parser('open', help='open the N-th vacancy from the last listing in your browser')
    p_open.add_argument('index', type=int, help='1-based vacancy number from the last listing')
    p_open.add_argument('--print-url', action='store_true', help='print the URL instead of opening a browser')

    p_match = sub.add_parser('match', help='rank IT professions by your comma-separated skills')
    p_match.add_argument('skills', nargs='?', default=None, help='comma-separated skills, e.g. "python, sql, docker" (omit with --from-profile)')
    p_match.add_argument('--from-profile', action='store_true', help='use skills from your latest saved account recommendation')
    p_match.add_argument('--save', action='store_true', help='save these skills to your local CLI config')
    p_match.add_argument('--json', action='store_true', dest='as_json')

    sub.add_parser('learn', help='links to interactive browser SQL and Python practice')

    p_login = sub.add_parser('login', help='sign in to your CareerFlow account via browser device code')
    p_login.add_argument('--no-browser', action='store_true', help='do not open the confirmation URL automatically')
    p_login.add_argument('--device-name', default=None, help='custom label for this device in Account')

    sub.add_parser('logout', help='revoke the active CLI token and sign out locally')

    p_whoami = sub.add_parser('whoami', help='show the currently signed-in CareerFlow account')
    p_whoami.add_argument('--json', action='store_true', dest='as_json')

    p_apps = sub.add_parser('applications', aliases=['apps'], help='view or update your tracked job applications')
    p_apps.add_argument('--status', choices=APPLICATION_STATUSES, default=None, dest='status_filter', help='filter list by status')
    p_apps.add_argument('--json', action='store_true', dest='as_json')
    apps_sub = p_apps.add_subparsers(dest='apps_action')
    p_apps_list = apps_sub.add_parser('list', help='list tracked applications')
    p_apps_list.add_argument('--status', choices=APPLICATION_STATUSES, default=None, dest='status_filter')
    p_apps_list.add_argument('--json', action='store_true', dest='as_json')
    p_apps_upd = apps_sub.add_parser('update', help='update an application status, reason, or note')
    p_apps_upd.add_argument('id', help='application ID or unique prefix')
    p_apps_upd.add_argument('--status', choices=APPLICATION_STATUSES, default=None)
    p_apps_upd.add_argument('--reason', choices=REJECTION_REASONS, default=None)
    p_apps_upd.add_argument('--note', default=None)
    p_apps_upd.add_argument('--json', action='store_true', dest='as_json')
    p_apps_del = apps_sub.add_parser('delete', help='remove a tracked application')
    p_apps_del.add_argument('id', help='application ID or unique prefix')

    p_apply = sub.add_parser('apply', help='import a vacancy by URL and add it to your applications tracker')
    p_apply.add_argument('url', help='full https:// link to the vacancy posting')
    p_apply.add_argument('--status', choices=APPLICATION_STATUSES, default='applied')
    p_apply.add_argument('--note', default=None)
    p_apply.add_argument('--json', action='store_true', dest='as_json')

    p_hist = sub.add_parser('history', help='list your saved recommendation runs')
    p_hist.add_argument('--limit', type=int, default=12)
    p_hist.add_argument('--json', action='store_true', dest='as_json')

    p_road = sub.add_parser('roadmap', help='your learning plan in order: next step, hours, vacancies each step opens; mark steps done')
    p_road.add_argument('session_id', nargs='?', default=None, help='session ID or prefix (defaults to latest)')
    p_road.add_argument('--done', action='append', default=None, metavar='SKILL', help='mark a roadmap skill completed (repeatable)')
    p_road.add_argument('--undone', action='append', default=None, metavar='SKILL', help='unmark a completed skill (repeatable)')
    p_road.add_argument('--profession', default=None, help='view or switch to another profession roadmap')
    p_road.add_argument('--pace', type=int, choices=(0, 3, 5, 10), default=None, metavar='HOURS',
                        help='hours of study a week (3, 5 or 10) to date each step; 0 clears it')
    p_road.add_argument('--remind', action=argparse.BooleanOptionalAction, default=None,
                        help='Monday Telegram reminder of the next step (needs `careerflow telegram link`)')
    p_road.add_argument('--json', action='store_true', dest='as_json')

    p_courses = sub.add_parser('courses', help='look up catalog courses for a skill')
    p_courses.add_argument('skill', help='skill name, e.g. "power bi"')
    p_courses.add_argument('--free', action='store_true', help='show free courses only')
    p_courses.add_argument('--json', action='store_true', dest='as_json')

    p_ask = sub.add_parser('ask', help='ask the CareerFlow AI assistant using GEMINI_API_KEY or ANTHROPIC_API_KEY from env')
    p_ask.add_argument('question', help='career question to ask the assistant')
    p_ask.add_argument('--provider', choices=('gemini', 'anthropic'), default=None)
    p_ask.add_argument('--session', default=None, help='recommendation session ID (defaults to latest)')
    p_ask.add_argument('--deep', action='store_true', help='use deep reasoning mode')
    p_ask.add_argument('--json', action='store_true', dest='as_json')

    p_tg = sub.add_parser('telegram', help='check Telegram reminder status or link/unlink your chat')
    p_tg.add_argument('tg_action', nargs='?', choices=('status', 'link', 'unlink'), default='status')
    p_tg.add_argument('--no-browser', action='store_true', help='do not open the Telegram bot link automatically')
    p_tg.add_argument('--json', action='store_true', dest='as_json')

    p_cfg = sub.add_parser('config', help='view or update local CLI defaults (~/.config/careerflow/config.toml)')
    p_cfg.add_argument('--lang', choices=LANGS, default=None, dest='cfg_lang')
    p_cfg.add_argument('--place', default=None, dest='cfg_place', help='default place: kz | remote | all')
    p_cfg.add_argument('--skills', default=None, dest='cfg_skills', help='comma-separated default skills')
    p_cfg.add_argument('--api-url', default=None, dest='cfg_api_url')
    p_cfg.add_argument('--reset', action='store_true', help='reset config to defaults')

    return parser


def _aliases_for(canonical: str) -> str:
    found = [alias for alias, target in ALIASES.items() if target == canonical and alias.isascii() and len(alias) <= 10]
    return ', '.join(found[:3])


def _print_vacancies_csv(
    items: list[dict[str, Any]],
    fits: list[VacancyFit] | None = None,
) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf)
    header = ['title', 'company', 'profession', 'place', 'source', 'salary_min', 'salary_max', 'salary_currency', 'published_at', 'url']
    if fits is not None:
        header.extend(['fit_matched', 'fit_total', 'missing_skills'])
    writer.writerow(header)
    for idx, item in enumerate(items):
        place = 'KZ' if item.get('location_country') == 'KZ' else 'Remote'
        row = [
            item.get('title') or '',
            item.get('company') or '',
            item.get('profession') or '',
            place,
            source_name(item.get('source')),
            item.get('salary_min') or '',
            item.get('salary_max') or '',
            item.get('salary_currency') or '',
            item.get('published_at') or '',
            item.get('url') or '',
        ]
        if fits is not None:
            fit = fits[idx]
            row.extend([fit.matched, fit.total, ', '.join(fit.missing)])
        writer.writerow(row)
    sys.stdout.write(buf.getvalue())


def _fit_style(fit: VacancyFit) -> str:
    if fit.total == 0:
        return TEXT_MUTED
    if len(fit.missing) <= 1:
        return f'bold {GREEN}'
    if fit.matched > 0:
        return AMBER
    return TEXT_MUTED


def _print_vacancies_table(
    console: Console,
    items: list[dict[str, Any]],
    total: int,
    show_urls: bool,
    *,
    lang: str = 'en',
    fits: list[VacancyFit] | None = None,
) -> None:
    cli = tr_cli(lang)
    tbl = Table(title=f'Open vacancies ({fmt_count(total)} total)', border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column('#', justify='right', style=TEXT_MUTED)
    tbl.add_column('Title', max_width=42 if fits is not None else 46)
    tbl.add_column('Company', max_width=22 if fits is not None else 24)
    tbl.add_column('Place')
    if fits is not None:
        tbl.add_column(cli['vac_col_fit'], justify='right')
        tbl.add_column(cli['vac_col_missing'], max_width=28, style=TEXT_MUTED)
    tbl.add_column('Source')
    if show_urls:
        tbl.add_column('URL', overflow='fold', style=TEXT_MUTED)
    for idx, item in enumerate(items):
        place = 'KZ' if item.get('location_country') == 'KZ' else 'Remote'
        title_str = str(item.get('title') or '')
        url = str(item.get('url') or '')
        title_cell = Text(title_str, style=f'link {url}') if (url and not show_urls) else Text(title_str)
        row: list[Any] = [str(idx + 1), title_cell, str(item.get('company') or '—'), place]
        if fits is not None:
            fit = fits[idx]
            missing_str = ', '.join(skill_label(s) for s in fit.missing[:4])
            if len(fit.missing) > 4:
                missing_str += f' +{len(fit.missing) - 4}'
            row.append(Text(fit.label, style=_fit_style(fit)))
            row.append(missing_str or '—')
        row.append(source_name(item.get('source')))
        if show_urls:
            row.append(url)
        tbl.add_row(*row)
    console.print(tbl)
    if fits is not None and items:
        top_gaps = top_missing_skills(fits, limit=5)
        if top_gaps:
            gaps_str = ', '.join(f'{name} ({count})' for name, count in top_gaps)
            console.print(f"[{AMBER}]{cli['vac_top_missing']}[/] {gaps_str}")
        elif any(f.total > 0 for f in fits):
            console.print(f"[{GREEN}]{cli['vac_all_skills_covered']}[/]")
    if items:
        console.print(f"[{TEXT_MUTED}]{cli['vac_open_hint']}[/]")


async def _run_subcommand(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    if args.command == 'learn':
        base = client.base_url
        console.print(f'[bold #FAFAFA]Interactive browser practice on CareerFlow[/]\n'
                      f'  SQL practice:    [underline #16A34A link={base}/learn]{base}/learn[/]\n'
                      f'  Python practice: [underline #16A34A link={base}/learn/python]{base}/learn/python[/]')
        return 0

    if args.command == 'config':
        changed = False
        if args.reset:
            cfg = UserConfig()
            changed = True
        if args.cfg_lang:
            cfg.lang = args.cfg_lang
            changed = True
        if args.cfg_place is not None:
            cfg.default_place = '' if args.cfg_place.lower() == 'all' else (normalize_place(args.cfg_place) or '')
            changed = True
        if args.cfg_skills is not None:
            cfg.skills = [s.strip() for s in args.cfg_skills.replace(';', ',').split(',') if s.strip()]
            changed = True
        if args.cfg_api_url is not None:
            cfg.api_url = args.cfg_api_url.strip()
            changed = True
        if changed:
            saved = save_config(cfg)
            console.print(f'Saved config to {saved}')
        else:
            console.print(f'Config file: {config_path()}')
        console.print(f'  lang          = {cfg.lang}')
        console.print(f'  default_place = {cfg.default_place or "(all)"}')
        console.print(f'  api_url       = {cfg.api_url or DEFAULT_API_URL}')
        console.print(f'  skills        = {", ".join(cfg.skills) or "(none)"}')
        return 0

    if args.command == 'professions':
        history = await client.market_history(days=30)
        by_name = {row['profession']: row for row in (history.get('professions') or [])}
        rows = []
        for name in PROFESSIONS:
            entry = by_name.get(name) or {}
            rows.append({
                'profession': name,
                'local_name': local_profession(name, lang),
                'slug': profession_slug(name),
                'aliases': _aliases_for(name),
                'open': int(entry.get('open', 0)),
                'change': int(entry.get('change', 0)),
            })
        rows.sort(key=lambda r: (-r['open'], r['profession']))
        if args.as_json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        tbl = Table(title='Tracked IT professions (Kazakhstan + remote)', border_style='#27272A', header_style='bold #A1A1AA')
        tbl.add_column('Profession')
        tbl.add_column('Open', justify='right')
        tbl.add_column('Δ', justify='right')
        tbl.add_column('Aliases', style=TEXT_MUTED)
        for r in rows:
            delta, color = fmt_signed(r['change'])
            tbl.add_row(r['profession'], fmt_count(r['open']), Text(delta, style=color), r['aliases'])
        console.print(tbl)
        return 0

    if args.command == 'profession':
        canonical = resolve_profession(args.name)
        history = await client.market_history(profession=canonical, days=30)
        salary = await client.market_salaries(canonical)
        juniors = await client.market_juniors()
        j_row = next((p for p in (juniors.get('professions') or []) if p.get('profession') == canonical), None)
        url = f'{client.base_url}/professions/{profession_slug(canonical)}'
        if args.as_json:
            print(json.dumps({'profession': canonical, 'url': url, 'market': history, 'salary': salary, 'juniors': j_row}, ensure_ascii=False, indent=2))
            return 0
        snap = history.get('snapshot') or {}
        upd = fmt_short_day(history.get('updated'), lang)
        console.print(
            f"[bold #FAFAFA]{local_profession(canonical, lang)}[/]  ·  "
            f"[bold #16A34A]{fmt_count(snap.get('open', 0))}[/] open "
            f"(KZ: {fmt_count(snap.get('country', 0))}, remote: {fmt_count(snap.get('remote', 0))})"
            + (f' · {upd}' if upd else '')
        )
        if j_row:
            console.print(f"Juniors: [bold #16A34A]{fmt_count(j_row['junior'])}[/] ({round(float(j_row['share']) * 100)}% of open)")
        groups = salary.get('groups') or []
        if groups:
            for g in groups:
                console.print(
                    f"Salary: [bold #16A34A]{fmt_money(g['median'], g['currency'])}[/] / month "
                    f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})"
                )
        else:
            console.print(f"[{TEXT_MUTED}]Salary: too few postings state one ({salary.get('with_salary', 0)}).[/]")
        skills = (history.get('skills') or [])[:10]
        if skills:
            items = [(skill_label(s['skill']), float(s['share']), f"{round(float(s['share']) * 100)}%") for s in skills]
            console.print(Panel(pixel_bars(items, accent=GREEN), title='Top skills', border_style='#27272A'))
        console.print(f'Web page: [underline #A1A1AA link={url}]{url}[/]')
        return 0

    if args.command == 'market':
        profession = resolve_profession(args.profession) if args.profession else None
        place = normalize_place(args.place) if args.place else (cfg.default_place or None)
        data = await client.market_history(profession=profession, days=args.days, place=place, level=args.level)
        salary = await client.market_salaries(profession) if profession else None
        if args.as_json:
            payload: dict[str, Any] = {**data, **({'salary': salary} if salary is not None else {})}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        snap = data.get('snapshot') or {}
        title = local_profession(profession, lang) if profession else 'Kazakhstan IT job market'
        header = (
            f"[bold #FAFAFA]{title}[/]  ·  "
            f"[bold #16A34A]{fmt_count(snap.get('open', 0))}[/] open "
            f"(KZ: {fmt_count(snap.get('country', 0))}, remote: {fmt_count(snap.get('remote', 0))})"
        )
        console.print(Panel(pixel_line_chart(data.get('series') or [], width=46, height=6), title=header, border_style='#3F3F46'))
        if salary and salary.get('groups'):
            g = salary['groups'][0]
            console.print(
                f"Median salary: [bold #16A34A]{fmt_money(g['median'], g['currency'])}[/] / month "
                f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})"
            )
        skills = (data.get('skills') or [])[:8]
        if skills:
            items = [(skill_label(s['skill']), float(s['share']), f"{round(float(s['share']) * 100)}%") for s in skills]
            console.print(Panel(pixel_bars(items, accent=GREEN), title='Top skills', border_style='#27272A'))
        if not profession and data.get('professions'):
            tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
            tbl.add_column('Profession')
            tbl.add_column('Open', justify='right')
            tbl.add_column('Change', justify='right')
            for row in data['professions'][:10]:
                delta, color = fmt_signed(int(row.get('change', 0)))
                tbl.add_row(str(row['profession']), fmt_count(row['open']), Text(delta, style=color))
            console.print(tbl)
        return 0

    if args.command == 'juniors':
        data = await client.market_juniors(experience=args.experience)
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        exp = data.get('experience') or {}
        console.print(
            f"[bold #FAFAFA]IT vacancies for juniors (KZ)[/]  ·  "
            f"[bold #16A34A]{fmt_count(data.get('junior', 0))}[/] of {fmt_count(data.get('open', 0))} open "
            f"(KZ: {fmt_count(data.get('in_country', 0))}, remote: {fmt_count(data.get('remote', 0))}, "
            f"1-3 yrs on hh.kz: {fmt_count(exp.get('one_to_three', 0))})"
        )
        profs = (data.get('professions') or [])[:10]
        if profs:
            tbl = Table(title='Where entry is easier', border_style='#27272A', header_style='bold #A1A1AA')
            tbl.add_column('Profession')
            tbl.add_column('Junior', justify='right')
            tbl.add_column('Open', justify='right')
            tbl.add_column('Share', justify='right')
            for row in profs:
                tbl.add_row(str(row['profession']), fmt_count(row['junior']), fmt_count(row['open']), f"{round(float(row['share']) * 100)}%")
            console.print(tbl)
        skills = (data.get('skills') or [])[:8]
        if skills:
            items = [(skill_label(s['skill']), float(s['share']), f"{round(float(s['share']) * 100)}%") for s in skills]
            console.print(Panel(pixel_bars(items, accent=GREEN), title='Junior skills', border_style='#27272A'))
        groups = (data.get('salary') or {}).get('groups') or []
        for g in groups:
            console.print(
                f"Salary: [bold #16A34A]{fmt_money(g['median'], g['currency'])}[/] / month "
                f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})"
            )
        companies = (data.get('companies') or [])[:6]
        if companies:
            comp_str = ', '.join(f"{c['company']} ({c['open']})" for c in companies)
            console.print(f'Top employers: {comp_str}')
        return 0

    if args.command == 'open':
        cli = tr_cli(lang)
        cached = load_last_vacancies()
        if not cached:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['open_empty_cache']}")
            return 2
        if args.index < 1 or args.index > len(cached):
            console.print(
                f"[bold #EF4444]{cli['error']}:[/] "
                + cli['open_out_of_range'].format(index=args.index, total=len(cached))
            )
            return 2
        chosen = cached[args.index - 1]
        url = str(chosen.get('url') or '').strip()
        if not url:
            console.print(f"[bold #EF4444]{cli['error']}:[/] " + cli['open_no_url'].format(index=args.index))
            return 2
        if args.print_url:
            print(url)
            return 0
        with contextlib.suppress(webbrowser.Error, OSError):
            webbrowser.open(url)
        console.print(
            f"[bold #16A34A]{cli['open_opened']}[/] [bold #FAFAFA]#{args.index}[/] "
            f"{chosen.get('title') or ''} · {chosen.get('company') or '—'}\n"
            f'  [underline #A1A1AA link={url}]{url}[/]'
        )
        return 0

    if args.command == 'vacancies':
        cli = tr_cli(lang)
        if args.limit < 1 or args.limit > MAX_VACANCIES_LIMIT:
            console.print(
                f"[bold #EF4444]{cli['error']}:[/] "
                + cli['vac_limit_range'].format(max_limit=MAX_VACANCIES_LIMIT)
            )
            return 2
        if args.missing_max is not None and args.missing_max < 0:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_missing_max_negative']}")
            return 2
        profession = resolve_profession(args.profession) if args.profession else None
        place = normalize_place(args.place) if args.place else (cfg.default_place or None)

        needs_fit = bool(args.skills or args.fit or args.missing_max is not None)
        user_skills = await resolve_user_skills(args.skills, client, cfg)
        if needs_fit and not user_skills:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_no_skills_for_fit']}")
            return 2

        async def fetch_filtered(*, fresh: bool = False) -> tuple[list[dict[str, Any]], int, list[VacancyFit] | None]:
            data = await client.market_vacancies_all(
                profession=profession,
                place=place,
                level=args.level,
                q=args.query,
                has_salary=True if args.salary_only else None,
                source=args.source,
                limit=args.limit,
                fresh=fresh,
            )
            raw_items = list(data.get('items') or [])
            total_count = int(data.get('total', 0))
            if user_skills:
                paired = apply_fit_and_filter(
                    raw_items,
                    user_skills,
                    sort_by_fit=bool(args.fit),
                    missing_max=args.missing_max,
                )
                return [p[0] for p in paired], total_count, [p[1] for p in paired]
            return raw_items, total_count, None

        items, total, fits = await fetch_filtered()
        save_last_vacancies(items)
        if args.as_json:
            payload: dict[str, Any] = {'total': total, 'items': items}
            if fits is not None:
                payload['skills_used'] = user_skills
                payload['items'] = [
                    {**item, 'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)}}
                    for item, fit in zip(items, fits, strict=True)
                ]
                payload['top_missing'] = [{'skill': name, 'count': cnt} for name, cnt in top_missing_skills(fits)]
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if args.as_csv:
            _print_vacancies_csv(items, fits=fits)
            return 0
        _print_vacancies_table(console, items, total, show_urls=args.urls, lang=lang, fits=fits)
        if args.watch and args.watch > 0:
            interval = max(60, args.watch)
            seen = {str(item.get('url') or item.get('source_id')) for item in items}
            console.print(f'[{TEXT_MUTED}]Watching every {interval}s for new vacancies (Ctrl+C to stop)...[/]')
            try:
                while True:
                    await asyncio.sleep(interval)
                    latest, _, _ = await fetch_filtered(fresh=True)
                    fresh_items = [i for i in latest if str(i.get('url') or i.get('source_id')) not in seen]
                    for item in fresh_items:
                        seen.add(str(item.get('url') or item.get('source_id')))
                        console.print(
                            f"[bold #16A34A]NEW[/] [link={item.get('url', '')}]{item.get('title', '')}[/] · "
                            f"{item.get('company') or '—'} ({source_name(item.get('source'))})"
                        )
            except KeyboardInterrupt:
                return 0
        return 0

    if args.command == 'login':
        return await run_login(args, console, client)

    if args.command == 'logout':
        return await run_logout(console, client)

    if args.command == 'whoami':
        return await run_whoami(args, console, client, lang)

    if args.command in {'applications', 'apps'}:
        return await run_applications(args, console, client, lang)

    if args.command == 'apply':
        return await run_apply(args, console, client)

    if args.command == 'history':
        return await run_history(args, console, client, lang)

    if args.command == 'roadmap':
        return await run_roadmap(args, console, client, lang)

    if args.command == 'courses':
        return await run_courses(args, console, client, lang)

    if args.command == 'ask':
        return await run_ask(args, console, client, cfg, lang)

    if args.command == 'telegram':
        return await run_telegram(args, console, client, lang)

    if args.command == 'match':
        if args.skills is not None:
            skills = [s.strip() for s in args.skills.replace(';', ',').split(',') if s.strip()]
            if not skills:
                console.print('[bold #EF4444]Error:[/] Provide at least one skill, e.g. careerflow match "python, sql, docker"')
                return 2
        else:
            skills = []
            if args.from_profile or client.is_authenticated:
                skills = await extract_profile_skills(client)
            if not skills and not args.from_profile:
                skills = list(cfg.skills)
            if not skills:
                console.print('[bold #EF4444]Error:[/] No profile skills found. Pass skills explicitly or run `careerflow login`.')
                return 2
        if args.save:
            cfg.skills = skills
            save_config(cfg)
        data = await client.recommend(skills, lang=lang)
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        ranked = sorted((data.get('final_scores') or {}).items(), key=lambda kv: -float(kv[1]))[:8]
        items = [(local_profession(name, lang), float(score), f'{round(float(score) * 100)}%') for name, score in ranked]
        console.print(Panel(pixel_bars(items, label_width=24, accent=GREEN, max_value=1.0), title='Profession match', border_style='#27272A'))
        top_prof = data.get('top_profession')
        gap = ((data.get('roadmaps_by_profession') or {}).get(top_prof) or {}).get('gap') or {}
        missing = [skill_label(s) for grp in gap.values() for s in (grp or [])]
        if missing:
            console.print(f"[{AMBER}]Top gap for {local_profession(str(top_prof), lang)}:[/] {', '.join(missing[:10])}")
        return 0

    return 0


def main(argv: list[str] | None = None, *, client: CareerFlowClient | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config()
    lang = args.lang or cfg.lang
    api_url = args.api_url or cfg.api_url or None
    no_color = bool(args.no_color or os.environ.get('NO_COLOR'))

    token = get_token(api_url) if client is None else None

    if args.command is None:
        if no_color:
            os.environ['NO_COLOR'] = '1'
        app = CareerFlowApp(
            client=client,
            api_url=api_url,
            token=token,
            show_splash=not args.no_splash,
            lang=lang,
            config=cfg,
        )
        app.run()
        return 0

    console = Console(no_color=no_color)

    async def runner() -> int:
        update_task: asyncio.Task[str | None] | None = (
            asyncio.create_task(check_for_update()) if not update_check_disabled() else None
        )
        try:
            if client is not None:
                rc = await _run_subcommand(args, console, client, cfg, lang)
            else:
                async with CareerFlowClient(base_url=api_url, token=token) as managed:
                    rc = await _run_subcommand(args, console, managed, cfg, lang)
        except BaseException:
            if update_task is not None:
                update_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await update_task
            raise
        if update_task is not None:
            latest = await update_task
            if latest:
                sys.stderr.write(format_update_notice(latest, lang=lang) + '\n')
        return rc

    cli = tr_cli(lang)
    try:
        return asyncio.run(runner())
    except KeyboardInterrupt:
        console.print(f"[{TEXT_MUTED}]{cli['err_cancelled']}[/]")
        return 130
    except (ProfessionNotFoundError, ValueError) as error:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {error}")
        return 2
    except ApiError as error:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {format_api_error(error, lang, default_url=api_url or DEFAULT_API_URL)}")
        return 1
    except httpx.TimeoutException:
        msg = cli['err_cold_start_timeout'].format(url=api_url or DEFAULT_API_URL)
        console.print(f"[bold #EF4444]{cli['error']}:[/] {msg}")
        return 1
    except httpx.HTTPError:
        msg = cli['err_unreachable'].format(url=api_url or DEFAULT_API_URL)
        console.print(f"[bold #EF4444]{cli['error']}:[/] {msg}")
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
