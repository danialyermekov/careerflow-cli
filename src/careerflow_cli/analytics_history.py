"""Historical market analytics: salary trends, market breakdowns, hiring velocity, and weekly top companies."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import BREAKDOWN_DIMENSIONS, VACANCY_LEVELS, CareerFlowClient
from careerflow_cli.charts import GREEN, RED, TEXT_MUTED, fmt_count, pixel_line_chart
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.i18n import country_market_label
from careerflow_cli.professions import PROFESSIONS, ProfessionNotFoundError, local_profession, resolve_profession

MIN_SAMPLE = 5
_MIN_DAYS = 7
_MAX_DAYS = 365
_MIN_WEEKS = 1
_MAX_WEEKS = 52
_MAX_COMPANY_LIMIT = 50


def _resolve_prof(raw: str | None) -> str | None:
    if not raw or not str(raw).strip():
        return None
    try:
        return resolve_profession(str(raw).strip())
    except ProfessionNotFoundError as err:
        raise ValueError(f'Unknown profession "{raw}". Valid professions: {", ".join(PROFESSIONS)}.') from err


def _normalize_choice(raw: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    val = str(raw).strip().lower()
    if val in allowed:
        return val
    raise ValueError(f'Invalid {field} "{raw}". Allowed: {", ".join(allowed)}.')


def _normalize_currency(raw: str | None) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    clean = str(raw).strip().upper()
    if len(clean) != 3 or not clean.isalpha():
        raise ValueError(f'Invalid currency "{raw}". Pass a 3-letter ISO code like KZT, USD, RUB, or EUR.')
    return clean


def _fmt_money(value: int | None, currency: str) -> str:
    if value is None:
        return '—'
    sym = {'USD': '$', 'EUR': '€', 'RUB': '₽'}.get(currency)
    if value >= 1_000_000:
        short = f'{value / 1_000_000:.2f}M'
    elif value >= 10_000:
        short = f'{round(value / 1_000)}k'
    elif value >= 1_000:
        tenths = value / 1_000
        short = f'{int(tenths)}k' if tenths.is_integer() else f'{tenths:.1f}k'
    else:
        short = str(value)
    return f'{sym}{short}' if sym else f'{short} {currency}'


def _scope_with_country(profession: str | None, country: str, lang: str) -> str:
    market_lbl = country_market_label(country, lang)
    if profession:
        return f'{local_profession(profession, lang)} · {market_lbl}'
    return market_lbl


def _fmt_signed_pct(value: float | None) -> str:
    if value is None:
        return '—'
    sign = '+' if value > 0 else ''
    return f'{sign}{value:.1f}%'


def _fmt_signed_int(value: int | None) -> str:
    if value is None:
        return '—'
    sign = '+' if value > 0 else ''
    return f'{sign}{value}'


async def tool_salary_trend(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    level: str | None = None,
    currency: str | None = None,
    days: int = 30,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Daily monthly-salary quantiles (p25/median/p75, min_sample=5) and salary transparency share."""
    canonical = _resolve_prof(profession)
    resolved_level = _normalize_choice(level, VACANCY_LEVELS, 'level')
    resolved_cur = _normalize_currency(currency)
    resolved_country = normalize_country(country)
    clamped_days = max(_MIN_DAYS, min(_MAX_DAYS, int(days)))

    raw = await client.market_salaries_history(
        profession=canonical,
        level=resolved_level,
        currency=resolved_cur,
        days=clamped_days,
        country=resolved_country,
    )
    transparency = list(raw.get('transparency') or [])
    latest_tr = transparency[-1] if transparency else {}
    comparable_days = int(raw.get('comparable_days') or 0)
    insufficient = bool(raw.get('insufficient_history', True)) or comparable_days < clamped_days
    currencies = []
    for item in raw.get('currencies') or []:
        row = dict(item)
        if insufficient:
            row['base_median'] = None
            row['change'] = None
            row['change_pct'] = None
        currencies.append(row)
    return {
        'country': resolved_country.upper(),
        'profession': canonical,
        'level': resolved_level,
        'currency': resolved_cur,
        'days': clamped_days,
        'updated': raw.get('updated'),
        'counted_since': raw.get('counted_since'),
        'compared_from': raw.get('compared_from'),
        'days_counted': int(raw.get('days_counted') or 0),
        'comparable_days': comparable_days,
        'insufficient_history': insufficient,
        'min_sample': int(raw.get('min_sample') or MIN_SAMPLE),
        'period': str(raw.get('period') or 'month'),
        'latest_transparency': {
            'open': int(latest_tr.get('open') or 0),
            'with_salary': int(latest_tr.get('with_salary') or 0),
            'monthly_sample': int(latest_tr.get('monthly_sample') or 0),
            'hourly': int(latest_tr.get('hourly') or 0),
            'with_salary_pct': float(latest_tr.get('with_salary_pct') or 0.0),
        } if latest_tr else None,
        'transparency': transparency,
        'currencies': currencies,
    }


async def tool_market_breakdown_trend(
    client: CareerFlowClient,
    *,
    dimension: str,
    profession: str | None = None,
    days: int = 30,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Daily market composition trend across level, experience, work_format, eligibility, city, or source."""
    resolved_dim = _normalize_choice(dimension, BREAKDOWN_DIMENSIONS, 'dimension')
    if not resolved_dim:
        raise ValueError(f'`dimension` is required. Allowed: {", ".join(BREAKDOWN_DIMENSIONS)}.')
    canonical = _resolve_prof(profession)
    resolved_country = normalize_country(country)
    clamped_days = max(_MIN_DAYS, min(_MAX_DAYS, int(days)))

    raw = await client.market_breakdown_history(
        dimension=resolved_dim,
        profession=canonical,
        days=clamped_days,
        country=resolved_country,
    )
    comparable_days = int(raw.get('comparable_days') or 0)
    insufficient = bool(raw.get('insufficient_history', True)) or comparable_days < clamped_days
    segments = []
    for item in raw.get('segments') or []:
        row = dict(item)
        if insufficient:
            row['base_open'] = None
            row['base_share'] = None
            row['change_open'] = None
            row['change_share'] = None
        segments.append(row)
    return {
        'country': resolved_country.upper(),
        'dimension': resolved_dim,
        'profession': canonical,
        'days': clamped_days,
        'updated': raw.get('updated'),
        'counted_since': raw.get('counted_since'),
        'compared_from': raw.get('compared_from'),
        'days_counted': int(raw.get('days_counted') or 0),
        'comparable_days': comparable_days,
        'insufficient_history': insufficient,
        'min_sample': int(raw.get('min_sample') or MIN_SAMPLE),
        'dates': list(raw.get('dates') or []),
        'totals': list(raw.get('totals') or []),
        'reconstructed': list(raw.get('reconstructed') or []),
        'segments': segments,
    }


async def tool_hiring_velocity(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    days: int = 30,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Daily hiring velocity: open, new, closed vacancies, net flow, median days open, unique companies."""
    canonical = _resolve_prof(profession)
    resolved_country = normalize_country(country)
    clamped_days = max(_MIN_DAYS, min(_MAX_DAYS, int(days)))

    raw = await client.market_metrics_history(
        profession=canonical,
        days=clamped_days,
        country=resolved_country,
    )
    comparable_days = int(raw.get('comparable_days') or 0)
    insufficient = bool(raw.get('insufficient_history', True)) or comparable_days < clamped_days
    summary = dict(raw.get('summary') or {})
    if insufficient and summary:
        summary['change_open'] = None
        summary['change_companies'] = None
    return {
        'country': resolved_country.upper(),
        'profession': canonical,
        'days': clamped_days,
        'updated': raw.get('updated'),
        'counted_since': raw.get('counted_since'),
        'compared_from': raw.get('compared_from'),
        'days_counted': int(raw.get('days_counted') or 0),
        'comparable_days': comparable_days,
        'insufficient_history': insufficient,
        'min_sample': int(raw.get('min_sample') or MIN_SAMPLE),
        'summary': summary,
        'series': list(raw.get('series') or []),
    }


async def tool_top_companies_weekly(
    client: CareerFlowClient,
    *,
    weeks: int = 8,
    limit: int = 15,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Weekly top hiring companies with open vacancy counts, salary transparency, and top professions."""
    resolved_country = normalize_country(country)
    clamped_weeks = max(_MIN_WEEKS, min(_MAX_WEEKS, int(weeks)))
    clamped_limit = max(1, min(_MAX_COMPANY_LIMIT, int(limit)))

    raw = await client.market_companies_weekly(
        weeks=clamped_weeks,
        limit=clamped_limit,
        country=resolved_country,
    )
    weeks_counted = int(raw.get('weeks_counted') or 0)
    required_weeks = max(2, clamped_weeks)
    insufficient = bool(raw.get('insufficient_history', True)) or weeks_counted < required_weeks
    companies = []
    for item in raw.get('companies') or []:
        row = dict(item)
        if insufficient:
            row['change'] = None
        companies.append(row)
    return {
        'country': resolved_country.upper(),
        'weeks': clamped_weeks,
        'updated_week': raw.get('updated_week'),
        'weeks_counted': weeks_counted,
        'insufficient_history': insufficient,
        'min_sample': int(raw.get('min_sample') or MIN_SAMPLE),
        'week_starts': list(raw.get('week_starts') or []),
        'reconstructed': list(raw.get('reconstructed') or []),
        'companies': companies,
    }


async def run_salary_trend(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    country = normalize_country(getattr(args, 'country', None) or cfg.country)
    raw_prof = getattr(args, 'profession', None)
    try:
        data = await tool_salary_trend(
            client,
            profession=raw_prof,
            level=getattr(args, 'level', None),
            currency=getattr(args, 'currency', None),
            days=int(getattr(args, 'days', 30)),
            country=country,
        )
    except ValueError as err:
        console.print(f'[bold #EF4444]Error:[/] {escape(str(err))}')
        return 2

    if getattr(args, 'as_json', False):
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return 0

    scope = _scope_with_country(data['profession'], country, lang)
    if data['level']:
        scope = f'{scope} [{data["level"]}]'

    if getattr(args, 'as_md', False):
        lines = [
            f'# Salary trend: {scope} ({data["days"]}d)',
            '',
            (
                f'Updated: `{data["updated"] or "n/a"}` | Counted days: `{data["days_counted"]}` '
                f'| Comparable: `{data["comparable_days"]}/{data["days"]}` | Min sample: `{data["min_sample"]}`'
            ),
            '',
            '| Currency | Sample | P25 | Median | P75 | Change |',
            '| --- | ---: | ---: | ---: | ---: | ---: |',
        ]
        for cur in data['currencies']:
            c = cur['currency']
            lines.append(
                f'| {c} | {cur["latest_sample"]} | {_fmt_money(cur["latest_p25"], c)} '
                f'| {_fmt_money(cur["latest_median"], c)} | {_fmt_money(cur["latest_p75"], c)} '
                f'| {_fmt_signed_pct(cur["change_pct"])} |'
            )
        if not data['currencies']:
            lines.append('| — | 0 | — | — | — | — |')
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    tr = data.get('latest_transparency') or {}
    subtitle = (
        f'Updated {data["updated"] or "n/a"}  ·  {data["comparable_days"]}/{data["days"]} comparable days  ·  '
        f'Salary stated: {tr.get("with_salary", 0)}/{tr.get("open", 0)} ({tr.get("with_salary_pct", 0.0):.1f}%)'
    )
    console.print(Panel(Text(subtitle, style=TEXT_MUTED), title=f'Salary trend: {escape(scope)}', border_style='#6B7280'))

    if data['insufficient_history']:
        console.print(
            f'[{TEXT_MUTED}]Insufficient comparable history ({data["comparable_days"]}/{data["days"]} days '
            f'since {data["compared_from"] or "start"}); need at least {data["days"]} comparable days '
            f'for a {data["days"]}d trend (min_sample={data["min_sample"]}).[/]'
        )

    table = Table(show_header=True, header_style='bold', box=None, pad_edge=False)
    table.add_column('Currency')
    table.add_column('Sample', justify='right')
    table.add_column('P25', justify='right')
    table.add_column('Median', justify='right')
    table.add_column('P75', justify='right')
    table.add_column('Change', justify='right')
    for cur in data['currencies']:
        c = cur['currency']
        chg = cur['change_pct']
        chg_str = _fmt_signed_pct(chg)
        if chg is not None:
            chg_style = GREEN if chg > 0 else (RED if chg < 0 else TEXT_MUTED)
            chg_str = f'[{chg_style}]{chg_str}[/]'
        table.add_row(
            c,
            str(cur['latest_sample']),
            _fmt_money(cur['latest_p25'], c),
            _fmt_money(cur['latest_median'], c),
            _fmt_money(cur['latest_p75'], c),
            chg_str,
        )
    if data['currencies']:
        console.print(table)
    else:
        console.print(f'[{TEXT_MUTED}]No monthly salary postings in this slice yet.[/]')
    return 0


async def run_breakdown(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    country = normalize_country(getattr(args, 'country', None) or cfg.country)
    try:
        data = await tool_market_breakdown_trend(
            client,
            dimension=str(getattr(args, 'dimension', '')),
            profession=getattr(args, 'profession', None),
            days=int(getattr(args, 'days', 30)),
            country=country,
        )
    except ValueError as err:
        console.print(f'[bold #EF4444]Error:[/] {escape(str(err))}')
        return 2

    if getattr(args, 'as_json', False):
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return 0

    scope = _scope_with_country(data['profession'], country, lang)
    dim = data['dimension']

    if getattr(args, 'as_md', False):
        lines = [
            f'# Market breakdown ({dim}): {scope} ({data["days"]}d)',
            '',
            (
                f'Updated: `{data["updated"] or "n/a"}` | Counted days: `{data["days_counted"]}` '
                f'| Comparable: `{data["comparable_days"]}/{data["days"]}`'
            ),
            '',
            '| Segment | Open | Share | New | Delta open | Delta share |',
            '| --- | ---: | ---: | ---: | ---: | ---: |',
        ]
        for seg in data['segments']:
            share_pct = f'{seg["latest_share"] * 100:.1f}%'
            chg_sh = '—' if seg['change_share'] is None else f'{seg["change_share"] * 100:+.1f} pp'
            lines.append(
                f'| {seg["value"]} | {seg["latest_open"]} | {share_pct} | {seg["latest_new"]} '
                f'| {_fmt_signed_int(seg["change_open"])} | {chg_sh} |'
            )
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    subtitle = f'Updated {data["updated"] or "n/a"}  ·  {data["comparable_days"]}/{data["days"]} comparable days'
    console.print(Panel(Text(subtitle, style=TEXT_MUTED), title=f'Breakdown ({dim}): {escape(scope)}', border_style='#6B7280'))
    if data['insufficient_history']:
        console.print(
            f'[{TEXT_MUTED}]Insufficient comparable history ({data["comparable_days"]}/{data["days"]} days '
            f'since {data["compared_from"] or "start"}); need {data["days"]} comparable days for a {data["days"]}d trend.[/]'
        )

    table = Table(show_header=True, header_style='bold', box=None, pad_edge=False)
    table.add_column('Segment')
    table.add_column('Open', justify='right')
    table.add_column('Share', justify='right')
    table.add_column('New', justify='right')
    table.add_column('Delta', justify='right')
    table.add_column('Share Δ', justify='right')
    for seg in data['segments']:
        chg_open = _fmt_signed_int(seg['change_open'])
        chg_sh = seg['change_share']
        if chg_sh is None:
            chg_sh_str = '—'
        else:
            style = GREEN if chg_sh > 0 else (RED if chg_sh < 0 else TEXT_MUTED)
            chg_sh_str = f'[{style}]{chg_sh * 100:+.1f} pp[/]'
        table.add_row(
            escape(str(seg['value'])),
            fmt_count(int(seg['latest_open'])),
            f'{seg["latest_share"] * 100:.1f}%',
            fmt_count(int(seg['latest_new'])),
            chg_open,
            chg_sh_str,
        )
    console.print(table)
    return 0


async def run_velocity(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    country = normalize_country(getattr(args, 'country', None) or cfg.country)
    try:
        data = await tool_hiring_velocity(
            client,
            profession=getattr(args, 'profession', None),
            days=int(getattr(args, 'days', 30)),
            country=country,
        )
    except ValueError as err:
        console.print(f'[bold #EF4444]Error:[/] {escape(str(err))}')
        return 2

    if getattr(args, 'as_json', False):
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return 0

    scope = _scope_with_country(data['profession'], country, lang)
    summary = data.get('summary') or {}

    if getattr(args, 'as_md', False):
        med = summary.get('latest_median_days_open')
        med_str = f'{med:.1f}d' if med is not None else 'n/a'
        lines = [
            f'# Hiring velocity: {scope} ({data["days"]}d)',
            '',
            (
                f'Updated: `{data["updated"] or "n/a"}` | Counted days: `{data["days_counted"]}` '
                f'| Comparable: `{data["comparable_days"]}/{data["days"]}`'
            ),
            '',
            f'- Open now: **{summary.get("latest_open", 0)}** ({_fmt_signed_int(summary.get("change_open"))})',
            f'- Unique companies: **{summary.get("latest_unique_companies", 0)}** ({_fmt_signed_int(summary.get("change_companies"))})',
            (
                f'- Inflow / Outflow: **+{summary.get("total_new", 0)} new / -{summary.get("total_closed", 0)} closed** '
                f'(net `{_fmt_signed_int(summary.get("net_flow", 0))}`)'
            ),
            f'- Median days open (closed sample >= {data["min_sample"]}): **{med_str}**',
        ]
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    med = summary.get('latest_median_days_open')
    med_str = f'{med:.1f}d' if med is not None else '—'
    body = Text()
    body.append(f'Open: {fmt_count(int(summary.get("latest_open", 0)))}  ')
    body.append(f'({ _fmt_signed_int(summary.get("change_open")) })   ')
    body.append(f'Companies: {fmt_count(int(summary.get("latest_unique_companies", 0)))}  ')
    body.append(f'({ _fmt_signed_int(summary.get("change_companies")) })\n')
    body.append(
        f'New: +{fmt_count(int(summary.get("total_new", 0)))}   '
        f'Closed: -{fmt_count(int(summary.get("total_closed", 0)))}   '
        f'Net: {_fmt_signed_int(summary.get("net_flow", 0))}   '
        f'Median lifespan: {med_str}\n',
        style=TEXT_MUTED,
    )
    body.append(
        f'Updated {data["updated"] or "n/a"}  ·  {data["comparable_days"]}/{data["days"]} comparable days',
        style=TEXT_MUTED,
    )
    console.print(Panel(body, title=f'Hiring velocity: {escape(scope)}', border_style='#6B7280'))

    if data['insufficient_history']:
        console.print(
            f'[{TEXT_MUTED}]Insufficient comparable history ({data["comparable_days"]}/{data["days"]} days '
            f'since {data["compared_from"] or "start"}); need {data["days"]} comparable days for a {data["days"]}d trend.[/]'
        )
    else:
        chart_pts = [{'day': pt['day'], 'open': pt['open']} for pt in data['series']]
        if len(chart_pts) >= 2:
            console.print(pixel_line_chart(chart_pts, width=52, height=7))
    return 0


async def run_companies_weekly(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    country = normalize_country(getattr(args, 'country', None) or cfg.country)
    weeks = int(getattr(args, 'weeks', 8))
    limit = int(getattr(args, 'top', 15))
    data = await tool_top_companies_weekly(client, weeks=weeks, limit=limit, country=country)

    if getattr(args, 'as_json', False):
        sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
        return 0

    market_lbl = country_market_label(country, lang)
    if getattr(args, 'as_md', False):
        lines = [
            f'# Weekly top hiring companies: {market_lbl} ({data["country"]}, {data["weeks"]}w)',
            '',
            f'Latest week: `{data["updated_week"] or "n/a"}` | Counted weeks: `{data["weeks_counted"]}`',
            '',
            '| Company | Open | WoW | With salary | Top professions |',
            '| --- | ---: | ---: | ---: | --- |',
        ]
        for row in data['companies']:
            profs = ', '.join(row.get('top_professions') or []) or '—'
            lines.append(
                f'| {row["company"]} | {row["latest_open"]} | {_fmt_signed_int(row["change"])} '
                f'| {row["latest_with_salary"]} | {profs} |'
            )
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    subtitle = f'Week of {data["updated_week"] or "n/a"}  ·  {data["weeks_counted"]}/{max(2, data["weeks"])} completed week(s)'
    console.print(Panel(Text(subtitle, style=TEXT_MUTED), title=f'Weekly companies: {escape(market_lbl)}', border_style='#6B7280'))
    if data['insufficient_history']:
        console.print(
            f'[{TEXT_MUTED}]Insufficient weekly history ({data["weeks_counted"]}/{max(2, data["weeks"])} completed weeks); '
            'week-over-week changes require full completed weeks.[/]'
        )

    table = Table(show_header=True, header_style='bold', box=None, pad_edge=False)
    table.add_column('#', justify='right', style=TEXT_MUTED)
    table.add_column('Company')
    table.add_column('Open', justify='right')
    table.add_column('WoW', justify='right')
    table.add_column('Salary', justify='right')
    table.add_column('Top roles')
    for idx, row in enumerate(data['companies'], 1):
        chg = row['change']
        if chg is None:
            chg_str = '—'
        else:
            style = GREEN if chg > 0 else (RED if chg < 0 else TEXT_MUTED)
            chg_str = f'[{style}]{_fmt_signed_int(chg)}[/]'
        profs = ', '.join(row.get('top_professions') or []) or '—'
        table.add_row(
            str(idx),
            escape(str(row['company'])),
            fmt_count(int(row['latest_open'])),
            chg_str,
            fmt_count(int(row['latest_with_salary'])),
            escape(profs),
        )
    console.print(table)
    return 0
