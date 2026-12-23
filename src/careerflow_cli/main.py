"""CLI entry point for CareerFlow: launches the pixel TUI or runs fast stdout subcommands."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import functools
import json
import os
import sys
import webbrowser
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from rich.console import Console
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli import __version__
from careerflow_cli.analytics import (
    format_sources_breakdown,
    run_companies,
    run_compare,
    run_digest,
    run_salaries,
    run_skills,
)
from careerflow_cli.api import (
    BREAKDOWN_DIMENSIONS,
    DEFAULT_API_URL,
    ELIGIBILITY_VALUES,
    MAX_VACANCIES_LIMIT,
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
    ApiError,
    CareerFlowClient,
    city_label,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.apps_analytics import run_applications_export, run_applications_stats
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
    scale_label,
    share_limit,
    skill_label,
)
from careerflow_cli.cities import DEFAULT_CITIES_LIMIT, DEFAULT_CITIES_TOP, run_cities
from careerflow_cli.commands_help import run_commands_help
from careerflow_cli.completion import SHELLS, generate_completion
from careerflow_cli.config import (
    LANGS,
    UserConfig,
    config_path,
    load_config,
    normalize_country,
    save_config,
)
from careerflow_cli.doctor import run_doctor
from careerflow_cli.export import (
    applied_status_for,
    build_applied_map,
    dedupe_vacancies,
    export_vacancies_to_file,
    filter_by_eligibility,
    filter_exclude,
    filter_min_salary,
    filter_since,
    format_vacancies_csv,
    format_vacancies_markdown,
    format_vacancy_age,
    format_vacancy_eligibility,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
    format_work_format,
    infer_export_format,
    market_min_salary,
    parse_exclude_terms,
    parse_min_salary,
    parse_since,
    salary_sort_key,
    since_to_published_after,
)
from careerflow_cli.fit import (
    VacancyFit,
    apply_fit_and_filter,
    compute_fit,
    fit_from_match_item,
    normalize_skill,
    parse_skills_csv,
    resolve_user_skills,
    top_missing_skills,
)
from careerflow_cli.i18n import (
    country_in_label,
    country_market_label,
    country_name,
    country_short,
    fmt_app_status,
    fmt_short_day,
    format_api_error,
    tr_cli,
)
from careerflow_cli.mcp_install import MCP_CLIENTS, MCP_MODES, run_mcp_install_cli
from careerflow_cli.mcp_server import run_mcp_stdio
from careerflow_cli.me import DEFAULT_ME_DAYS, DEFAULT_ME_LIMIT, DEFAULT_ME_MISSING_MAX, run_me
from careerflow_cli.notify import send_notification
from careerflow_cli.personal import (
    APPLICATION_STATUSES,
    REJECTION_REASONS,
    STATUS_STYLES,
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
    format_professions,
    local_profession,
    normalize_place,
    profession_slug,
    profession_value,
    resolve_profession,
    resolve_professions,
)
from careerflow_cli.roi import DEFAULT_ROI_LIMIT, DEFAULT_ROI_TOP, run_roi
from careerflow_cli.searches import (
    MIN_WATCH_SECONDS,
    load_searches,
    load_seen,
    remove_search,
    save_search,
    update_seen,
    vacancy_id,
)
from careerflow_cli.seen_store import (
    DEFAULT_SEEN_BUCKET,
    clear_seen,
    filter_unseen,
    get_seen_keys,
    list_seen_summary,
    normalize_bucket,
    normalize_seen_key,
    unmark_seen,
)
from careerflow_cli.seen_store import mark_seen as store_mark_seen
from careerflow_cli.setup_wizard import run_init_wizard
from careerflow_cli.update_check import (
    STARTUP_CHECK_TIMEOUT,
    check_for_update,
    format_update_notice,
    update_check_disabled,
)
from careerflow_cli.updater import (
    detect_install_method,
    prompt_startup_update,
    relaunch_careerflow,
    run_update_command,
    run_upgrade,
)
from careerflow_cli.vacancies_store import load_last_vacancies, save_last_vacancies


def _country_arg(raw: str) -> str:
    try:
        return normalize_country(raw)
    except ValueError as err:
        raise argparse.ArgumentTypeError(str(err)) from err


def _report_country_arg(raw: str) -> str:
    clean = str(raw).strip().lower()
    if clean == 'all':
        return 'kz,ru'
    parts = [p.strip() for p in clean.replace(';', ',').split(',') if p.strip()]
    if not parts:
        raise argparse.ArgumentTypeError("Empty --country value. Use: kz | ru | kz,ru | all.")
    out: list[str] = []
    for part in parts:
        try:
            code = normalize_country(part)
        except ValueError as err:
            raise argparse.ArgumentTypeError(str(err)) from err
        if code not in out:
            out.append(code)
    return ','.join(out)


def _add_country_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        '--country',
        type=_country_arg,
        default=argparse.SUPPRESS,
        metavar='kz|ru',
        help='target market: kz | ru (case-insensitive, default from config)',
    )


def _add_vacancy_filter_args(parser: argparse.ArgumentParser) -> None:
    _add_country_arg(parser)
    parser.add_argument('-q', '--query', dest='query', default=None, help='server text search query (up to 100 chars)')
    parser.add_argument(
        '--profession',
        nargs='+',
        action='extend',
        default=None,
        metavar='ROLE',
        help='profession name(s) or alias(es), e.g. ds ml or ds,ml (repeatable)',
    )
    parser.add_argument('--place', default=None, help='country (local) | remote')
    parser.add_argument('--city', default=None, help='filter by city slug or name (e.g. astana, almaty, moscow, kazan)')
    parser.add_argument('--format', dest='work_format', choices=WORK_FORMATS, default=None, help='work format: office | hybrid | remote')
    parser.add_argument('--eligibility', choices=ELIGIBILITY_VALUES, default=None, help='eligibility: kz | kz_listed | ru | ru_listed | worldwide')
    parser.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='seniority level: junior | junior-1-3 | middle | senior | lead')
    parser.add_argument('--source', default=None, help='filter by source: hh | freehire | himalayas | remoteok | <local source>')
    parser.add_argument('--salary-only', action='store_true', help='keep only postings that state a salary (server filter)')
    parser.add_argument('--min-salary', default=None, metavar='AMOUNT', help='minimum monthly salary (KZT for kz, RUB for ru; supports ₽, руб, $, €)')
    parser.add_argument('-x', '--exclude', default=None, metavar='TERMS', help='comma-separated keywords/companies to exclude (e.g. "senior, lead, 1c")')
    parser.add_argument('--skills', default=None, help='comma-separated skills for fit calculation (overrides account/config)')
    parser.add_argument('--fit', action='store_true', help='sort vacancies by skill match (shorthand for --sort fit)')
    parser.add_argument('--sort', choices=('date', 'salary', 'fit'), default=None, help='sort order: date | salary | fit')
    parser.add_argument('--since', default=None, metavar='PERIOD', help='keep postings published within period (e.g. 24h, 3d, 7d, 2w)')
    parser.add_argument('--missing-max', type=int, default=None, metavar='N', help='keep vacancies missing at most N skills (e.g. 1)')
    parser.add_argument('--hide-applied', action='store_true', help='hide vacancies already in your applications tracker')
    parser.add_argument('--dedupe', action='store_true', help='collapse cross-posted duplicates with the same company and title')
    parser.add_argument('--limit', type=int, default=15, help=f'number of vacancies to fetch (1-{MAX_VACANCIES_LIMIT})')


def _timeout_arg(value: str) -> float:
    seconds = float(value)
    if not 1 <= seconds <= 600:
        raise argparse.ArgumentTypeError('must be 1 to 600 seconds')
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='careerflow',
        description='Terminal dashboard and CLI for IT vacancies in Kazakhstan and Russia (careerflow.live).',
    )
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    parser.add_argument('--api-url', default=None, help=f'API base URL (default: {DEFAULT_API_URL})')
    parser.add_argument('--lang', choices=LANGS, default=None, help='UI/recommendation language (en, ru, kk)')
    parser.add_argument('--country', type=_country_arg, default=None, metavar='kz|ru', help='target market: kz | ru (default: kz)')
    parser.add_argument('--no-cache', action='store_true', help='bypass local disk cache for public market endpoints')
    parser.add_argument('--timeout', type=_timeout_arg, default=None, metavar='SECONDS',
                        help='give up after this long without an answer (default: 3 attempts of 35 seconds)')
    parser.add_argument('--no-splash', action='store_true', help='skip the full-screen pixel CF logo splash')
    parser.add_argument('--no-color', action='store_true', help='disable ANSI colors (also honours NO_COLOR)')
    sub = parser.add_subparsers(dest='command')

    p_market = sub.add_parser('market', help='print market snapshot, trend chart and top skills')
    p_market.add_argument('profession', nargs='?', default=None, help='profession name or alias (e.g. "Data Analyst", "da")')
    _add_country_arg(p_market)
    p_market.add_argument('--place', default=None, help='filter by place: country | remote')
    p_market.add_argument('--level', choices=VACANCY_LEVELS, default=None)
    p_market.add_argument('--days', type=int, default=30)
    p_market.add_argument('--json', action='store_true', dest='as_json')

    p_report = sub.add_parser('report', help='generate a shareable Markdown or self-contained HTML market report with SVG trend chart')
    p_report.add_argument('profession', nargs='*', default=None, help='optional profession name(s) or alias(es), e.g. ds ml')
    p_report.add_argument(
        '--country',
        dest='report_country',
        type=_report_country_arg,
        default=None,
        metavar='kz|ru|kz,ru|all',
        help='target market(s): kz, ru, or kz,ru / all for side-by-side comparison',
    )
    p_report.add_argument('--place', default=None, help='filter by place: country | remote')
    p_report.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='filter by seniority level')
    p_report.add_argument('--days', type=int, default=30, help='trend window in days (7-90, default 30)')
    p_report.add_argument('--md', action='store_true', dest='as_md', help='render Markdown report (default for stdout)')
    p_report.add_argument('--html', action='store_true', dest='as_html', help='render self-contained single-file HTML report with inline SVG chart')
    p_report.add_argument('--json', action='store_true', dest='as_json', help='render structured JSON payload')
    p_report.add_argument('-o', '--output', default=None, metavar='PATH', help='write report to file (format inferred from .html, .md, or .json)')
    p_report.add_argument('--open', action='store_true', dest='open_file', help='open the written -o report file in the default browser')

    p_juniors = sub.add_parser('juniors', help='print entry-level IT market summary')
    _add_country_arg(p_juniors)
    p_juniors.add_argument('--experience', choices=('1-3',), default=None, help='include 1-3 years postings on hh')
    p_juniors.add_argument('--json', action='store_true', dest='as_json')

    p_profs = sub.add_parser('professions', help='list all 20 tracked IT professions with live counts and aliases')
    _add_country_arg(p_profs)
    p_profs.add_argument('--json', action='store_true', dest='as_json')

    p_prof = sub.add_parser('profession', help='detailed summary for one IT profession')
    p_prof.add_argument('name', help='profession name, slug, or alias (e.g. "Data Analyst", "da", "аналитик данных")')
    _add_country_arg(p_prof)
    p_prof.add_argument('--json', action='store_true', dest='as_json')

    p_compare = sub.add_parser('compare', help='compare IT professions side by side (open, new/7d, juniors, salary, top skills)')
    p_compare.add_argument('professions', nargs='+', help='two or more profession names or aliases, e.g. da ds de')
    _add_country_arg(p_compare)
    p_compare.add_argument('--place', default=None, help='filter by place: country | remote')
    p_compare.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='filter by seniority level')
    p_compare.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_compare.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_compare.add_argument('--json', action='store_true', dest='as_json')

    p_cmp_cities = sub.add_parser('compare-cities', help='compare 2-6 cities side by side (open, formats, salaries, top skills)')
    p_cmp_cities.add_argument('cities', nargs='+', help='two or more city names or slugs, e.g. almaty astana')
    _add_country_arg(p_cmp_cities)
    p_cmp_cities.add_argument('--profession', nargs='+', action='extend', default=None, metavar='ROLE', help='optional profession name(s) or alias(es)')
    p_cmp_cities.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='filter by seniority level')
    p_cmp_cities.add_argument('--source', choices=VACANCY_SOURCES, default=None, help='filter by source')
    p_cmp_cities.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_cmp_cities.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_cmp_cities.add_argument('--json', action='store_true', dest='as_json')

    p_skills = sub.add_parser('skills', help='top skills in demand with vacancy share bars or trend sparklines')
    p_skills.add_argument('profession', nargs='?', default=None, help='optional profession name or alias')
    _add_country_arg(p_skills)
    p_skills.add_argument('--place', default=None, help='filter by place: country | remote')
    p_skills.add_argument('--level', choices=VACANCY_LEVELS, default=None)
    p_skills.add_argument('--trend', action='store_true', help='show daily skill demand sparklines and change (pp) from /market/skills/history')
    p_skills.add_argument('--days', type=int, default=30, help='history window in days for --trend (7-90)')
    p_skills.add_argument('--skills', default=None, help='comma-separated skills to track with --trend')
    p_skills.add_argument('--limit', type=int, default=15, help='number of top skills to show (1-50)')
    p_skills.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_skills.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_skills.add_argument('--json', action='store_true', dest='as_json')

    p_trend = sub.add_parser('trend', help='daily open-vacancy trend, percent change, and 7d new count for one profession')
    p_trend.add_argument('profession', help='profession name or alias (e.g. de, ds, "Data Engineer")')
    _add_country_arg(p_trend)
    p_trend.add_argument('--place', default=None, help='filter by place: country | remote')
    p_trend.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='filter by seniority level')
    p_trend.add_argument('--days', type=int, default=30, help='history window in days (7-90, default 30)')
    p_trend.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_trend.add_argument('--json', action='store_true', dest='as_json')

    p_rising = sub.add_parser('rising', help='top rising (>= +1 pp) and falling (<= -1 pp) skills with sample threshold')
    p_rising.add_argument('profession', nargs='?', default=None, help='optional profession name or alias')
    _add_country_arg(p_rising)
    p_rising.add_argument('--days', type=int, default=30, help='history window in days (7-90, default 30)')
    p_rising.add_argument('--limit', type=int, default=5, help='max rising/falling skills each (1-15, default 5)')
    p_rising.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_rising.add_argument('--json', action='store_true', dest='as_json')

    p_salaries = sub.add_parser('salaries', help='salary spread (p25, median, p75) by currency for a profession')
    p_salaries.add_argument('profession', help='profession name, slug, or alias (e.g. da, ml, "Data Analyst")')
    _add_country_arg(p_salaries)
    p_salaries.add_argument('--place', default=None, help='filter by place: country | remote')
    p_salaries.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='filter by seniority level')
    p_salaries.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_salaries.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_salaries.add_argument('--json', action='store_true', dest='as_json')

    p_sal_trend = sub.add_parser('salary-trend', help='daily monthly-salary quantiles and salary-transparency trend')
    p_sal_trend.add_argument('profession', nargs='?', default=None, help='optional profession name or alias')
    _add_country_arg(p_sal_trend)
    p_sal_trend.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='filter by seniority level')
    p_sal_trend.add_argument('--currency', default=None, help='3-letter ISO currency code (e.g. KZT, USD, RUB)')
    p_sal_trend.add_argument('--days', type=int, default=30, help='history window in days (7-365, default 30)')
    p_sal_trend.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_sal_trend.add_argument('--json', action='store_true', dest='as_json')

    p_breakdown = sub.add_parser('breakdown', help='daily market share trend by level, experience, work_format, eligibility, city, or source')
    p_breakdown.add_argument('dimension', choices=BREAKDOWN_DIMENSIONS, help='breakdown dimension')
    p_breakdown.add_argument('profession', nargs='?', default=None, help='optional profession name or alias')
    _add_country_arg(p_breakdown)
    p_breakdown.add_argument('--days', type=int, default=30, help='history window in days (7-365, default 30)')
    p_breakdown.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_breakdown.add_argument('--json', action='store_true', dest='as_json')

    p_velocity = sub.add_parser('velocity', help='daily hiring velocity: open, new, closed vacancies, median days open, unique companies')
    p_velocity.add_argument('profession', nargs='?', default=None, help='optional profession name or alias')
    _add_country_arg(p_velocity)
    p_velocity.add_argument('--days', type=int, default=30, help='history window in days (7-365, default 30)')
    p_velocity.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_velocity.add_argument('--json', action='store_true', dest='as_json')

    p_comp = sub.add_parser('companies', help='rank hiring companies from open vacancies or weekly snapshots')
    p_comp.add_argument('profession', nargs='*', default=None, help='optional profession name(s) or alias(es), e.g. ds ml')
    _add_country_arg(p_comp)
    p_comp.add_argument('--place', default=None, help='filter by place: country | remote')
    p_comp.add_argument('--city', default=None, help='filter by city (e.g. astana, almaty, moscow)')
    p_comp.add_argument('--format', dest='work_format', choices=WORK_FORMATS, default=None, help='work format: office | hybrid | remote')
    p_comp.add_argument('--eligibility', choices=ELIGIBILITY_VALUES, default=None, help='eligibility: kz | kz_listed | ru | ru_listed | worldwide')
    p_comp.add_argument('--level', choices=VACANCY_LEVELS, default=None)
    p_comp.add_argument('--source', choices=VACANCY_SOURCES, default=None, help='filter by source: hh | freehire | himalayas | remoteok')
    p_comp.add_argument('--limit', type=int, default=15, help='number of companies (1-50, default 15)')
    p_comp.add_argument('--top', type=int, default=None, help='same as --limit')
    p_comp.add_argument('--weekly', action='store_true', help='show weekly top-companies history with week-over-week change')
    p_comp.add_argument('--weeks', type=int, default=8, help='number of weeks for --weekly (1-52, default 8)')
    p_comp.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_comp.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_comp.add_argument('--json', action='store_true', dest='as_json')

    p_digest = sub.add_parser('digest', help='one-screen morning summary: market today, saved searches, stale applications')
    _add_country_arg(p_digest)
    p_digest.add_argument('--stale-days', type=int, default=7, metavar='N', help='flag applied items waiting >= N days without reply (default 7)')
    p_digest.add_argument('--mark-seen', action='store_true', help='mark current saved-search vacancies as seen (read-only by default)')
    p_digest.add_argument('--short', action='store_true', help='compact 3-line summary for terminal startup or cron')
    p_digest.add_argument('--json', action='store_true', dest='as_json')

    p_me = sub.add_parser('me', help='your weekly personal market snapshot without login (matching count, gaps, top 5 new, median salary)')
    _add_country_arg(p_me)
    p_me.add_argument('--skills', default=None, help='comma-separated skills (defaults to signed-in profile or config.toml)')
    p_me.add_argument(
        '--profession',
        nargs='+',
        action='extend',
        default=None,
        metavar='ROLE',
        help='optional profession name(s) or alias(es), e.g. ds ml',
    )
    p_me.add_argument('--place', default=None, help='filter by place: country | remote')
    p_me.add_argument('--city', default=None, help='filter by city (e.g. astana, almaty, moscow)')
    p_me.add_argument('--format', dest='work_format', choices=WORK_FORMATS, default=None, help='work format: office | hybrid | remote')
    p_me.add_argument('--eligibility', choices=ELIGIBILITY_VALUES, default=None, help='eligibility: kz | kz_listed | ru | ru_listed | worldwide')
    p_me.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='seniority level')
    p_me.add_argument('--min-salary', default=None, metavar='AMOUNT', help='minimum monthly salary (KZT for kz, RUB for ru; supports ₽, руб, $, €)')
    p_me.add_argument('-x', '--exclude', default=None, metavar='TERMS', help='comma-separated keywords/companies to exclude')
    p_me.add_argument('--days', type=int, default=DEFAULT_ME_DAYS, help=f'window in days for new postings (1-30, default {DEFAULT_ME_DAYS})')
    p_me.add_argument('--missing-max', type=int, default=DEFAULT_ME_MISSING_MAX, metavar='N', help=f'max missing skills to count as matching (default {DEFAULT_ME_MISSING_MAX})')
    p_me.add_argument('--limit', type=int, default=DEFAULT_ME_LIMIT, help=f'max postings to scan (1-{MAX_VACANCIES_LIMIT}, default {DEFAULT_ME_LIMIT})')
    p_me.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_me.add_argument('--json', action='store_true', dest='as_json')

    p_whatif = sub.add_parser(
        'whatif',
        help='simulate adding 1+ skills to your stack and see exact newly unlocked vacancies across the market',
    )
    p_whatif.add_argument('add_skills', nargs='+', metavar='SKILL', help='skill(s) to add, e.g. +pytorch +airflow or "pytorch, airflow"')
    _add_country_arg(p_whatif)
    p_whatif.add_argument('--skills', default=None, help='override baseline skills (comma-separated)')
    p_whatif.add_argument(
        '--profession',
        nargs='+',
        action='extend',
        default=None,
        metavar='ROLE',
        help='optional profession name(s) or alias(es), e.g. ds ml',
    )
    p_whatif.add_argument('--place', default=None, help='filter by place: country | remote')
    p_whatif.add_argument('--city', default=None, help='filter by city (e.g. astana, almaty, moscow)')
    p_whatif.add_argument('--format', dest='work_format', choices=WORK_FORMATS, default=None, help='work format: office | hybrid | remote')
    p_whatif.add_argument('--eligibility', choices=ELIGIBILITY_VALUES, default=None, help='eligibility: kz | kz_listed | ru | ru_listed | worldwide')
    p_whatif.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='seniority level')
    p_whatif.add_argument('--missing-max', type=int, default=1, metavar='N', help='max missing skills to count as unlocked (default 1)')
    p_whatif.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_whatif.add_argument('--json', action='store_true', dest='as_json')

    p_vac = sub.add_parser('vacancies', help='list open IT vacancies with original links')
    _add_vacancy_filter_args(p_vac)
    p_vac.add_argument('--no-local', action='store_true', help='ignore local_vacancies.json / local_sources/*.json feeds')
    p_vac.add_argument('--exclude-seen', action='store_true', help='skip vacancies already marked seen in --seen-bucket')
    p_vac.add_argument('--mark-seen', action='store_true', help='mark returned vacancies as seen in --seen-bucket')
    p_vac.add_argument('--seen-bucket', default=DEFAULT_SEEN_BUCKET, metavar='NAME', help=f'seen bucket name (default "{DEFAULT_SEEN_BUCKET}")')
    p_vac.add_argument('--urls', action='store_true', help='show full URL column instead of clickable titles')
    p_vac.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_vac.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_vac.add_argument('--json', action='store_true', dest='as_json')
    p_vac.add_argument('-o', '--output', default=None, metavar='PATH', help='export vacancies to file (.csv, .json, .jsonl, .md)')
    p_vac.add_argument('--append', action='store_true', help='append to existing -o file, skipping duplicates')

    p_seen = sub.add_parser('seen', help='inspect, mark, or clear locally seen vacancies (shared with MCP)')
    p_seen.add_argument('--bucket', default=None, metavar='NAME', help='bucket name (omit for all buckets)')
    p_seen.add_argument('--limit', type=int, default=50, help='max entries to show (default 50)')
    p_seen.add_argument('--json', action='store_true', dest='as_json')
    seen_sub = p_seen.add_subparsers(dest='seen_action')
    p_seen_list = seen_sub.add_parser('list', help='list seen buckets and recent entries')
    p_seen_list.add_argument('--bucket', default=None, metavar='NAME')
    p_seen_list.add_argument('--limit', type=int, default=50)
    p_seen_list.add_argument('--json', action='store_true', dest='as_json')
    p_seen_mark = seen_sub.add_parser('mark', help='mark one or more vacancy URLs as seen')
    p_seen_mark.add_argument('urls', nargs='+', help='vacancy URL(s) to mark seen')
    p_seen_mark.add_argument('--bucket', default=DEFAULT_SEEN_BUCKET, metavar='NAME')
    p_seen_mark.add_argument('--json', action='store_true', dest='as_json')
    p_seen_rm = seen_sub.add_parser('rm', aliases=['unmark'], help='remove specific vacancy URL(s) from a seen bucket')
    p_seen_rm.add_argument('urls', nargs='+', help='vacancy URL(s) to unmark')
    p_seen_rm.add_argument('--bucket', default=DEFAULT_SEEN_BUCKET, metavar='NAME')
    p_seen_rm.add_argument('--json', action='store_true', dest='as_json')
    p_seen_clear = seen_sub.add_parser('clear', help='clear one seen bucket (or all buckets when --bucket is omitted)')
    p_seen_clear.add_argument('--bucket', default=None, metavar='NAME')
    p_seen_clear.add_argument('--json', action='store_true', dest='as_json')

    p_last = sub.add_parser('last', help='replay the last cached vacancy listing offline (zero API calls)')
    p_last.add_argument('--urls', action='store_true', help='show full URL column instead of clickable titles')
    p_last.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_last.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_last.add_argument('--json', action='store_true', dest='as_json')

    p_open = sub.add_parser('open', help='open one or more vacancies from the last listing in your browser (e.g. 2, 1 3, 1-4)')
    p_open.add_argument('targets', nargs='+', metavar='N_OR_RANGE', help='1-based vacancy numbers or ranges (e.g. 2, 1 3, 1-4; max 10)')
    p_open.add_argument('--print-url', action='store_true', help='print the URL(s) instead of opening a browser')

    p_show = sub.add_parser('show', help='inspect full details of vacancy #N from the last listing offline (zero API calls)')
    p_show.add_argument('index', type=int, metavar='N', help='1-based vacancy number from the last listing')
    p_show.add_argument('--skills', default=None, help='comma-separated skills to highlight matched vs missing skills')
    p_show.add_argument('--json', action='store_true', dest='as_json')

    p_search = sub.add_parser('search', help='manage saved vacancy searches (save, list, run, rm)')
    search_sub = p_search.add_subparsers(dest='search_action')
    p_search_save = search_sub.add_parser('save', help='save a named vacancy search')
    p_search_save.add_argument('name', help='search name (e.g. da-kz, go-hh)')
    _add_vacancy_filter_args(p_search_save)
    p_search_list = search_sub.add_parser('list', help='list saved vacancy searches')
    p_search_list.add_argument('--json', action='store_true', dest='as_json')
    p_search_run = search_sub.add_parser(
        'run',
        aliases=['show'],
        help='run a saved search and show all current matches without marking as seen',
    )
    p_search_run.add_argument('name', help='saved search name to run')
    p_search_run.add_argument('--urls', action='store_true', help='show full URL column instead of clickable titles')
    p_search_run.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_search_run.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_search_run.add_argument('--json', action='store_true', dest='as_json')
    p_search_run.add_argument('-o', '--output', default=None, metavar='PATH', help='export vacancies to file (.csv, .json, .jsonl, .md)')
    p_search_run.add_argument('--append', action='store_true', help='append to existing -o file, skipping duplicates')
    p_search_sync = search_sub.add_parser('sync', help='one list of saved searches here and in your account on careerflow.live')
    p_search_sync.add_argument('--json', action='store_true', dest='as_json')
    p_search_rm = search_sub.add_parser('rm', help='remove a saved search and its seen history')
    p_search_rm.add_argument('name', help='saved search name to remove')

    p_new = sub.add_parser('new', help='show newly appeared vacancies for a saved search (or all saved searches)')
    p_new.add_argument('name', nargs='?', default=None, help='saved search name (omit to check all saved searches)')
    p_new.add_argument('--urls', action='store_true', help='show full URL column instead of clickable titles')
    p_new.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_new.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_new.add_argument('--json', action='store_true', dest='as_json')
    p_new.add_argument('-o', '--output', default=None, metavar='PATH', help='export new vacancies to file (.csv, .json, .jsonl, .md)')
    p_new.add_argument('--append', action='store_true', help='append to existing -o file, skipping duplicates')
    p_new.add_argument('--watch', type=int, default=0, metavar='SEC', help=f'poll saved searches every SEC seconds (min {MIN_WATCH_SECONDS}s)')
    p_new.add_argument('--notify', action='store_true', help='send OS desktop notification when new vacancies appear')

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
    p_apps_stats = apps_sub.add_parser('stats', help='show application funnel, conversion rates by source, and rejection reasons')
    p_apps_stats.add_argument('--stale-days', type=int, default=7, metavar='N', help='flag applied items waiting >= N days (default 7)')
    p_apps_stats.add_argument('--md', action='store_true', dest='as_md', help='output Markdown summary to stdout')
    p_apps_stats.add_argument('--json', action='store_true', dest='as_json')
    p_apps_exp = apps_sub.add_parser('export', help='export tracked applications to CSV, JSON, or Markdown')
    p_apps_exp.add_argument('--status', choices=APPLICATION_STATUSES, default=None, dest='status_filter')
    p_apps_exp.add_argument('-o', '--output', default=None, metavar='PATH', help='write export to file (.csv, .json, .md)')
    p_apps_exp.add_argument('--csv', action='store_true', dest='as_csv')
    p_apps_exp.add_argument('--md', action='store_true', dest='as_md')
    p_apps_exp.add_argument('--json', action='store_true', dest='as_json')

    p_apply = sub.add_parser('apply', help='add vacancy URL(s) or listing numbers (#N / 1-3) to your applications tracker')
    p_apply.add_argument('targets', nargs='+', metavar='URL_OR_N', help='vacancy https:// URL(s) or 1-based numbers/ranges from the last listing (e.g. 2, 1 3, 1-3)')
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
    p_cfg.add_argument('--country', type=_country_arg, default=None, dest='cfg_country', metavar='kz|ru', help='default market: kz | ru')
    p_cfg.add_argument('--place', default=None, dest='cfg_place', help='default place: country | remote | all')
    p_cfg.add_argument('--skills', default=None, dest='cfg_skills', help='replace comma-separated default skills')
    p_cfg.add_argument('--add-skills', default=None, dest='cfg_add_skills', help='append skills without overwriting existing ones')
    p_cfg.add_argument('--rm-skills', default=None, dest='cfg_rm_skills', help='remove specified skills from local config')
    p_cfg.add_argument('--sync-skills', action='store_true', dest='cfg_sync_skills', help='copy skills from your signed-in account into config.toml')
    p_cfg.add_argument('--api-url', default=None, dest='cfg_api_url')
    p_cfg.add_argument('--reset', action='store_true', help='reset config to defaults')
    p_cfg.add_argument('--json', action='store_true', dest='as_json')

    p_comp_sh = sub.add_parser('completion', help='print shell tab-completion script (powershell, bash, zsh)')
    p_comp_sh.add_argument('shell', choices=SHELLS, help='target shell: powershell | bash | zsh')

    p_upd = sub.add_parser('update', aliases=['upgrade'], help='check PyPI and upgrade careerflow-cli in place')
    p_upd.add_argument('--check', action='store_true', help='check for a new version without installing')
    p_upd.add_argument('-y', '--yes', action='store_true', dest='assume_yes', help='install without confirmation prompt')
    p_upd.add_argument('--json', action='store_true', dest='as_json')

    p_mcp = sub.add_parser('mcp', help='run stdio MCP server or install config for Claude Desktop, Cursor, Claude Code, or Codex')
    mcp_sub = p_mcp.add_subparsers(dest='mcp_action')
    p_mcp_inst = mcp_sub.add_parser('install', help='add CareerFlow MCP server to Claude Desktop, Cursor, Claude Code, or Codex')
    p_mcp_inst.add_argument('client', choices=MCP_CLIENTS, help='target client: claude-desktop | cursor | claude-code | codex')
    p_mcp_inst.add_argument('--mode', choices=MCP_MODES, default='auto', help='launch mode: auto | uvx | local (default auto)')
    p_mcp_inst.add_argument('--project', action='store_true', help='write project-scoped config (.cursor/mcp.json or .mcp.json)')
    p_mcp_inst.add_argument('--path', default=None, metavar='FILE', help='explicit target JSON config path')
    p_mcp_inst.add_argument('--dry-run', action='store_true', help='preview target path and JSON entry without modifying files')
    p_mcp_inst.add_argument('--json', action='store_true', dest='as_json')
    p_mcp_uninst = mcp_sub.add_parser('uninstall', help='remove CareerFlow MCP server entry from client config')
    p_mcp_uninst.add_argument('client', choices=MCP_CLIENTS, help='target client: claude-desktop | cursor | claude-code | codex')
    p_mcp_uninst.add_argument('--project', action='store_true', help='target project-scoped config')
    p_mcp_uninst.add_argument('--path', default=None, metavar='FILE', help='explicit target JSON config path')
    p_mcp_uninst.add_argument('--dry-run', action='store_true', help='preview removal without modifying files')
    p_mcp_uninst.add_argument('--json', action='store_true', dest='as_json')

    p_init = sub.add_parser('init', help='interactive quick setup for market, language, skills, and a starter saved search')
    p_init.add_argument('--country', type=_country_arg, default=None, dest='init_country', metavar='kz|ru', help='default market: kz | ru')
    p_init.add_argument('--lang', choices=LANGS, default=None, dest='init_lang', help='default language: en | ru | kk')
    p_init.add_argument('--place', default=None, dest='init_place', help='default place: all | country | remote')
    p_init.add_argument('--skills', default=None, dest='init_skills', help='comma-separated core skills')
    p_init.add_argument('--search-name', default=None, dest='init_search_name', help='optional starter saved search name')
    p_init.add_argument('--profession', nargs='+', action='extend', default=None, dest='init_profession', metavar='ROLE', help='profession(s) for starter saved search')
    p_init.add_argument('--city', default=None, dest='init_city', help='city for starter saved search')
    p_init.add_argument('--yes', action='store_true', dest='non_interactive', help='save defaults without prompting')
    p_init.add_argument('--json', action='store_true', dest='as_json')

    p_doc = sub.add_parser('doctor', help='check CLI version, API reachability, auth status, config, and MCP extra')
    _add_country_arg(p_doc)
    p_doc.add_argument('--json', action='store_true', dest='as_json')

    p_roi = sub.add_parser('roi', help='rank missing skills by how many additional live vacancies each skill unlocks')
    p_roi.add_argument('profession', nargs='*', default=None, help='optional profession name(s) or alias(es), e.g. ds ml')
    _add_country_arg(p_roi)
    p_roi.add_argument('--skills', default=None, help='comma-separated skills (defaults to signed-in profile or config.toml)')
    p_roi.add_argument('--place', default=None, help='filter by place: country | remote')
    p_roi.add_argument('--city', default=None, help='filter by city (e.g. astana, almaty, moscow)')
    p_roi.add_argument('--format', dest='work_format', choices=WORK_FORMATS, default=None, help='work format: office | hybrid | remote')
    p_roi.add_argument('--eligibility', choices=ELIGIBILITY_VALUES, default=None, help='eligibility: kz | kz_listed | ru | ru_listed | worldwide')
    p_roi.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='seniority level')
    p_roi.add_argument('--limit', type=int, default=DEFAULT_ROI_LIMIT, help=f'max postings to scan (1-{MAX_VACANCIES_LIMIT})')
    p_roi.add_argument('--top', type=int, default=DEFAULT_ROI_TOP, help='number of skills to show (1-30)')
    p_roi.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_roi.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_roi.add_argument('--json', action='store_true', dest='as_json')

    p_cities = sub.add_parser('cities', help='compare cities and remote buckets (open count, office/hybrid/remote, salary, top skills)')
    p_cities.add_argument('profession', nargs='*', default=None, help='optional profession name(s) or alias(es), e.g. ds ml')
    _add_country_arg(p_cities)
    p_cities.add_argument('--level', choices=VACANCY_LEVELS, default=None, help='seniority level')
    p_cities.add_argument('--source', choices=VACANCY_SOURCES, default=None, help='filter by source: hh | freehire | himalayas | remoteok')
    p_cities.add_argument('--limit', type=int, default=DEFAULT_CITIES_LIMIT, help=f'max postings to sample (1-{MAX_VACANCIES_LIMIT})')
    p_cities.add_argument('--top', type=int, default=DEFAULT_CITIES_TOP, help='number of locations to show (1-30)')
    p_cities.add_argument('--csv', action='store_true', dest='as_csv', help='output RFC 4180 CSV to stdout')
    p_cities.add_argument('--md', action='store_true', dest='as_md', help='output Markdown table to stdout')
    p_cities.add_argument('--json', action='store_true', dest='as_json')

    p_cmds = sub.add_parser('commands', aliases=['cmds', 'help'], help='list all available commands and flags, or inspect one command in detail')
    p_cmds.add_argument('target', nargs='?', default=None, help='optional command name or alias (e.g. vacancies, search, apps)')
    p_cmds.add_argument('--all', action='store_true', dest='show_all', help='show every flag in the overview table')
    p_cmds.add_argument('--json', action='store_true', dest='as_json')

    return parser


def _aliases_for(canonical: str) -> str:
    found = [alias for alias, target in ALIASES.items() if target == canonical and alias.isascii() and len(alias) <= 10]
    return ', '.join(found[:3])


def _print_vacancies_csv(
    items: list[dict[str, Any]],
    fits: list[VacancyFit] | None = None,
    applied_map: dict[str, str] | None = None,
) -> None:
    sys.stdout.write(format_vacancies_csv(items, fits=fits, applied_map=applied_map))


def _resolve_explicit_export_fmt(args: argparse.Namespace) -> str | None:
    if getattr(args, 'as_csv', False):
        return 'csv'
    if getattr(args, 'as_json', False):
        return 'json'
    if getattr(args, 'as_md', False):
        return 'md'
    return None


async def _load_applied_map(client: CareerFlowClient) -> dict[str, str]:
    if not client.is_authenticated:
        return {}
    with contextlib.suppress(ApiError):
        data = await client.list_applications(fresh=False)
        return build_applied_map(list(data.get('items') or []))
    return {}


def _apply_post_filters_and_sort(
    raw_items: list[dict[str, Any]],
    *,
    user_skills: list[str],
    sort_mode: str,
    since: str | None,
    missing_max: int | None,
    hide_applied: bool,
    applied_map: dict[str, str],
    eligibility: str | None = None,
    min_salary: str | None = None,
    exclude: str | None = None,
    country: str = 'kz',
    dedupe: bool = False,
) -> tuple[list[dict[str, Any]], list[VacancyFit] | None]:
    items = filter_since(raw_items, parse_since(since)) if since else list(raw_items)
    if eligibility:
        items = filter_by_eligibility(items, eligibility)
    if min_salary:
        items = filter_min_salary(items, parse_min_salary(min_salary, default_country=country))
    if exclude:
        items = filter_exclude(items, parse_exclude_terms(exclude))
    if hide_applied and applied_map:
        items = [item for item in items if not applied_status_for(item, applied_map)]
    if dedupe:
        items, _ = dedupe_vacancies(items, country=country)
    if user_skills:
        paired = apply_fit_and_filter(
            items,
            user_skills,
            sort_by_fit=(sort_mode == 'fit'),
            missing_max=missing_max,
        )
        if sort_mode == 'salary':
            paired.sort(key=lambda pair: salary_sort_key(pair[0]), reverse=True)
        return [p[0] for p in paired], [p[1] for p in paired]
    if sort_mode == 'salary':
        items.sort(key=salary_sort_key, reverse=True)
    return items, None


def _fit_style(fit: VacancyFit) -> str:
    if fit.total == 0:
        return TEXT_MUTED
    if len(fit.missing) <= 1:
        return f'bold {GREEN}'
    if fit.matched > 0:
        return AMBER
    return TEXT_MUTED


def _format_search_filters(spec: dict[str, Any], lang: str) -> str:
    parts: list[str] = []
    spec_country = normalize_country(spec.get('country') or 'kz')
    if spec_country != 'kz':
        parts.append(country_short(spec_country, lang))
    if spec.get('profession'):
        parts.append(format_professions(spec['profession'], lang))
    if spec.get('query'):
        parts.append(f'q="{spec["query"]}"')
    if spec.get('place'):
        parts.append(country_short(spec_country, lang) if spec['place'] == 'country' else str(spec['place']))
    if spec.get('city'):
        parts.append(city_label(str(spec['city']), lang))
    if spec.get('work_format'):
        parts.append(format_work_format(str(spec['work_format']), lang))
    if spec.get('eligibility'):
        parts.append(format_vacancy_eligibility({'eligibility': spec['eligibility']}, lang))
    if spec.get('level'):
        parts.append(str(spec['level']))
    if spec.get('source'):
        parts.append(source_name(str(spec['source']), country=spec_country))
    if spec.get('salary_only'):
        parts.append('salary')
    if spec.get('min_salary'):
        parts.append(f'min>={spec["min_salary"]}')
    if spec.get('exclude'):
        parts.append(f'exclude="{spec["exclude"]}"')
    if spec.get('since'):
        parts.append(f'since={spec["since"]}')
    if spec.get('sort') and spec['sort'] != 'date':
        parts.append(f'sort={spec["sort"]}')
    elif spec.get('fit'):
        parts.append('fit')
    if spec.get('missing_max') is not None:
        parts.append(f'missing<={spec["missing_max"]}')
    if spec.get('hide_applied'):
        parts.append('hide-applied')
    if spec.get('dedupe'):
        parts.append('dedupe')
    if spec.get('limit') and spec['limit'] != 15:
        parts.append(f'limit={spec["limit"]}')
    return ' · '.join(parts) or '(all)'


async def _fetch_for_search_spec(
    client: CareerFlowClient,
    cfg: UserConfig,
    spec: dict[str, Any],
    *,
    fresh: bool = True,
    applied_map: dict[str, str] | None = None,
    seen: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int, list[VacancyFit] | None]:
    from careerflow_cli.search_run import fetch_saved_search

    user_skills = await resolve_user_skills(spec.get('skills'), client, cfg)
    found = await fetch_saved_search(
        client, spec, user_skills=user_skills, seen=seen, applied_map=applied_map, fresh=fresh,
    )
    return found.items, found.total, found.fits


def _print_export_summary(
    console: Console,
    path: Path,
    *,
    added: int,
    skipped: int,
    total: int,
    append: bool,
    lang: str,
) -> None:
    cli = tr_cli(lang)
    if append:
        msg = cli['export_appended'].format(added=added, skipped=skipped, total=total, path=path)
    else:
        msg = cli['export_written'].format(added=added, path=path)
    console.print(f'[bold #16A34A]{msg}[/]')


async def run_new_searches(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    poll_sleep: Any = asyncio.sleep,
    max_watch_cycles: int | None = None,
) -> int:
    cli = tr_cli(lang)
    output_raw = getattr(args, 'output', None)
    append_flag = bool(getattr(args, 'append', False))
    if append_flag and not output_raw:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['export_append_needs_output']}")
        return 2
    output_path = Path(output_raw) if output_raw else None
    export_fmt: str | None = None
    if output_path is not None:
        export_fmt = infer_export_format(output_path, explicit=_resolve_explicit_export_fmt(args))

    all_searches = load_searches()
    if args.name:
        if args.name not in all_searches:
            console.print(f"[bold #EF4444]{cli['error']}:[/] " + cli['search_not_found'].format(name=args.name))
            return 2
        targets = [(args.name, all_searches[args.name])]
    else:
        if not all_searches:
            console.print(f"[{TEXT_MUTED}]{cli['search_empty']}[/]")
            return 0
        targets = list(all_searches.items())

    applied_map = await _load_applied_map(client)

    async def check_once() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[VacancyFit] | None]:
        """Run all target searches once; returns (per_search_reports, all_new_items, all_new_fits)."""
        reports: list[dict[str, Any]] = []
        all_new: list[dict[str, Any]] = []
        all_fits_parts: list[list[VacancyFit] | None] = []
        for s_name, spec in targets:
            seen = set(load_seen(s_name))
            items, total, fits = await _fetch_for_search_spec(
                client, cfg, spec, fresh=True, applied_map=applied_map, seen=seen,
            )
            new_items: list[dict[str, Any]] = []
            new_fits: list[VacancyFit] | None = [] if fits is not None else None
            fetched_ids: list[str] = []
            for idx, item in enumerate(items):
                vid = vacancy_id(item)
                fetched_ids.append(vid)
                if vid and vid not in seen:
                    new_items.append(item)
                    if new_fits is not None and fits is not None:
                        new_fits.append(fits[idx])
            update_seen(s_name, fetched_ids)
            all_new.extend(new_items)
            if new_items:
                all_fits_parts.append(new_fits)
            reports.append({'name': s_name, 'total': total, 'items': new_items, 'fits': new_fits})
        if all_new:
            save_last_vacancies(all_new)
        merged_fits: list[VacancyFit] | None = None
        if all_fits_parts and all(part is not None for part in all_fits_parts):
            merged_fits = [f for part in all_fits_parts if part is not None for f in part]
        return reports, all_new, merged_fits

    def notify_reports(reports: list[dict[str, Any]]) -> None:
        if not getattr(args, 'notify', False):
            return
        for rep in reports:
            new_items = rep['items']
            if not new_items:
                continue
            title = cli['new_notify_title'].format(count=len(new_items), name=rep['name'])
            preview = ', '.join(str(i.get('title') or '') for i in new_items[:2])
            if len(new_items) > 2:
                preview += f' (+{len(new_items) - 2})'
            send_notification(title, preview)

    reports, all_new, all_new_fits = await check_once()
    notify_reports(reports)

    if output_path is not None:
        added, skipped, total_rows = export_vacancies_to_file(
            output_path,
            all_new,
            fits=all_new_fits,
            fmt=export_fmt,
            append=append_flag,
            applied_map=applied_map,
            lang=lang,
        )
        _print_export_summary(
            console,
            output_path,
            added=added,
            skipped=skipped,
            total=total_rows,
            append=append_flag,
            lang=lang,
        )
        return 0

    if args.as_json:
        out_json = [
            {
                'name': rep['name'],
                'new_count': len(rep['items']),
                'items': (
                    [
                        {**item, 'fit': {'matched': f.matched, 'total': f.total, 'missing': list(f.missing)}}
                        for item, f in zip(rep['items'], rep['fits'], strict=True)
                    ]
                    if rep['fits'] is not None
                    else rep['items']
                ),
            }
            for rep in reports
        ]
        print(json.dumps(out_json[0] if args.name else out_json, ensure_ascii=False, indent=2))
        return 0

    if args.as_csv:
        _print_vacancies_csv(all_new, fits=all_new_fits, applied_map=applied_map)
        return 0

    if getattr(args, 'as_md', False):
        sys.stdout.write(format_vacancies_markdown(all_new, fits=all_new_fits, applied_map=applied_map, lang=lang))
        return 0

    def render_reports(rep_list: list[dict[str, Any]], *, quiet_empty: bool = False) -> None:
        offset = 0
        for rep in rep_list:
            new_items = rep['items']
            if not new_items:
                if not quiet_empty:
                    console.print(f"[{TEXT_MUTED}]{cli['new_none'].format(name=rep['name'])}[/]")
                continue
            console.print(f"[bold #16A34A]{cli['new_header'].format(name=rep['name'], count=len(new_items))}[/]")
            _print_vacancies_table(
                console,
                new_items,
                len(new_items),
                show_urls=args.urls,
                lang=lang,
                fits=rep['fits'],
                applied_map=applied_map,
                start_index=offset + 1,
            )
            offset += len(new_items)

    render_reports(reports)

    watch_sec = int(getattr(args, 'watch', 0) or 0)
    if watch_sec > 0:
        if watch_sec < MIN_WATCH_SECONDS:
            console.print(f"[{TEXT_MUTED}]{cli['watch_min_hint'].format(sec=MIN_WATCH_SECONDS)}[/]")
            watch_sec = MIN_WATCH_SECONDS
        console.print(f"[{TEXT_MUTED}]{cli['new_watching'].format(sec=watch_sec)}[/]")
        cycles = 0
        try:
            while max_watch_cycles is None or cycles < max_watch_cycles:
                await poll_sleep(watch_sec)
                cycles += 1
                next_reports, _, _ = await check_once()
                render_reports(next_reports, quiet_empty=True)
                notify_reports(next_reports)
        except KeyboardInterrupt:
            return 0
    return 0


def _print_vacancies_table(
    console: Console,
    items: list[dict[str, Any]],
    total: int,
    show_urls: bool,
    *,
    lang: str = 'en',
    fits: list[VacancyFit] | None = None,
    applied_map: dict[str, str] | None = None,
    start_index: int = 1,
    title: str | None = None,
) -> None:
    cli = tr_cli(lang)
    has_eligibility = any(bool(format_vacancy_eligibility(i, lang)) for i in items)
    tbl = Table(
        title=title or f'Open vacancies ({fmt_count(total)} total)',
        border_style='#27272A',
        header_style='bold #A1A1AA',
    )
    tbl.add_column('#', justify='right', style=TEXT_MUTED)
    tbl.add_column('Title', max_width=36 if fits is not None else 42)
    tbl.add_column('Company', max_width=18 if fits is not None else 22)
    tbl.add_column(cli['vac_col_level'], style=TEXT_MUTED)
    tbl.add_column('Place')
    if has_eligibility:
        tbl.add_column(cli['vac_col_eligibility'], style=TEXT_MUTED)
    tbl.add_column(cli['vac_col_salary'], justify='right')
    tbl.add_column(cli['vac_col_age'], justify='right', style=TEXT_MUTED)
    if fits is not None:
        tbl.add_column(cli['vac_col_fit'], justify='right')
        tbl.add_column(cli['vac_col_missing'], max_width=24, style=TEXT_MUTED)
    tbl.add_column('Source')
    if show_urls:
        tbl.add_column('URL', overflow='fold', style=TEXT_MUTED)
    for idx, item in enumerate(items):
        place = format_vacancy_place(item, lang=lang)
        level_str = format_vacancy_level(item)
        salary_str = format_vacancy_salary(item)
        age_str = format_vacancy_age(item.get('published_at'), lang)
        title_str = str(item.get('title') or '')
        url = str(item.get('url') or '')
        title_cell = Text(title_str, style=f'link {url}') if (url and not show_urls) else Text(title_str)
        app_status = applied_status_for(item, applied_map)
        if app_status:
            badge_style = STATUS_STYLES.get(app_status, TEXT_MUTED)
            title_cell.append(f' [{fmt_app_status(app_status, lang)}]', style=f'bold {badge_style}')
        salary_cell = Text(salary_str, style=GREEN if salary_str != '—' else TEXT_MUTED)
        row: list[Any] = [
            str(idx + start_index),
            title_cell,
            Text(str(item.get('company') or '—')),
            level_str,
            place,
        ]
        if has_eligibility:
            row.append(format_vacancy_eligibility(item, lang) or '—')
        row.extend([salary_cell, age_str])
        if fits is not None:
            fit = fits[idx]
            missing_str = ', '.join(skill_label(s) for s in fit.missing[:4])
            if len(fit.missing) > 4:
                missing_str += f' +{len(fit.missing) - 4}'
            row.append(Text(fit.label, style=_fit_style(fit)))
            row.append(missing_str or '—')
        src_label = source_name(item.get('source'), url=url, country=item.get('location_country'))
        also_on = item.get('also_on')
        if isinstance(also_on, list) and also_on:
            src_label = ' + '.join([src_label, *(str(s) for s in also_on if str(s))])
        row.append(src_label)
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


MAX_OPEN_AT_ONCE = 10


def _parse_open_indices(
    raw_targets: list[str],
    total: int,
    *,
    lang: str,
    max_open: int = MAX_OPEN_AT_ONCE,
) -> list[int]:
    """Parse 1-based vacancy numbers and inclusive ranges (e.g. ['1', '3-5', '2,4'])."""
    cli = tr_cli(lang)
    seen: set[int] = set()
    indices: list[int] = []
    tokens = [part.strip() for raw in raw_targets for part in raw.split(',') if part.strip()]
    if not tokens:
        raise ValueError(cli['open_invalid_target'].format(token=''))
    for token in tokens:
        if '-' in token and not token.startswith('-'):
            parts = token.split('-', 1)
            if not (parts[0].isdigit() and parts[1].isdigit()):
                raise ValueError(cli['open_invalid_target'].format(token=token))
            start, end = int(parts[0]), int(parts[1])
            if start < 1 or end < start:
                raise ValueError(cli['open_invalid_target'].format(token=token))
            expanded = list(range(start, end + 1))
        elif token.isdigit():
            expanded = [int(token)]
        else:
            raise ValueError(cli['open_invalid_target'].format(token=token))
        for idx in expanded:
            if idx < 1 or idx > total:
                raise ValueError(cli['open_out_of_range'].format(index=idx, total=total))
            if idx not in seen:
                seen.add(idx)
                indices.append(idx)
                if len(indices) > max_open:
                    raise ValueError(cli['open_too_many'].format(count=len(indices), max_open=max_open))
    return indices


def _run_seen_command(args: argparse.Namespace, console: Console) -> int:
    action = getattr(args, 'seen_action', None) or 'list'
    try:
        if action == 'list':
            summary = list_seen_summary(bucket=getattr(args, 'bucket', None), limit=int(getattr(args, 'limit', 50)))
            if getattr(args, 'as_json', False):
                print(json.dumps(summary, ensure_ascii=False, indent=2))
                return 0
            if 'bucket' in summary:
                bname = summary['bucket']
                count = summary['count']
                console.print(f'[bold #FAFAFA]Seen bucket "{bname}"[/] ({count})')
                for entry in summary['items']:
                    day = entry.get('seen_at') or ''
                    console.print(f'  {entry["key"]}  [{TEXT_MUTED}]{day}[/]')
                return 0
            buckets = summary.get('buckets') or {}
            if not buckets:
                console.print(f'[{TEXT_MUTED}]No seen vacancies recorded yet.[/]')
                return 0
            tbl = Table(title=f'Seen vacancies ({summary["total"]} total)', border_style='#27272A', header_style='bold #A1A1AA')
            tbl.add_column('Bucket')
            tbl.add_column('Count', justify='right')
            tbl.add_column('Last seen', style=TEXT_MUTED)
            for bname, info in buckets.items():
                tbl.add_row(bname, str(info['count']), str(info.get('last_seen_at') or '—'))
            console.print(tbl)
            return 0

        if action == 'mark':
            bucket = normalize_bucket(getattr(args, 'bucket', None))
            added, total = store_mark_seen(list(args.urls), bucket=bucket)
            if getattr(args, 'as_json', False):
                print(json.dumps({'action': 'mark', 'bucket': bucket, 'added': added, 'total_in_bucket': total}, indent=2))
                return 0
            console.print(f'[bold #16A34A]Marked[/] {added} vacancy URL(s) in "{bucket}" ({total} total).')
            return 0

        if action in {'rm', 'unmark'}:
            bucket = normalize_bucket(getattr(args, 'bucket', None))
            removed, remaining = unmark_seen(list(args.urls), bucket=bucket)
            if getattr(args, 'as_json', False):
                print(json.dumps({'action': 'unmark', 'bucket': bucket, 'removed': removed, 'total_in_bucket': remaining}, indent=2))
                return 0
            console.print(f'[bold #16A34A]Removed[/] {removed} vacancy URL(s) from "{bucket}" ({remaining} remaining).')
            return 0

        if action == 'clear':
            cleared = clear_seen(bucket=getattr(args, 'bucket', None))
            total_cleared = sum(cleared.values())
            if getattr(args, 'as_json', False):
                print(json.dumps({'action': 'clear', 'cleared': cleared, 'total_cleared': total_cleared}, indent=2))
                return 0
            if not total_cleared:
                console.print(f'[{TEXT_MUTED}]Nothing to clear.[/]')
            else:
                parts = ', '.join(f'{k}: {v}' for k, v in cleared.items())
                console.print(f'[bold #16A34A]Cleared[/] {total_cleared} seen entries ({parts}).')
            return 0
    except ValueError as error:
        console.print(f'[bold #EF4444]Error:[/] {error}')
        return 2
    return 0


def _run_last_command(args: argparse.Namespace, console: Console, lang: str) -> int:
    cli = tr_cli(lang)
    cached = load_last_vacancies()
    if not cached:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['open_empty_cache']}")
        return 2
    if args.as_json:
        print(json.dumps({'total': len(cached), 'items': cached}, ensure_ascii=False, indent=2))
        return 0
    if args.as_csv:
        _print_vacancies_csv(cached)
        return 0
    if args.as_md:
        sys.stdout.write(format_vacancies_markdown(cached, lang=lang))
        return 0
    _print_vacancies_table(
        console,
        cached,
        len(cached),
        show_urls=bool(args.urls),
        lang=lang,
        title=cli['last_title'].format(count=len(cached)),
    )
    return 0


def _run_show_command(args: argparse.Namespace, console: Console, cfg: UserConfig, lang: str) -> int:
    cli = tr_cli(lang)
    cached = load_last_vacancies()
    if not cached:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['open_empty_cache']}")
        return 2
    idx = int(args.index)
    if idx < 1 or idx > len(cached):
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] "
            + cli['open_out_of_range'].format(index=idx, total=len(cached))
        )
        return 2
    item = cached[idx - 1]
    user_skills = parse_skills_csv(args.skills) if args.skills else list(cfg.skills)
    fit = compute_fit(item.get('skills'), user_skills) if user_skills else None

    if args.as_json:
        payload: dict[str, Any] = {'index': idx, 'vacancy': item}
        if fit is not None:
            payload['fit'] = {
                'matched': fit.matched,
                'total': fit.total,
                'missing': list(fit.missing),
                'skills_used': user_skills,
            }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    url = str(item.get('url') or '').strip()
    src = source_name(item.get('source'), url=url, country=item.get('location_country'))
    place = format_vacancy_place(item, lang=lang)
    elig = format_vacancy_eligibility(item, lang=lang)
    level = format_vacancy_level(item)
    salary = format_vacancy_salary(item)
    age = format_vacancy_age(item.get('published_at'), lang)
    published = str(item.get('published_at') or '')[:10]

    lines: list[str] = [
        f"[bold #FAFAFA]{markup_escape(str(item.get('title') or '—'))}[/]",
        f"[{TEXT_MUTED}]Company:[/]   {markup_escape(str(item.get('company') or '—'))}",
    ]
    if item.get('profession'):
        lines.append(f"[{TEXT_MUTED}]Role:[/]      {markup_escape(local_profession(str(item['profession']), lang))}")
    meta_place = f'{place} ({elig})' if elig else place
    lines.append(f"[{TEXT_MUTED}]Place:[/]     {markup_escape(meta_place)}")
    if level != '—':
        lines.append(f"[{TEXT_MUTED}]Level:[/]     {markup_escape(level)}")
    sal_color = GREEN if salary != '—' else TEXT_MUTED
    lines.append(f"[{TEXT_MUTED}]Salary:[/]    [{sal_color}]{markup_escape(salary)}[/]")
    if published:
        lines.append(f"[{TEXT_MUTED}]Published:[/] {markup_escape(published)} ({markup_escape(age)})")
    lines.append(f"[{TEXT_MUTED}]Source:[/]    {markup_escape(src or '—')}")

    raw_skills = [str(s).strip() for s in (item.get('skills') or []) if str(s).strip()]
    if raw_skills:
        if fit is not None and user_skills:
            user_norm = {normalize_skill(s) for s in user_skills}
            matched_lbls = [markup_escape(skill_label(s)) for s in raw_skills if normalize_skill(s) in user_norm]
            missing_lbls = [markup_escape(skill_label(s)) for s in fit.missing]
            lines.append(f"[{TEXT_MUTED}]Fit:[/]       [{_fit_style(fit)}]{markup_escape(fit.label)}[/]")
            if matched_lbls:
                lines.append(f"[{GREEN}]Matched:[/]   {', '.join(matched_lbls)}")
            if missing_lbls:
                lines.append(f"[{AMBER}]Missing:[/]   {', '.join(missing_lbls)}")
        else:
            lines.append(
                f"[{TEXT_MUTED}]Skills:[/]    {', '.join(markup_escape(skill_label(s)) for s in raw_skills)}"
            )
    if url:
        safe_url = markup_escape(url)
        lines.append(f"[{TEXT_MUTED}]URL:[/]       [underline #A1A1AA]{safe_url}[/]")

    console.print(Panel('\n'.join(lines), title=f'Vacancy #{idx} of {len(cached)}', border_style='#27272A'))
    return 0


async def _run_subcommand(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    country: str = 'kz',
) -> int:
    if args.command == 'learn':
        base = client.base_url
        console.print(f'[bold #FAFAFA]Interactive browser practice on CareerFlow[/]\n'
                      f'  SQL practice:    [underline #16A34A link={base}/learn]{base}/learn[/]\n'
                      f'  Python practice: [underline #16A34A link={base}/learn/python]{base}/learn/python[/]')
        return 0

    if args.command == 'config':
        cli = tr_cli(lang)
        changed = False
        if args.reset:
            cfg = UserConfig()
            changed = True
        if args.cfg_lang:
            cfg.lang = args.cfg_lang
            changed = True
        if args.cfg_country:
            cfg.country = normalize_country(args.cfg_country)
            changed = True
        if args.cfg_place is not None:
            cfg.default_place = '' if args.cfg_place.lower() == 'all' else (normalize_place(args.cfg_place) or '')
            changed = True
        if args.cfg_skills is not None:
            cfg.skills = parse_skills_csv(args.cfg_skills)
            changed = True
        if args.cfg_sync_skills:
            if not client.is_authenticated:
                console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['cfg_sync_needs_login']}")
                return 2
            synced = await extract_profile_skills(client)
            if not synced:
                console.print(f"[{AMBER}]{cli['cfg_sync_empty']}[/]")
                return 1
            cfg.skills = synced
            changed = True
            if not getattr(args, 'as_json', False):
                console.print(f"[bold {GREEN}]{cli['cfg_synced'].format(count=len(synced))}[/]")
        if args.cfg_add_skills is not None:
            existing_norms = {normalize_skill(s) for s in cfg.skills}
            merged = list(cfg.skills)
            for item_skill in parse_skills_csv(args.cfg_add_skills):
                norm = normalize_skill(item_skill)
                if norm and norm not in existing_norms:
                    existing_norms.add(norm)
                    merged.append(item_skill)
            cfg.skills = merged
            changed = True
        if args.cfg_rm_skills is not None:
            to_remove = {normalize_skill(s) for s in parse_skills_csv(args.cfg_rm_skills)}
            cfg.skills = [s for s in cfg.skills if normalize_skill(s) not in to_remove]
            changed = True
        if args.cfg_api_url is not None:
            cfg.api_url = args.cfg_api_url.strip()
            changed = True
        saved_path = save_config(cfg) if changed else config_path()
        if getattr(args, 'as_json', False):
            print(json.dumps({
                'path': str(saved_path),
                'lang': cfg.lang,
                'country': cfg.country,
                'default_place': cfg.default_place or 'all',
                'api_url': cfg.api_url or DEFAULT_API_URL,
                'skills': cfg.skills,
            }, ensure_ascii=False, indent=2))
            return 0
        if changed:
            console.print(f'Saved config to {saved_path}')
        else:
            console.print(f'Config file: {saved_path}')
        console.print(f'  lang          = {cfg.lang}')
        console.print(f'  country       = {cfg.country}')
        console.print(f'  default_place = {cfg.default_place or "(all)"}')
        console.print(f'  api_url       = {cfg.api_url or DEFAULT_API_URL}')
        console.print(f'  skills        = {", ".join(cfg.skills) or "(none)"}')
        return 0

    if args.command == 'compare':
        return await run_compare(args, console, client, cfg, lang, country=country)

    if args.command == 'compare-cities':
        from careerflow_cli.compare_cities import run_compare_cities

        return await run_compare_cities(args, console, client, cfg, lang, country=getattr(args, 'country', None))

    if args.command == 'skills':
        return await run_skills(args, console, client, cfg, lang, country=country)

    if args.command == 'trend':
        from careerflow_cli.trends import run_trend

        return await run_trend(args, console, client, cfg, lang, country=country)

    if args.command == 'rising':
        from careerflow_cli.trends import run_rising

        return await run_rising(args, console, client, cfg, lang, country=country)

    if args.command == 'salaries':
        return await run_salaries(args, console, client, lang, cfg=cfg, country=country)

    if args.command == 'salary-trend':
        from careerflow_cli.analytics_history import run_salary_trend

        return await run_salary_trend(args, console, client, cfg, lang)

    if args.command == 'breakdown':
        from careerflow_cli.analytics_history import run_breakdown

        return await run_breakdown(args, console, client, cfg, lang)

    if args.command == 'velocity':
        from careerflow_cli.analytics_history import run_velocity

        return await run_velocity(args, console, client, cfg, lang)

    if args.command == 'companies':
        if getattr(args, 'weekly', False):
            from careerflow_cli.analytics_history import run_companies_weekly

            return await run_companies_weekly(args, console, client, cfg, lang)
        return await run_companies(args, console, client, cfg, lang, country=country)

    if args.command == 'digest':
        return await run_digest(args, console, client, cfg, lang, country=country)

    if args.command == 'me':
        return await run_me(args, console, client, cfg, lang, country=country)

    if args.command == 'doctor':
        return await run_doctor(as_json=bool(args.as_json), console=console, client=client, cfg=cfg, lang=lang, country=country)

    if args.command == 'roi':
        return await run_roi(args, console, client, cfg, lang, country=country)

    if args.command == 'whatif':
        from careerflow_cli.whatif import run_whatif

        return await run_whatif(args, console, client, cfg, lang, country=country)

    if args.command == 'cities':
        return await run_cities(args, console, client, cfg, lang, country=country)

    if args.command == 'report':
        from careerflow_cli.report import run_report

        return await run_report(args, console, client, cfg, lang, country=country)

    if args.command == 'professions':
        history = await client.market_history(days=30, country=country)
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
        cli = tr_cli(lang)
        if all(r['open'] == 0 for r in rows) and country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(country, lang))}[/]")
            return 0
        tbl = Table(
            title=f'Tracked IT professions ({country_name(country, "en")} + remote)',
            border_style='#27272A',
            header_style='bold #A1A1AA',
        )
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
        history = await client.market_history(profession=canonical, days=30, country=country)
        salary = await client.market_salaries(canonical, country=country)
        juniors = await client.market_juniors(country=country)
        j_row = next((p for p in (juniors.get('professions') or []) if p.get('profession') == canonical), None)
        url = f'{client.base_url}/professions/{profession_slug(canonical)}'
        if args.as_json:
            print(json.dumps({'country': country.upper(), 'profession': canonical, 'url': url, 'market': history, 'salary': salary, 'juniors': j_row}, ensure_ascii=False, indent=2))
            return 0
        snap = history.get('snapshot') or {}
        upd = fmt_short_day(history.get('updated'), lang)
        cli = tr_cli(lang)
        c_lbl = country_short(country, lang)
        console.print(
            f"[bold #FAFAFA]{local_profession(canonical, lang)}[/]  ·  "
            f"[bold #16A34A]{fmt_count(snap.get('open', 0))}[/] open "
            f"({c_lbl}: {fmt_count(snap.get('country', 0))}, remote: {fmt_count(snap.get('remote', 0))})"
            + (f' · {upd}' if upd else '')
        )
        if int(snap.get('open', 0)) == 0 and country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(country, lang))}[/]")
            return 0
        src_line = format_sources_breakdown(snap.get('sources'), country=country)
        if src_line:
            console.print(f"[{TEXT_MUTED}]{cli['prof_sources']}: {src_line}[/]")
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
            console.print(Panel(pixel_bars(items, max_value=(limit := share_limit([i[1] for i in items]))), title=f'Top skills · {scale_label(limit)}', border_style='#27272A'))
        console.print(f'Web page: [underline #A1A1AA link={url}]{url}[/]')
        return 0

    if args.command == 'market':
        profession = resolve_profession(args.profession) if args.profession else None
        place = normalize_place(args.place) if args.place else (cfg.default_place or None)
        data = await client.market_history(profession=profession, days=args.days, place=place, level=args.level, country=country)
        salary = await client.market_salaries(profession, country=country) if profession else None
        if args.as_json:
            payload: dict[str, Any] = {**data, **({'salary': salary} if salary is not None else {})}
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        snap = data.get('snapshot') or {}
        cli = tr_cli(lang)
        c_lbl = country_short(country, lang)
        title = (
            f'{local_profession(profession, lang)} ({c_lbl})' if (profession and country != 'kz')
            else (local_profession(profession, lang) if profession else f'IT job market {country_in_label(country, "en")}')
        )
        header = (
            f"[bold #FAFAFA]{title}[/]  ·  "
            f"[bold #16A34A]{fmt_count(snap.get('open', 0))}[/] open "
            f"({c_lbl}: {fmt_count(snap.get('country', 0))}, remote: {fmt_count(snap.get('remote', 0))})"
        )
        if int(snap.get('open', 0)) == 0 and not (data.get('series') or []) and country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(country, lang))}[/]")
            return 0
        console.print(Panel(pixel_line_chart(data.get('series') or [], width=56, height=7, lang=lang), title=header, border_style='#3F3F46'))
        if salary and salary.get('groups'):
            g = salary['groups'][0]
            console.print(
                f"Median salary: [bold #16A34A]{fmt_money(g['median'], g['currency'])}[/] / month "
                f"(p25–p75: {fmt_count(g['p25'])}–{fmt_count(g['p75'])}, n={g['count']})"
            )
        skills = (data.get('skills') or [])[:8]
        if skills:
            items = [(skill_label(s['skill']), float(s['share']), f"{round(float(s['share']) * 100)}%") for s in skills]
            console.print(Panel(pixel_bars(items, max_value=(limit := share_limit([i[1] for i in items]))), title=f'Top skills · {scale_label(limit)}', border_style='#27272A'))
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
        data = await client.market_juniors(experience=args.experience, country=country)
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        cli = tr_cli(lang)
        if int(data.get('open', 0)) == 0 and country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(country, lang))}[/]")
            return 0
        exp = data.get('experience') or {}
        c_lbl = country_short(country, lang)
        hh_lbl = source_name('hh', country=country)
        console.print(
            f"[bold #FAFAFA]IT vacancies for juniors ({c_lbl})[/]  ·  "
            f"[bold #16A34A]{fmt_count(data.get('junior', 0))}[/] of {fmt_count(data.get('open', 0))} open "
            f"({c_lbl}: {fmt_count(data.get('in_country', 0))}, remote: {fmt_count(data.get('remote', 0))}, "
            f"1-3 yrs on {hh_lbl}: {fmt_count(exp.get('one_to_three', 0))})"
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
            console.print(Panel(pixel_bars(items, max_value=(limit := share_limit([i[1] for i in items]))), title=f'Junior skills · {scale_label(limit)}', border_style='#27272A'))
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
        indices = _parse_open_indices(list(args.targets), len(cached), lang=lang)
        selected: list[tuple[int, dict[str, Any], str]] = []
        for idx in indices:
            chosen = cached[idx - 1]
            url = str(chosen.get('url') or '').strip()
            if not url:
                console.print(f"[bold #EF4444]{cli['error']}:[/] " + cli['open_no_url'].format(index=idx))
                return 2
            selected.append((idx, chosen, url))
        if args.print_url:
            for _, _, url in selected:
                print(url)
            return 0
        for idx, chosen, url in selected:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(url)
            console.print(
                f"[bold #16A34A]{cli['open_opened']}[/] [bold #FAFAFA]#{idx}[/] "
                f"{markup_escape(str(chosen.get('title') or ''))} · {markup_escape(str(chosen.get('company') or '—'))}\n"
                f'  [underline #A1A1AA]{markup_escape(url)}[/]'
            )
        return 0

    if args.command == 'search':
        cli = tr_cli(lang)
        action = getattr(args, 'search_action', None) or 'list'
        if action == 'save':
            if args.limit < 1 or args.limit > MAX_VACANCIES_LIMIT:
                console.print(
                    f"[bold #EF4444]{cli['error']}:[/] "
                    + cli['vac_limit_range'].format(max_limit=MAX_VACANCIES_LIMIT)
                )
                return 2
            if args.missing_max is not None and args.missing_max < 0:
                console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_missing_max_negative']}")
                return 2
            if args.since:
                parse_since(args.since)
            if args.min_salary:
                parse_min_salary(args.min_salary, default_country=country)
            eligibility = validate_eligibility_for_country(args.eligibility, country)
            professions = resolve_professions(args.profession)
            profession = profession_value(professions)
            place = normalize_place(args.place) if args.place else None
            sort_mode = args.sort or ('fit' if args.fit else None)
            spec = {
                'country': country,
                'profession': profession,
                'place': place,
                'city': normalize_city(args.city),
                'work_format': args.work_format,
                'eligibility': eligibility,
                'level': args.level,
                'query': args.query.strip()[:100] if args.query and args.query.strip() else None,
                'source': args.source,
                'salary_only': bool(args.salary_only or args.min_salary),
                'min_salary': args.min_salary.strip() if args.min_salary and args.min_salary.strip() else None,
                'exclude': args.exclude.strip() if args.exclude and args.exclude.strip() else None,
                'skills': args.skills,
                'fit': bool(args.fit or sort_mode == 'fit'),
                'sort': sort_mode,
                'since': args.since,
                'missing_max': args.missing_max,
                'hide_applied': bool(args.hide_applied),
                'dedupe': bool(getattr(args, 'dedupe', False)),
                'limit': args.limit,
            }
            saved = save_search(args.name, spec)
            console.print(
                f"[bold #16A34A]{cli['search_saved']}[/] [bold #FAFAFA]{args.name}[/] · "
                f'{_format_search_filters(saved, lang)}'
            )
            return 0
        if action in {'run', 'show'}:
            if args.append and not args.output:
                console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['export_append_needs_output']}")
                return 2
            all_searches = load_searches()
            if args.name not in all_searches:
                console.print(f"[bold #EF4444]{cli['error']}:[/] " + cli['search_not_found'].format(name=args.name))
                return 2
            spec = all_searches[args.name]
            if spec.get('hide_applied') and not client.is_authenticated:
                console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_hide_applied_needs_login']}")
                return 2
            output_path = Path(args.output) if args.output else None
            export_fmt = (
                infer_export_format(output_path, explicit=_resolve_explicit_export_fmt(args))
                if output_path is not None
                else None
            )
            applied_map = await _load_applied_map(client)
            items, total, fits = await _fetch_for_search_spec(
                client,
                cfg,
                spec,
                fresh=False,
                applied_map=applied_map,
            )
            save_last_vacancies(items)
            if output_path is not None:
                added, skipped, total_rows = export_vacancies_to_file(
                    output_path,
                    items,
                    fits=fits,
                    fmt=export_fmt,
                    append=bool(args.append),
                    applied_map=applied_map,
                    lang=lang,
                )
                _print_export_summary(
                    console,
                    output_path,
                    added=added,
                    skipped=skipped,
                    total=total_rows,
                    append=bool(args.append),
                    lang=lang,
                )
                return 0
            if args.as_json:
                payload: dict[str, Any] = {'name': args.name, 'total': total, 'items': items}
                if fits is not None:
                    payload['items'] = [
                        {**item, 'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)}}
                        for item, fit in zip(items, fits, strict=True)
                    ]
                    payload['top_missing'] = [{'skill': name, 'count': cnt} for name, cnt in top_missing_skills(fits)]
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0
            if args.as_csv:
                _print_vacancies_csv(items, fits=fits, applied_map=applied_map)
                return 0
            if args.as_md:
                sys.stdout.write(format_vacancies_markdown(items, fits=fits, applied_map=applied_map, lang=lang))
                return 0
            console.print(
                f"[bold #FAFAFA]{cli['search_run_header'].format(name=args.name)}[/] · "
                f"[{TEXT_MUTED}]{_format_search_filters(spec, lang)}[/]"
            )
            _print_vacancies_table(
                console,
                items,
                total,
                show_urls=bool(args.urls),
                lang=lang,
                fits=fits,
                applied_map=applied_map,
            )
            return 0
        if action == 'sync':
            from careerflow_cli.search_sync import run_search_sync

            return await run_search_sync(args, console, client, lang)
        if action == 'rm':
            account_id = load_searches().get(args.name, {}).get('account_id')
            if account_id and client.is_authenticated:
                await client.delete_account_search(str(account_id))
            if not remove_search(args.name):
                console.print(f"[bold #EF4444]{cli['error']}:[/] " + cli['search_not_found'].format(name=args.name))
                return 2
            console.print(f"[bold #16A34A]{cli['search_removed']}[/] [bold #FAFAFA]{args.name}[/].")
            if account_id and not client.is_authenticated:
                console.print(f"[{TEXT_MUTED}]{cli['search_rm_linked']}[/]")
            return 0
        all_searches = load_searches()
        if getattr(args, 'as_json', False):
            out = {
                name: {**spec, 'seen_count': len(load_seen(name))}
                for name, spec in all_searches.items()
            }
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if not all_searches:
            console.print(f"[{TEXT_MUTED}]{cli['search_empty']}[/]")
            return 0
        tbl = Table(title=cli['search_title'], border_style='#27272A', header_style='bold #A1A1AA')
        tbl.add_column(cli['search_col_name'], style='bold #FAFAFA')
        tbl.add_column(cli['search_col_filters'])
        tbl.add_column(cli['search_col_seen'], justify='right', style=TEXT_MUTED)
        for s_name, spec in all_searches.items():
            tbl.add_row(s_name, _format_search_filters(spec, lang), str(len(load_seen(s_name))))
        console.print(tbl)
        return 0

    if args.command == 'new':
        return await run_new_searches(args, console, client, cfg, lang)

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
        if args.append and not args.output:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['export_append_needs_output']}")
            return 2
        if args.since:
            parse_since(args.since)
        if args.min_salary:
            parse_min_salary(args.min_salary, default_country=country)
        eligibility = validate_eligibility_for_country(args.eligibility, country)
        if args.hide_applied and not client.is_authenticated:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_hide_applied_needs_login']}")
            return 2

        output_path = Path(args.output) if args.output else None
        export_fmt = (
            infer_export_format(output_path, explicit=_resolve_explicit_export_fmt(args))
            if output_path is not None
            else None
        )

        professions = resolve_professions(args.profession)
        profession = profession_value(professions)
        place = normalize_place(args.place) if args.place else (cfg.default_place or None)
        sort_mode = args.sort or ('fit' if args.fit else 'date')

        needs_fit = bool(args.skills or args.fit or sort_mode == 'fit' or args.missing_max is not None)
        user_skills = await resolve_user_skills(args.skills, client, cfg)
        if needs_fit and not user_skills:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_no_skills_for_fit']}")
            return 2

        applied_map = await _load_applied_map(client)
        pub_after = since_to_published_after(args.since) if args.since else None
        min_salary_kzt = parse_min_salary(args.min_salary, default_country=country) if args.min_salary else None
        seen_bucket = normalize_bucket(getattr(args, 'seen_bucket', None))
        exclude_seen = bool(getattr(args, 'exclude_seen', False))
        seen_skipped = 0
        dedupe_flag = bool(getattr(args, 'dedupe', False))
        match_counts: dict[str, int] | None = None
        match_top_missing: list[dict[str, Any]] | None = None
        vac_updated: str | None = None

        local_items: list[dict[str, Any]] = []
        if not getattr(args, 'no_local', False):
            from careerflow_cli.local_sources import filter_local_vacancies, load_local_vacancies

            local_items = filter_local_vacancies(
                load_local_vacancies(),
                professions=professions,
                place=place,
                level=args.level,
                city=args.city,
                work_format=args.work_format,
                eligibility=eligibility,
                q=args.query,
                has_salary=bool(args.salary_only or args.min_salary),
                source=args.source,
                country=country,
            )
        local_only_source = bool(args.source and str(args.source).strip().lower() not in VACANCY_SOURCES)

        used_server_match = False
        if local_only_source:
            raw_items = list(local_items)
            total = len(raw_items)
            if exclude_seen:
                raw_items, seen_skipped = filter_unseen(raw_items, bucket=seen_bucket)
            items, fits = _apply_post_filters_and_sort(
                raw_items,
                user_skills=user_skills,
                sort_mode=sort_mode,
                since=args.since,
                missing_max=args.missing_max,
                hide_applied=bool(args.hide_applied),
                applied_map=applied_map,
                eligibility=eligibility,
                min_salary=args.min_salary,
                exclude=args.exclude,
                country=country,
                dedupe=dedupe_flag,
            )
            items = items[: args.limit]
            if fits is not None:
                fits = fits[: args.limit]
            used_server_match = True
        elif needs_fit and user_skills:
            seen_keys = get_seen_keys(seen_bucket) if exclude_seen else set()
            since_delta = parse_since(args.since) if args.since else None
            exclude_terms = parse_exclude_terms(args.exclude) if args.exclude else []
            server_sort = {'date': 'newest', 'salary': 'salary', 'fit': 'fit'}.get(sort_mode, 'fit')

            def _keep_cli_item(item: dict[str, Any]) -> bool:
                nonlocal seen_skipped
                if since_delta is not None and not filter_since([item], since_delta):
                    return False
                if eligibility and not filter_by_eligibility([item], eligibility):
                    return False
                if min_salary_kzt is not None and not filter_min_salary([item], min_salary_kzt):
                    return False
                if exclude_terms and not filter_exclude([item], exclude_terms):
                    return False
                if args.hide_applied and applied_map and applied_status_for(item, applied_map):
                    return False
                if exclude_seen and seen_keys:
                    key = normalize_seen_key(item)
                    if key and key in seen_keys:
                        seen_skipped += 1
                        return False
                return True

            has_post_filter = bool(
                since_delta is not None
                or eligibility
                or min_salary_kzt is not None
                or exclude_terms
                or (args.hide_applied and applied_map)
                or (exclude_seen and seen_keys)
            )
            try:
                match_data = await client.market_vacancies_match_all(
                    skills=user_skills,
                    profession=profession,
                    place=place,
                    level=args.level,
                    city=normalize_city(args.city),
                    work_format=args.work_format,
                    eligibility=eligibility,
                    published_after=pub_after,
                    q=args.query,
                    exclude=args.exclude,
                    has_salary=True if (args.salary_only or args.min_salary) else None,
                    min_salary=market_min_salary(min_salary_kzt, country),
                    source=args.source,
                    sort=server_sort,
                    missing_max=args.missing_max,
                    country=country,
                    limit=args.limit,
                    max_pages=6,
                    item_filter=_keep_cli_item if has_post_filter else None,
                    fresh=False,
                )
                used_server_match = True
                vac_updated = match_data.get('updated')
                items = list(match_data.get('items') or [])
                if dedupe_flag:
                    items, _ = dedupe_vacancies(items, country=country)
                fits = [fit_from_match_item(item, user_skills) for item in items]
                match_counts = dict(match_data.get('counts') or {})
                raw_top = list(match_data.get('top_missing') or [])
                if raw_top:
                    match_top_missing = [
                        {
                            'skill': skill_label(str(r.get('skill') or '')),
                            'count': int(r.get('count') or 0),
                            'only_missing': int(r.get('only_missing') or 0),
                        }
                        for r in raw_top[:5]
                        if str(r.get('skill') or '').strip()
                    ]
                total = int(match_data.get('total') if match_data.get('total') is not None else len(items))
            except ApiError as error:
                if error.status_code not in {404, 405}:
                    raise

        if not used_server_match:
            data = await client.market_vacancies_all(
                profession=profession,
                place=place,
                level=args.level,
                city=normalize_city(args.city),
                work_format=args.work_format,
                eligibility=eligibility,
                published_after=pub_after,
                q=args.query,
                has_salary=True if (args.salary_only or args.min_salary) else None,
                min_salary=market_min_salary(min_salary_kzt, country),
                exclude=args.exclude,
                source=args.source,
                country=country,
                limit=args.limit,
                fresh=False,
            )
            raw_items = list(data.get('items') or [])
            vac_updated = data.get('updated')
            total = int(data.get('total', 0))
            if exclude_seen:
                raw_items, seen_skipped = filter_unseen(raw_items, bucket=seen_bucket)
            items, fits = _apply_post_filters_and_sort(
                raw_items,
                user_skills=user_skills,
                sort_mode=sort_mode,
                since=args.since,
                missing_max=args.missing_max,
                hide_applied=bool(args.hide_applied),
                applied_map=applied_map,
                eligibility=eligibility,
                min_salary=args.min_salary,
                exclude=args.exclude,
                country=country,
                dedupe=dedupe_flag,
            )
        if local_items and not local_only_source:
            existing_urls = {str(it.get('url') or '').strip() for it in items if it.get('url')}
            extra_local = [it for it in local_items if str(it.get('url') or '').strip() not in existing_urls]
            if exclude_seen and extra_local:
                extra_local, extra_seen = filter_unseen(extra_local, bucket=seen_bucket)
                seen_skipped += extra_seen
            if extra_local:
                local_filtered, local_fits = _apply_post_filters_and_sort(
                    extra_local,
                    user_skills=user_skills,
                    sort_mode=sort_mode,
                    since=args.since,
                    missing_max=args.missing_max,
                    hide_applied=bool(args.hide_applied),
                    applied_map=applied_map,
                    eligibility=eligibility,
                    min_salary=args.min_salary,
                    exclude=args.exclude,
                    country=country,
                    dedupe=dedupe_flag,
                )
                if local_filtered:
                    total += len(local_filtered)
                    merged_items = [*local_filtered, *items]
                    merged_fits = (
                        [*local_fits, *fits]
                        if (local_fits is not None and fits is not None)
                        else None
                    )
                    if sort_mode == 'fit' and merged_fits is not None:
                        paired = sorted(
                            zip(merged_items, merged_fits, strict=True),
                            key=lambda pair: (-pair[1].ratio, pair[1].missing_count, -pair[1].matched),
                        )
                        items = [p[0] for p in paired[: args.limit]]
                        fits = [p[1] for p in paired[: args.limit]]
                    elif sort_mode == 'salary':
                        paired_s = list(zip(merged_items, merged_fits or [None] * len(merged_items), strict=True))
                        paired_s.sort(key=lambda pair: salary_sort_key(pair[0]), reverse=True)
                        items = [p[0] for p in paired_s[: args.limit]]
                        fits = [p[1] for p in paired_s[: args.limit]] if merged_fits is not None else None
                    else:
                        paired_d = list(zip(merged_items, merged_fits or [None] * len(merged_items), strict=True))
                        paired_d.sort(key=lambda pair: str(pair[0].get('published_at') or ''), reverse=True)
                        items = [p[0] for p in paired_d[: args.limit]]
                        fits = [p[1] for p in paired_d[: args.limit]] if merged_fits is not None else None
        if getattr(args, 'mark_seen', False) and items:
            store_mark_seen(items, bucket=seen_bucket)
        save_last_vacancies(items)

        if output_path is not None:
            added, skipped, total_rows = export_vacancies_to_file(
                output_path,
                items,
                fits=fits,
                fmt=export_fmt,
                append=bool(args.append),
                applied_map=applied_map,
                lang=lang,
            )
            _print_export_summary(
                console,
                output_path,
                added=added,
                skipped=skipped,
                total=total_rows,
                append=bool(args.append),
                lang=lang,
            )
            return 0

        if args.as_json:
            payload: dict[str, Any] = {'updated': vac_updated, 'country': country.upper(), 'total': total, 'items': items}
            if match_counts is not None:
                payload['counts'] = match_counts
            if exclude_seen:
                payload['seen_skipped'] = seen_skipped
                payload['seen_bucket'] = seen_bucket
            if fits is not None:
                payload['skills_used'] = user_skills
                payload['items'] = [
                    {**item, 'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)}}
                    for item, fit in zip(items, fits, strict=True)
                ]
                payload['top_missing'] = (
                    match_top_missing
                    if match_top_missing is not None
                    else [{'skill': name, 'count': cnt} for name, cnt in top_missing_skills(fits)]
                )
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        if args.as_csv:
            _print_vacancies_csv(items, fits=fits, applied_map=applied_map)
            return 0
        if args.as_md:
            sys.stdout.write(format_vacancies_markdown(items, fits=fits, applied_map=applied_map, lang=lang))
            return 0
        if not items and total == 0 and country != 'kz':
            console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(country, lang))}[/]")
            return 0
        _print_vacancies_table(
            console,
            items,
            total,
            show_urls=args.urls,
            lang=lang,
            fits=fits,
            applied_map=applied_map,
        )
        return 0

    if args.command == 'login':
        return await run_login(args, console, client)

    if args.command == 'logout':
        return await run_logout(console, client)

    if args.command == 'whoami':
        return await run_whoami(args, console, client, lang, cfg=cfg, country=country)

    if args.command in {'applications', 'apps'}:
        action = getattr(args, 'apps_action', None)
        if action == 'stats':
            return await run_applications_stats(args, console, client, lang)
        if action == 'export':
            return await run_applications_export(args, console, client, lang)
        return await run_applications(args, console, client, lang)

    if args.command == 'apply':
        return await run_apply(args, console, client, lang)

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
        cli = tr_cli(lang)
        unknown = [str(name) for name in data.get('unrecognized_skills') or []]
        ranked = sorted((data.get('final_scores') or {}).items(), key=lambda kv: -float(kv[1]))[:8]
        items = [(local_profession(name, lang), float(score), f'{round(float(score) * 100)}%') for name, score in ranked]
        console.print(Panel(pixel_bars(items, label_width=24, accent=GREEN, max_value=1.0), title='Profession match', border_style='#27272A'))
        if unknown:
            console.print(f"[{AMBER}]{markup_escape(cli['match_unrecognized'].format(names=', '.join(unknown)))}[/]")
        if unknown and len(unknown) >= len(skills):
            console.print(cli['match_none_recognized'])
            return 0
        top_prof = data.get('top_profession')
        gap = ((data.get('roadmaps_by_profession') or {}).get(top_prof) or {}).get('gap') or {}
        missing = [skill_label(s) for grp in gap.values() for s in (grp or [])]
        if missing:
            console.print(f"[{AMBER}]Top gap for {local_profession(str(top_prof), lang)}:[/] {', '.join(missing[:10])}")
        return 0

    return 0


_NO_SPINNER_COMMANDS = frozenset({'login', 'config', 'init', 'open', 'show', 'last', 'learn', 'search', 'completion'})


class _SpinnerTracker:
    """Ref-counted stderr Rich spinner shown only while live HTTP calls are in flight."""

    def __init__(self, console: Console, message: str) -> None:
        self._console = console
        self._message = message
        self._active = 0
        self._status: Any = None
        self._told = 0

    @contextlib.contextmanager
    def busy(self) -> Iterator[None]:
        self._active += 1
        if self._active == 1:
            self._status = self._console.status(self._message, spinner='dots')
            self._status.start()
        try:
            yield
        finally:
            self._active -= 1
            if self._active == 0 and self._status is not None:
                self._status.stop()
                self._status = None


    def slow(self, text: str, attempt: int, attempts: int) -> None:
        """Say once per attempt that the server is slow: in the spinner, or as a line where there is none."""
        if attempt <= self._told:  # several requests run at once
            return
        self._told = attempt
        message = text.format(attempt=attempt, attempts=attempts)
        if self._status is not None:
            self._status.update(message)
        else:
            self._console.print(message, highlight=False)


def _should_use_spinner(args: argparse.Namespace) -> bool:
    if not sys.stderr.isatty():
        return False
    if args.command == 'search' and getattr(args, 'search_action', None) in {'run', 'show'}:
        pass
    elif args.command in _NO_SPINNER_COMMANDS:
        return False
    return not (
        getattr(args, 'as_json', False)
        or getattr(args, 'as_csv', False)
        or getattr(args, 'as_md', False)
        or getattr(args, 'as_html', False)
    )


def _build_relaunch_argv(args: argparse.Namespace) -> list[str]:
    relaunch: list[str] = []
    if args.api_url:
        relaunch.extend(['--api-url', args.api_url])
    if args.lang:
        relaunch.extend(['--lang', args.lang])
    if getattr(args, 'country', None):
        relaunch.extend(['--country', str(args.country)])
    if getattr(args, 'timeout', None):
        relaunch.extend(['--timeout', str(args.timeout)])
    if args.no_splash:
        relaunch.append('--no-splash')
    if args.no_color:
        relaunch.append('--no-color')
    return relaunch


def main(argv: list[str] | None = None, *, client: CareerFlowClient | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config()
    lang = args.lang or cfg.lang
    country = normalize_country(getattr(args, 'country', None) or cfg.country)
    api_url = args.api_url or cfg.api_url or None
    no_color = bool(args.no_color or os.environ.get('NO_COLOR'))

    if args.command is None:
        token = get_token(api_url) if client is None else None
        if no_color:
            os.environ['NO_COLOR'] = '1'
        relaunch_argv = _build_relaunch_argv(args)
        console = Console(no_color=no_color)
        skip_tui_update_check = False
        if client is None and not update_check_disabled():
            latest = asyncio.run(check_for_update(timeout=STARTUP_CHECK_TIMEOUT, respect_skipped=True))
            if latest:
                method = detect_install_method()
                if method.kind != 'editable':
                    choice = prompt_startup_update(latest, console=console, lang=lang, method=method)
                    if choice == 'update':
                        rc = run_upgrade(method, latest=latest, console=console, lang=lang)
                        if rc == 0:
                            return relaunch_careerflow(relaunch_argv, console=console, lang=lang)
                        return rc
                    skip_tui_update_check = True
        from careerflow_cli.app import CareerFlowApp

        app = CareerFlowApp(
            client=client,
            api_url=api_url,
            token=token,
            show_splash=not args.no_splash,
            lang=lang,
            country=country,
            config=cfg,
            skip_update_check=skip_tui_update_check,
        )
        result = app.run()
        if isinstance(result, tuple) and len(result) == 2 and result[0] == 'update':
            latest_from_tui = str(result[1])
            rc = run_upgrade(detect_install_method(), latest=latest_from_tui, console=console, lang=lang)
            if rc == 0:
                return relaunch_careerflow(relaunch_argv, console=console, lang=lang)
            return rc
        return 0

    if args.command == 'completion':
        sys.stdout.write(generate_completion(args.shell))
        return 0

    if args.command in {'commands', 'cmds', 'help'}:
        console = Console(no_color=no_color)
        return run_commands_help(
            parser,
            target=args.target,
            show_all=bool(args.show_all),
            as_json=bool(args.as_json),
            console=console,
            lang=lang,
        )

    if args.command == 'last':
        return _run_last_command(args, Console(no_color=no_color), lang)

    if args.command == 'show':
        return _run_show_command(args, Console(no_color=no_color), cfg, lang)

    if args.command == 'seen':
        return _run_seen_command(args, Console(no_color=no_color))

    if args.command == 'mcp':
        mcp_action = getattr(args, 'mcp_action', None)
        if mcp_action in {'install', 'uninstall'}:
            return run_mcp_install_cli(
                action=mcp_action,
                client=args.client,
                path=args.path,
                project=bool(args.project),
                mode=getattr(args, 'mode', 'auto'),
                api_url=api_url,
                dry_run=bool(args.dry_run),
                as_json=bool(args.as_json),
                console=Console(no_color=no_color),
            )
        return run_mcp_stdio(api_url=api_url)

    if args.command == 'init':
        return run_init_wizard(
            console=Console(no_color=no_color),
            cfg=cfg,
            country=getattr(args, 'init_country', None),
            lang=getattr(args, 'init_lang', None),
            place=getattr(args, 'init_place', None),
            skills=getattr(args, 'init_skills', None),
            search_name=getattr(args, 'init_search_name', None),
            profession=getattr(args, 'init_profession', None),
            city=getattr(args, 'init_city', None),
            non_interactive=bool(getattr(args, 'non_interactive', False)),
            as_json=bool(getattr(args, 'as_json', False)),
        )

    if args.command in {'update', 'upgrade'}:
        console = Console(no_color=no_color)
        return asyncio.run(
            run_update_command(
                check_only=bool(args.check),
                assume_yes=bool(args.assume_yes),
                as_json=bool(args.as_json),
                console=console,
                lang=lang,
            )
        )

    console = Console(no_color=no_color)
    cli = tr_cli(lang)
    _PUBLIC_ONLY_COMMANDS = frozenset({
        'market', 'juniors', 'professions', 'profession', 'compare', 'compare-cities',
        'skills', 'trend', 'rising', 'salaries', 'salary-trend', 'breakdown', 'velocity',
        'companies', 'cities', 'courses', 'learn', 'open', 'report',
    })
    token = (
        get_token(api_url)
        if (client is None and args.command not in _PUBLIC_ONLY_COMMANDS)
        else None
    )
    target_host = urlparse(api_url or DEFAULT_API_URL).netloc or (api_url or DEFAULT_API_URL)
    waiting = _SpinnerTracker(Console(stderr=True, no_color=no_color), cli['spinner_waiting'].format(host=target_host))

    async def runner() -> int:
        update_task: asyncio.Task[str | None] | None = (
            asyncio.create_task(check_for_update()) if not update_check_disabled() else None
        )
        try:
            if client is not None:
                rc = await _run_subcommand(args, console, client, cfg, lang, country=country)
            else:
                async with CareerFlowClient(
                    base_url=api_url,
                    token=token,
                    on_busy=waiting.busy if _should_use_spinner(args) else None,
                    on_slow=functools.partial(waiting.slow, cli['server_slow'].replace('{host}', target_host)),
                    **({'timeout': args.timeout, 'retries': 0} if getattr(args, 'timeout', None) else {}),
                    use_disk_cache=not bool(getattr(args, 'no_cache', False)),
                ) as managed:
                    rc = await _run_subcommand(args, console, managed, cfg, lang, country=country)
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

    try:
        rc = asyncio.run(runner())
        sys.stdout.flush()  # a closed pipe shows up here, not at exit
        return rc
    except BrokenPipeError:  # `careerflow vacancies --json | head -1`: the reader has enough
        with contextlib.suppress(OSError, ValueError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        console.print(f"[{TEXT_MUTED}]{cli['err_cancelled']}[/]")
        return 130
    except (ProfessionNotFoundError, ValueError) as error:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {error}")
        return 2
    except ApiError as error:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {format_api_error(error, lang, default_url=api_url or DEFAULT_API_URL)}")
        return 1
    except Exception as error:
        import httpx

        if isinstance(error, httpx.TimeoutException):
            msg = cli['err_cold_start_timeout'].format(url=api_url or DEFAULT_API_URL)
            console.print(f"[bold #EF4444]{cli['error']}:[/] {msg}")
            return 1
        if isinstance(error, httpx.HTTPError):
            msg = cli['err_unreachable'].format(url=api_url or DEFAULT_API_URL)
            console.print(f"[bold #EF4444]{cli['error']}:[/] {msg}")
            return 1
        raise


if __name__ == '__main__':
    raise SystemExit(main())
