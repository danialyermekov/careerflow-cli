"""Market trends: MCP tools (`profession_trend`, `skill_trend`, `rising_skills`) and CLI (`trend`, `rising`)."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import VACANCY_LEVELS, CareerFlowClient
from careerflow_cli.charts import GREEN, RED, TEXT_MUTED, fmt_count, new_in_week, pixel_line_chart, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.errors import LocalError
from careerflow_cli.fit import canonicalize_skill, normalize_skill
from careerflow_cli.i18n import country_market_label, fmt_short_day, tr_cli
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import (
    PROFESSIONS,
    ProfessionNotFoundError,
    local_profession,
    market_place,
    normalize_place,
    resolve_profession,
)

TREND_MIN_SAMPLE = 5
TREND_MIN_COMPARABLE_DAYS = 2
RISING_MIN_PP = 0.01  # +1.0 percentage point — matches backend Telegram digest (`RISING_MIN = 0.01`)
_HISTORY_MAX_DAYS = 30
_SKILLS_HISTORY_MAX_DAYS = 90


def _resolve_prof_mcp(raw: str | None) -> str | None:
    if not raw or not str(raw).strip():
        return None
    try:
        return resolve_profession(str(raw).strip())
    except ProfessionNotFoundError as err:
        valid = ', '.join(PROFESSIONS)
        raise ValueError(f'Unknown profession "{raw}". Valid professions: {valid}.') from err


def _normalize_optional_choice(raw: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    val = str(raw).strip().lower()
    if val in allowed:
        return val
    raise ValueError(f'Invalid {field} "{raw}". Allowed: {", ".join(allowed)}.')


def enough_history(comparable_days: int, days: int) -> bool:
    """The server's rule (backend application/market_history.py): one missed collection in ten days, and at least one,
    does not hide a trend; the change is always measured from `compared_from`."""
    return comparable_days >= days - max(1, int(days * 0.1))


def _count_comparable_days(
    days: list[str],
    reconstructed: list[bool],
    compared_from: str | None,
) -> tuple[int, int]:
    """Return `(days_counted, comparable_days)` excluding reconstructed days."""
    days_counted = sum(1 for rec in reconstructed if not rec)
    if not days:
        return 0, 0
    base = str(compared_from or days[-1])
    comparable = sum(
        1 for d, rec in zip(days, reconstructed, strict=True)
        if not rec and str(d) >= base
    )
    return days_counted, comparable


async def tool_profession_trend(
    client: CareerFlowClient,
    *,
    profession: str,
    days: int = 30,
    country: str = 'KZ',
    place: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    """Daily open vacancies, % change over comparable history, and 7-day new count for one profession."""
    canonical = _resolve_prof_mcp(profession)
    if not canonical:
        raise LocalError('`profession` is required (e.g. "de", "ds", "Data Engineer").', 'arg_required', option='profession')
    resolved_country = normalize_country(country)
    resolved_place = market_place(place, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    clamped_days = max(7, min(_SKILLS_HISTORY_MAX_DAYS, int(days)))

    if clamped_days > _HISTORY_MAX_DAYS and not resolved_place and not resolved_level:
        sh, hist = await asyncio.gather(
            client.market_skills_history(profession=canonical, days=clamped_days, limit=1, country=resolved_country),
            client.market_history(profession=canonical, days=_HISTORY_MAX_DAYS, country=resolved_country),
        )
        new_by_day = {
            str(pt['day']): int(pt.get('new') or 0)
            for pt in (hist.get('series') or [])
            if isinstance(pt, dict) and pt.get('day')
        }
        dates = [str(d) for d in (sh.get('dates') or [])]
        totals = [int(v) for v in (sh.get('totals') or [])]
        reconstructed = [bool(r) for r in (sh.get('reconstructed') or [False] * len(dates))]
        series = [
            {
                'day': d,
                'open': t,
                'new': new_by_day.get(d),
                'reconstructed': rec,
            }
            for d, t, rec in zip(dates, totals, reconstructed, strict=True)
        ]
        updated = str(sh.get('updated') or hist.get('updated') or '') or None
        counted_since = sh.get('counted_since') or hist.get('counted_since')
        compared_from = str(sh.get('compared_from') or hist.get('compared_from') or '') or None
        hist_series = list(hist.get('series') or [])
    else:
        req_days = min(clamped_days, _HISTORY_MAX_DAYS)
        hist = await client.market_history(
            profession=canonical,
            days=req_days,
            place=resolved_place,
            level=resolved_level,
            country=resolved_country,
        )
        hist_series = list(hist.get('series') or [])
        dates = [str(pt['day']) for pt in hist_series if isinstance(pt, dict) and pt.get('day')]
        totals = [int(pt.get('open') or 0) for pt in hist_series if isinstance(pt, dict) and pt.get('day')]
        reconstructed = [bool(pt.get('reconstructed')) for pt in hist_series if isinstance(pt, dict) and pt.get('day')]
        series = [
            {
                'day': str(pt['day']),
                'open': int(pt.get('open') or 0),
                'new': int(pt.get('new') or 0),
                'reconstructed': bool(pt.get('reconstructed')),
            }
            for pt in hist_series
            if isinstance(pt, dict) and pt.get('day')
        ]
        updated = str(hist.get('updated') or '') or None
        counted_since = hist.get('counted_since')
        compared_from = str(hist.get('compared_from') or '') or None

    days_counted, comparable_days = _count_comparable_days(dates, reconstructed, compared_from)
    new_7d = new_in_week(hist_series)

    snap_open = int((hist.get('snapshot') or {}).get('open') or 0)
    open_now = totals[-1] if totals else snap_open
    open_base: int | None = None
    if dates and compared_from and compared_from in dates:
        open_base = totals[dates.index(compared_from)]
    elif dates:
        non_rec = [t for t, rec in zip(totals, reconstructed, strict=True) if not rec]
        open_base = non_rec[0] if non_rec else None

    insufficient = (
        not enough_history(comparable_days, clamped_days)
        or open_now < TREND_MIN_SAMPLE
        or open_base is None
        or open_base < TREND_MIN_SAMPLE
    )

    change_abs: int | None = None
    change_pct: float | None = None
    note: str | None = None
    if insufficient:
        reasons: list[str] = []
        if not enough_history(comparable_days, clamped_days):
            reasons.append(
                f'only {comparable_days} of {clamped_days} required comparable days since {compared_from or "start"}'
            )
        if open_now < TREND_MIN_SAMPLE or (open_base is not None and open_base < TREND_MIN_SAMPLE):
            reasons.append(f'sample below min_sample={TREND_MIN_SAMPLE} (open_now={open_now}, open_base={open_base})')
        note = 'Insufficient history for requested trend window: ' + '; '.join(reasons) + '.'
    else:
        assert open_base is not None
        change_abs = open_now - open_base
        change_pct = round((change_abs / open_base) * 100.0, 1)

    return {
        'country': resolved_country.upper(),
        'profession': canonical,
        'place': resolved_place,
        'level': resolved_level,
        'days': clamped_days,
        'updated': updated,
        'counted_since': str(counted_since) if counted_since else None,
        'compared_from': compared_from,
        'days_counted': days_counted,
        'comparable_days': comparable_days,
        'insufficient_history': insufficient,
        'min_sample': TREND_MIN_SAMPLE,
        'open_now': open_now,
        'open_base': open_base,
        'change_abs': change_abs,
        'change_pct': change_pct,
        'new_7d': new_7d,
        'breaks': list(hist.get('notes') or []),  # days when a source was added or the counting rules changed
        'series': series,
        'note': note,
    }


async def tool_skill_trend(
    client: CareerFlowClient,
    *,
    skills: list[str] | str,
    profession: str | None = None,
    days: int = 30,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Daily vacancy share & percentage-point change for requested skills."""
    raw_list = [skills] if isinstance(skills, str) else list(skills or [])
    cleaned: list[str] = []
    seen_norm: set[str] = set()
    for token in raw_list:
        for chunk in str(token).replace(';', ',').split(','):
            c = chunk.strip()
            if not c:
                continue
            canon = canonicalize_skill(c)
            norm = normalize_skill(canon)
            if norm and norm not in seen_norm:
                seen_norm.add(norm)
                cleaned.append(canon)
    if not cleaned:
        raise ValueError('Provide at least one skill (e.g. ["python", "airflow"]).')

    canonical_prof = _resolve_prof_mcp(profession)
    resolved_country = normalize_country(country)
    clamped_days = max(7, min(_SKILLS_HISTORY_MAX_DAYS, int(days)))
    query_skills = ','.join(s.lower() for s in cleaned[:20])

    sh = await client.market_skills_history(
        profession=canonical_prof,
        days=clamped_days,
        skills=query_skills,
        limit=min(20, max(1, len(cleaned))),
        country=resolved_country,
    )
    dates = [str(d) for d in (sh.get('dates') or [])]
    totals = [int(v) for v in (sh.get('totals') or [])]
    reconstructed = [bool(r) for r in (sh.get('reconstructed') or [False] * len(dates))]
    compared_from = str(sh.get('compared_from') or '') or None
    days_counted, comparable_days = _count_comparable_days(dates, reconstructed, compared_from)
    open_now = totals[-1] if totals else 0
    insufficient = not enough_history(comparable_days, clamped_days) or open_now < TREND_MIN_SAMPLE

    returned_rows = list(sh.get('skills') or [])
    returned_norms = {normalize_skill(str(r.get('skill') or '')) for r in returned_rows}
    not_found = [skill_label(s) for s in cleaned if normalize_skill(s) not in returned_norms]

    items: list[dict[str, Any]] = []
    for row in returned_rows:
        sk_name = skill_label(str(row.get('skill') or ''))
        sk_open = int(row.get('open') or 0)
        sk_share = round(float(row.get('share') or 0.0) * 100.0, 1)
        raw_change = row.get('change')
        change_pp: float | None = (
            None
            if (insufficient or raw_change is None)
            else round(float(raw_change) * 100.0, 1)
        )
        day_counts = list(row.get('series') or [])
        day_shares = list(row.get('shares') or [])
        pts = [
            {
                'day': d,
                'open': int(c),
                'share_pct': round(float(s_val) * 100.0, 1),
            }
            for d, c, s_val, rec in zip(dates, day_counts, day_shares, reconstructed, strict=False)
            if not rec
        ]
        items.append({
            'skill': sk_name,
            'open_now': sk_open,
            'share_pct': sk_share,
            'change_pp': change_pp,
            'small_sample': sk_open < TREND_MIN_SAMPLE,
            'series': pts,
        })

    note: str | None = None
    if insufficient:
        note = (
            f'Insufficient history ({comparable_days}/{clamped_days} comparable days since '
            f'{compared_from or "start"}, open_now={open_now}, min_sample={TREND_MIN_SAMPLE}); change_pp omitted.'
        )

    return {
        'country': resolved_country.upper(),
        'profession': canonical_prof,
        'days': clamped_days,
        'updated': str(sh.get('updated') or '') or None,
        'counted_since': str(sh.get('counted_since')) if sh.get('counted_since') else None,
        'compared_from': compared_from,
        'days_counted': days_counted,
        'comparable_days': comparable_days,
        'open_now': open_now,
        'insufficient_history': insufficient,
        'min_sample': TREND_MIN_SAMPLE,
        'skills': items,
        'not_found': not_found,
        'note': note,
    }


async def tool_rising_skills(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    days: int = 30,
    country: str = 'KZ',
    limit: int = 5,
) -> dict[str, Any]:
    """Top rising (>= +1 pp) and falling (<= -1 pp) skills, matching the website and Telegram digest logic."""
    canonical_prof = _resolve_prof_mcp(profession)
    resolved_country = normalize_country(country)
    clamped_days = max(7, min(_SKILLS_HISTORY_MAX_DAYS, int(days)))
    clamped_limit = max(1, min(15, int(limit)))

    sh = await client.market_skills_history(
        profession=canonical_prof,
        days=clamped_days,
        limit=20,
        country=resolved_country,
    )
    dates = [str(d) for d in (sh.get('dates') or [])]
    totals = [int(v) for v in (sh.get('totals') or [])]
    reconstructed = [bool(r) for r in (sh.get('reconstructed') or [False] * len(dates))]
    compared_from = str(sh.get('compared_from') or '') or None
    days_counted, comparable_days = _count_comparable_days(dates, reconstructed, compared_from)
    open_now = totals[-1] if totals else 0
    insufficient = not enough_history(comparable_days, clamped_days) or open_now < TREND_MIN_SAMPLE

    rising: list[dict[str, Any]] = []
    falling: list[dict[str, Any]] = []
    if not insufficient:
        raw_skills = list(sh.get('skills') or [])
        rising_rows = sorted(
            (
                r for r in raw_skills
                if float(r.get('change') or 0.0) >= RISING_MIN_PP and int(r.get('open') or 0) >= TREND_MIN_SAMPLE
            ),
            key=lambda r: (-float(r.get('change') or 0.0), -float(r.get('share') or 0.0), str(r.get('skill') or '')),
        )[:clamped_limit]
        falling_rows = sorted(
            (
                r for r in raw_skills
                if float(r.get('change') or 0.0) <= -RISING_MIN_PP and int(r.get('open') or 0) >= TREND_MIN_SAMPLE
            ),
            key=lambda r: (float(r.get('change') or 0.0), -float(r.get('share') or 0.0), str(r.get('skill') or '')),
        )[:clamped_limit]
        for row in rising_rows:
            rising.append({
                'skill': skill_label(str(row.get('skill') or '')),
                'open': int(row.get('open') or 0),
                'share_pct': round(float(row.get('share') or 0.0) * 100.0, 1),
                'change_pp': round(float(row.get('change') or 0.0) * 100.0, 1),
            })
        for row in falling_rows:
            falling.append({
                'skill': skill_label(str(row.get('skill') or '')),
                'open': int(row.get('open') or 0),
                'share_pct': round(float(row.get('share') or 0.0) * 100.0, 1),
                'change_pp': round(float(row.get('change') or 0.0) * 100.0, 1),
            })

    note: str | None = None
    if insufficient:
        note = (
            f'Insufficient history ({comparable_days}/{clamped_days} comparable days since '
            f'{compared_from or "start"}, open_now={open_now}, min_sample={TREND_MIN_SAMPLE}); '
            'no rising/falling skills computed.'
        )

    return {
        'country': resolved_country.upper(),
        'profession': canonical_prof,
        'days': clamped_days,
        'updated': str(sh.get('updated') or '') or None,
        'counted_since': str(sh.get('counted_since')) if sh.get('counted_since') else None,
        'compared_from': compared_from,
        'days_counted': days_counted,
        'comparable_days': comparable_days,
        'open_now': open_now,
        'insufficient_history': insufficient,
        'min_sample': TREND_MIN_SAMPLE,
        'threshold_pp': round(RISING_MIN_PP * 100.0, 1),
        'rising': rising,
        'falling': falling,
        'note': note,
    }


def _history_short(data: dict[str, Any], lang: str) -> str:
    """Why there is nothing to compare yet, in the reader's language (`note` in the data is for agents and `--md`)."""
    cli = tr_cli(lang)
    since = fmt_short_day(data.get('compared_from'), lang) or cli['start']
    return cli['history_short'].format(days=data['comparable_days'], window=data['days'], since=since)


async def run_trend(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str = 'kz',
) -> int:
    """CLI `careerflow trend <profession>`."""
    eff_country = normalize_country(country or cfg.country)
    place = normalize_place(args.place) if getattr(args, 'place', None) else (cfg.default_place or None)
    data = await tool_profession_trend(
        client,
        profession=args.profession,
        days=int(getattr(args, 'days', 30) or 30),
        country=eff_country.upper(),
        place=place,
        level=getattr(args, 'level', None),
    )
    if getattr(args, 'as_json', False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    say = phrases(lang)
    if getattr(args, 'as_md', False):
        market_lbl = country_market_label(eff_country, lang)
        prof_lbl = local_profession(str(data['profession']), lang)
        lines = [
            f"# {say('{profession} Trend', profession=prof_lbl)} · {market_lbl} ({say('{n}d', n=data['days'])})",
            '',
            (f"- **{say('Updated')}:** {data['updated'] or say('n/a')} · **{say('Counted days')}:** {data['days_counted']} "
            f"({say('comparable')}: {say('{count} from {day}', count=data['comparable_days'], day=data['compared_from'] or say('n/a'))})"),
            f"- **{say('Open now')}:** **{fmt_count(data['open_now'])}**",
        ]
        if data['new_7d'] is not None:
            lines.append(f"- **{say('New (7d)')}:** +{fmt_count(data['new_7d'])}")
        if data['insufficient_history']:
            lines.append(f"- **{say('Trend')}:** insufficient_history ({data['note'] if lang == 'en' else _history_short(data, lang)})")
        else:
            sign = '+' if (data['change_abs'] or 0) > 0 else ''
            lines.append(f"- **{say('Change')}:** {sign}{data['change_abs']} ({sign}{data['change_pct']}%)")
            if data['note']:
                lines.append(f"- **{say('Note')}:** {data['note']}")
        lines.append('')
        sys.stdout.write('\n'.join(lines))
        return 0

    prof_lbl = local_profession(str(data['profession']), lang)
    market_lbl = country_market_label(eff_country, lang)
    body = Text()
    cli = tr_cli(lang)
    body.append(f"{cli['open_now']}: ", style=TEXT_MUTED)
    body.append(fmt_count(data['open_now']), style=f'bold {GREEN}')
    if data['new_7d'] is not None:
        body.append(f"  ·  {cli['new_week']}: +{fmt_count(data['new_7d'])}", style=TEXT_MUTED)
    body.append('\n')
    if data['insufficient_history']:
        short = _history_short(data, lang)
        body.append(f'{short}\n', style=TEXT_MUTED)
    else:
        sign = '+' if (data['change_abs'] or 0) > 0 else ''
        style = GREEN if (data['change_abs'] or 0) >= 0 else RED
        body.append(f"{cli['col_change']}: ", style=TEXT_MUTED)
        body.append(f"{sign}{data['change_abs']} ({sign}{data['change_pct']}%)", style=f'bold {style}')
        since = cli['since_line'].format(
            day=fmt_short_day(data['compared_from'], lang), days=data['comparable_days'], counted=data['days_counted']
        )
        body.append(f'  {since}\n', style=TEXT_MUTED)
        if data['note']:
            body.append(f"{data['note']}\n", style=TEXT_MUTED)
    body.rstrip()
    console.print(Panel(body, title=f'{prof_lbl} · {market_lbl} ({phrases(lang)("{n}d", n=data["days"])})', border_style='#27272A'))

    real_pts = [pt for pt in data['series'] if not pt.get('reconstructed')]
    # The breaks are known for the last 30 days; the last of all is where the comparison starts.
    changed = data['breaks']
    if data['compared_from'] not in [note.get('day') for note in changed]:
        changed = [{'day': data['compared_from'], 'kind': 'changes'}, *changed]
    if len(real_pts) >= 2:
        console.print(Panel(pixel_line_chart(real_pts, width=56, lang=lang, notes=changed), title=cli['trend_chart'], border_style='#27272A'))
    return 0


async def run_rising(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str = 'kz',
) -> int:
    """CLI `careerflow rising [profession]`."""
    eff_country = normalize_country(country or cfg.country)
    data = await tool_rising_skills(
        client,
        profession=getattr(args, 'profession', None),
        days=int(getattr(args, 'days', 30) or 30),
        country=eff_country.upper(),
        limit=int(getattr(args, 'limit', 5) or 5),
    )
    if getattr(args, 'as_json', False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    say = phrases(lang)
    if getattr(args, 'as_md', False):
        market_lbl = country_market_label(eff_country, lang)
        scope = local_profession(str(data['profession']), lang) if data['profession'] else say('All IT')
        lines = [
            f"# {say('Rising & Falling Skills')} · {scope} · {market_lbl} ({say('{n}d', n=data['days'])})",
            '',
            (f"{say('Updated')}: **{data['updated'] or say('n/a')}** · {say('Days counted')}: **{data['days_counted']}** "
            f"({say('comparable')}: {say('{count} from {day}', count='**' + str(data['comparable_days']) + '**', day=data['compared_from'] or say('n/a'))}) "
            f"· {say('Threshold')}: ±{data['threshold_pp']} {say('pp')}, n >= {data['min_sample']}"),
            '',
        ]
        if data['insufficient_history']:
            lines.append(f"_Insufficient history: {data['note']}_" if lang == 'en' else f'_{_history_short(data, lang)}_')
        else:
            lines.append(f"## {say('Rising')}")
            lines.append('')
            if data['rising']:
                lines.append('| ' + ' | '.join((say('Skill'), say('Open'), say('Share'), say('Change'))) + ' |')
                lines.append('| --- | ---: | ---: | ---: |')
                for r in data['rising']:
                    lines.append(f"| {r['skill']} | {r['open']} | {r['share_pct']}% | **+{r['change_pp']} {say('pp')}** |")
            else:
                lines.append(f"_{say('None above +1.0 pp.')}_")
            lines.append('')
            lines.append(f"## {say('Falling')}")
            lines.append('')
            if data['falling']:
                lines.append('| ' + ' | '.join((say('Skill'), say('Open'), say('Share'), say('Change'))) + ' |')
                lines.append('| --- | ---: | ---: | ---: |')
                for f in data['falling']:
                    lines.append(f"| {f['skill']} | {f['open']} | {f['share_pct']}% | {f['change_pp']} {say('pp')} |")
            else:
                lines.append(f"_{say('None below -1.0 pp.')}_")
            if data['note']:
                lines.extend(['', f"_{data['note']}_"])
        lines.append('')
        sys.stdout.write('\n'.join(lines))
        return 0

    scope = local_profession(str(data['profession']), lang) if data['profession'] else say('All IT')
    market_lbl = country_market_label(eff_country, lang)
    if data['insufficient_history']:
        console.print(Panel(f"[{TEXT_MUTED}]{_history_short(data, lang)}[/]", title=f'{scope} · {market_lbl}', border_style='#27272A'))
        return 0

    tbl = Table(
        title=(
            f"{say('Rising & falling skills')} · {scope} · {market_lbl} "
            f"({say('{days} comparable days since {day}', days=data['comparable_days'], day=data['compared_from'])})"
        ),
        border_style='#27272A',
        header_style='bold #A1A1AA',
    )
    tbl.add_column(say('Direction'))
    tbl.add_column(say('Skill'), style='bold #FAFAFA')
    tbl.add_column(say('Open'), justify='right')
    tbl.add_column(say('Share'), justify='right')
    tbl.add_column(say('Change'), justify='right')
    for r in data['rising']:
        tbl.add_row(Text(say('Rising'), style=GREEN), Text(r['skill']), str(r['open']), f"{r['share_pct']}%", Text(f"+{r['change_pp']} {say('pp')}", style=f'bold {GREEN}'))
    for f in data['falling']:
        tbl.add_row(Text(say('Falling'), style=RED), Text(f['skill']), str(f['open']), f"{f['share_pct']}%", Text(f"{f['change_pp']} {say('pp')}", style=f'bold {RED}'))
    if not data['rising'] and not data['falling']:
        console.print(f"[{TEXT_MUTED}]{say('No skills moved by at least ±{pp} pp (min_sample={n}).', pp=data['threshold_pp'], n=data['min_sample'])}[/]")
    else:
        console.print(tbl)
    if data['note']:
        console.print(f"[{TEXT_MUTED}]{data['note']}[/]")
    return 0
