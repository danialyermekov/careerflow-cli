"""`careerflow me`: weekly personal market summary without requiring login."""
import argparse
import json
import statistics
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import (
    MAX_VACANCIES_LIMIT,
    ApiError,
    CareerFlowClient,
    city_label,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.export import (
    filter_by_eligibility,
    filter_exclude,
    filter_min_salary,
    filter_since,
    format_vacancy_age,
    format_vacancy_eligibility,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
    format_work_format,
    market_min_salary,
    parse_exclude_terms,
    parse_min_salary,
    parse_published_at,
)
from careerflow_cli.fit import (
    VacancyFit,
    compute_fit,
    fit_from_match_item,
    fit_sort_key,
    resolve_user_skills,
    top_missing_skills,
)
from careerflow_cli.i18n import country_market_label, country_short, tr_cli
from careerflow_cli.professions import (
    format_professions,
    normalize_place,
    profession_value,
    resolve_professions,
)
from careerflow_cli.searches import vacancy_id
from careerflow_cli.vacancies_store import save_last_vacancies

DEFAULT_ME_DAYS = 7
DEFAULT_ME_MISSING_MAX = 1
DEFAULT_ME_LIMIT = 200
TOP_NEW_COUNT = 5


MIN_SALARY_SAMPLE = 5
_MONTHLY_PERIODS = frozenset({'month', 'monthly'})
_ANNUAL_PERIODS = frozenset({'annual', 'year', 'yearly'})
_HOURLY_PERIODS = frozenset({'hour', 'hourly'})


def _positive_salary_bounds(item: dict[str, Any]) -> tuple[float | None, float | None]:
    lo_raw = item.get('salary_min')
    hi_raw = item.get('salary_max')
    lo = float(lo_raw) if isinstance(lo_raw, (int, float)) and not isinstance(lo_raw, bool) and lo_raw > 0 else None
    hi = float(hi_raw) if isinstance(hi_raw, (int, float)) and not isinstance(hi_raw, bool) and hi_raw > 0 else None
    return lo, hi


def is_monthly_or_annual_salary(item: dict[str, Any]) -> bool:
    """Match server `/market/salaries` eligibility: month/annual period, non-empty currency, and positive amount."""
    lo, hi = _positive_salary_bounds(item)
    if lo is None and hi is None:
        return False
    currency = str(item.get('salary_currency') or '').strip()
    if not currency:
        return False
    period = str(item.get('salary_period') or '').strip().lower()
    return period in _MONTHLY_PERIODS or period in _ANNUAL_PERIODS


def is_hourly_salary(item: dict[str, Any]) -> bool:
    """True when posting states a positive hourly salary with a currency."""
    lo, hi = _positive_salary_bounds(item)
    if lo is None and hi is None:
        return False
    currency = str(item.get('salary_currency') or '').strip()
    if not currency:
        return False
    period = str(item.get('salary_period') or '').strip().lower()
    return period in _HOURLY_PERIODS


def _monthly_salary_midpoint(
    item: dict[str, Any],
    *,
    include_hourly: bool = True,
    require_currency: bool = False,
    require_period: bool = False,
) -> tuple[str, float] | None:
    lo, hi = _positive_salary_bounds(item)
    if lo is None and hi is None:
        return None
    raw_currency = str(item.get('salary_currency') or '').strip().upper()
    if require_currency and not raw_currency:
        return None
    period = str(item.get('salary_period') or '').strip().lower()
    if period in _HOURLY_PERIODS:
        if not include_hourly:
            return None
    elif require_period and period not in _MONTHLY_PERIODS and period not in _ANNUAL_PERIODS:
        return None
    mid = (lo + hi) / 2.0 if (lo is not None and hi is not None) else (lo if lo is not None else hi)
    assert mid is not None
    if period in _ANNUAL_PERIODS:
        mid /= 12.0
    elif period in _HOURLY_PERIODS:
        mid *= 160.0
    currency = raw_currency or 'KZT'
    return currency, mid


def compute_salary_medians(
    items: list[dict[str, Any]],
    *,
    min_sample: int = 1,
    include_hourly: bool = True,
    require_currency: bool = False,
    require_period: bool = False,
) -> list[dict[str, Any]]:
    """Compute monthly median salary separately per currency across `items`."""
    buckets: dict[str, list[float]] = {}
    for item in items:
        parsed = _monthly_salary_midpoint(
            item,
            include_hourly=include_hourly,
            require_currency=require_currency,
            require_period=require_period,
        )
        if parsed is None:
            continue
        cur, val = parsed
        buckets.setdefault(cur, []).append(val)
    result: list[dict[str, Any]] = []
    for cur, vals in sorted(buckets.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(vals) < min_sample:
            continue
        result.append({
            'currency': cur,
            'median': round(statistics.median(vals)),
            'count': len(vals),
        })
    return result


def _merge_dedup(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    merged: list[dict[str, Any]] = []
    for group in groups:
        for item in group:
            vid = vacancy_id(item)
            key = vid or str(item.get('url') or '').strip()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            merged.append(item)
    return merged


def _build_scope_label(
    *,
    profession: str | list[str] | None,
    place: str | None,
    city: str | None,
    work_format: str | None,
    eligibility: str | None,
    level: str | None,
    lang: str,
    country: str = 'kz',
) -> str:
    parts: list[str] = []
    if country != 'kz':
        parts.append(country_short(country, lang))
    if profession:
        parts.append(format_professions(profession, lang))
    if place:
        parts.append(country_short(country, lang) if place == 'country' else place.capitalize())
    if city:
        parts.append(city_label(city, lang))
    if work_format:
        parts.append(format_work_format(work_format, lang))
    if eligibility:
        parts.append(format_vacancy_eligibility({'eligibility': eligibility}, lang))
    if level:
        parts.append(level)
    return ' · '.join(parts)


def _render_me_markdown(payload: dict[str, Any], lang: str) -> str:
    cli = tr_cli(lang)
    lines: list[str] = [f"## {cli['me_title'].format(days=payload['days'])}"]
    skills_str = ', '.join(skill_label(s) for s in payload['skills'])
    lines.append(f"- **{cli['me_skills_label']}:** {skills_str}")
    lines.append(
        f"- **{cli['me_matching_label']}:** {payload['matching_now']} "
        f"({cli['me_week_ago_inline'].format(before=payload['matching_before'], added=payload['new_matching'])})"
    )
    if payload['medians']:
        sample_sz = int(payload.get('salary_sample_size') or 0)
        med_str = ', '.join(
            f"{fmt_money(m['median'], m['currency'])}/mo (n={m['count']})" for m in payload['medians']
        )
        sample_suffix = f' [sample of {sample_sz}]' if sample_sz > 0 else ''
        lines.append(f"- **{cli['me_salary_label']}:** {med_str}{sample_suffix}")
    if payload['top_missing']:
        gaps = ', '.join(f"{g['skill']} ({g['count']})" for g in payload['top_missing'])
        lines.append(f"- **{cli['me_gaps_label']}:** {gaps}")
    top_new = payload['top_new']
    if top_new:
        lines.append('')
        lines.append(f"### {cli['me_top_new_title'].format(count=len(top_new), days=payload['days'])}")
        lines.append(f"| # | Title | Company | Place | Salary | {cli['vac_col_fit']} | {cli['vac_col_missing']} | Source |")
        lines.append('| ---: | --- | --- | --- | ---: | ---: | --- | --- |')
        for idx, entry in enumerate(top_new, start=1):
            title = str(entry.get('title') or '').replace('|', '\\|')
            url = str(entry.get('url') or '').strip()
            tcell = f'[{title}]({url})' if url else title
            comp = str(entry.get('company') or '—').replace('|', '\\|')
            place = format_vacancy_place(entry, lang=lang)
            sal = format_vacancy_salary(entry)
            fit = entry['fit']
            fit_str = f"{fit['matched']}/{fit['total']}" if fit['total'] > 0 else '—'
            miss = ', '.join(skill_label(s) for s in fit['missing'][:4]) or '—'
            src = source_name(entry.get('source'), url=entry.get('url'), country=entry.get('location_country'))
            lines.append(f'| {idx} | {tcell} | {comp} | {place} | {sal} | {fit_str} | {miss} | {src} |')
    return '\n'.join(lines) + '\n'


async def run_me(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
    now: datetime | None = None,
) -> int:
    """Summarize the user's weekly IT job market without requiring login."""
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    days = int(getattr(args, 'days', DEFAULT_ME_DAYS) or DEFAULT_ME_DAYS)
    if days < 1 or days > 30:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['me_days_range']}")
        return 2
    missing_max = int(getattr(args, 'missing_max', DEFAULT_ME_MISSING_MAX))
    if missing_max < 0:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_missing_max_negative']}")
        return 2
    limit = int(getattr(args, 'limit', DEFAULT_ME_LIMIT) or DEFAULT_ME_LIMIT)
    if limit < 1 or limit > MAX_VACANCIES_LIMIT:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] "
            + cli['vac_limit_range'].format(max_limit=MAX_VACANCIES_LIMIT)
        )
        return 2

    user_skills = await resolve_user_skills(getattr(args, 'skills', None), client, cfg)
    if not user_skills:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['me_no_skills']}")
        return 2

    professions = resolve_professions(getattr(args, 'profession', None))
    profession = profession_value(professions)
    place = normalize_place(args.place) if getattr(args, 'place', None) else (cfg.default_place or None)
    city = normalize_city(getattr(args, 'city', None))
    work_format = getattr(args, 'work_format', None)
    eligibility = validate_eligibility_for_country(getattr(args, 'eligibility', None), eff_country)
    level = getattr(args, 'level', None)
    min_salary_raw = getattr(args, 'min_salary', None)
    min_salary_kzt = parse_min_salary(min_salary_raw, default_country=eff_country) if min_salary_raw else None
    exclude_raw = getattr(args, 'exclude', None)
    exclude_terms = parse_exclude_terms(exclude_raw)

    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    window = timedelta(days=days)
    cutoff = ref_now - window
    cutoff_iso = cutoff.isoformat()

    # Prefer server-side POST /market/vacancies/match for full-market accuracy (fallback to GET on 404/405).
    used_server_match = False
    scanned_count = 0
    total_open = 0
    matching_now = 0
    matching_before = 0
    new_matching = 0
    new_total = 0
    salary_sample_size = 0
    medians: list[dict[str, Any]] = []
    top_missing_payload: list[dict[str, Any]] = []
    top_new_pairs: list[tuple[dict[str, Any], VacancyFit]] = []

    try:
        current_match = await client.market_vacancies_match_all(
            skills=user_skills,
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            has_salary=True if min_salary_kzt is not None else None,
            min_salary=market_min_salary(min_salary_kzt, eff_country),
            exclude=exclude_raw,
            missing_max=missing_max,
            sort='fit',
            limit=limit,
            max_pages=4,
            fresh=False,
        )
        recent_match = await client.market_vacancies_match_all(
            skills=user_skills,
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            has_salary=True if min_salary_kzt is not None else None,
            min_salary=market_min_salary(min_salary_kzt, eff_country),
            exclude=exclude_raw,
            published_after=cutoff_iso,
            missing_max=missing_max,
            sort='fit',
            limit=min(limit, 50),
            max_pages=2,
            fresh=False,
        )
        used_server_match = True
        cur_items = filter_by_eligibility(list(current_match.get('items') or []), eligibility)
        rec_items = filter_by_eligibility(
            filter_since(list(recent_match.get('items') or []), window, now=ref_now),
            eligibility,
        )
        if min_salary_kzt is not None:
            cur_items = filter_min_salary(cur_items, min_salary_kzt)
            rec_items = filter_min_salary(rec_items, min_salary_kzt)
        if exclude_terms:
            cur_items = filter_exclude(cur_items, exclude_terms)
            rec_items = filter_exclude(rec_items, exclude_terms)

        cur_counts = dict(current_match.get('counts') or {})
        rec_counts = dict(recent_match.get('counts') or {})
        total_open = int(cur_counts.get('all') or current_match.get('total') or len(cur_items))
        scanned_count = total_open
        matching_now = int(current_match.get('total') if current_match.get('total') is not None else len(cur_items))
        new_matching = int(recent_match.get('total') if recent_match.get('total') is not None else len(rec_items))
        new_total = int(rec_counts.get('all') or new_matching)
        matching_before = max(0, matching_now - new_matching)

        salary_sample_size = len(cur_items)
        medians = compute_salary_medians(cur_items)
        raw_top_missing = list(current_match.get('top_missing') or [])
        if raw_top_missing:
            top_missing_payload = [
                {
                    'skill': skill_label(str(row.get('skill') or '')),
                    'count': int(row.get('count') or 0),
                    'only_missing': int(row.get('only_missing') or 0),
                }
                for row in raw_top_missing[:5]
                if str(row.get('skill') or '').strip()
            ]
        else:
            cur_fits = [fit_from_match_item(item, user_skills) for item in cur_items]
            top_missing_payload = [
                {'skill': name, 'count': count} for name, count in top_missing_skills(cur_fits, limit=5)
            ]

        rec_paired = [(item, fit_from_match_item(item, user_skills)) for item in rec_items]
        rec_paired.sort(key=lambda pair: fit_sort_key(pair[1]), reverse=True)
        top_new_pairs = rec_paired[:TOP_NEW_COUNT]
    except ApiError as error:
        if error.status_code not in {404, 405}:
            raise

    if not used_server_match:
        # Keep total API load tiny (at most ~6 GET calls, well within 240/min limit).
        current_data = await client.market_vacancies_all(
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            has_salary=True if min_salary_kzt is not None else None,
            limit=limit,
            fresh=False,
        )
        recent_data = await client.market_vacancies_all(
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            has_salary=True if min_salary_kzt is not None else None,
            published_after=cutoff_iso,
            limit=min(limit, 100),
            fresh=False,
        )

        current_raw = filter_by_eligibility(list(current_data.get('items') or []), eligibility)
        recent_raw = filter_by_eligibility(
            filter_since(list(recent_data.get('items') or []), window, now=ref_now),
            eligibility,
        )
        if min_salary_kzt is not None:
            current_raw = filter_min_salary(current_raw, min_salary_kzt)
            recent_raw = filter_min_salary(recent_raw, min_salary_kzt)
        if exclude_terms:
            current_raw = filter_exclude(current_raw, exclude_terms)
            recent_raw = filter_exclude(recent_raw, exclude_terms)
        total_open = int(current_data.get('total') or len(current_raw))
        all_items = _merge_dedup(current_raw, recent_raw)
        scanned_count = len(all_items)

        all_paired: list[tuple[dict[str, Any], VacancyFit]] = [
            (item, compute_fit(item.get('skills'), user_skills)) for item in all_items
        ]
        matching_now_pairs = [
            (item, fit) for item, fit in all_paired if fit.total > 0 and len(fit.missing) <= missing_max
        ]
        matching_before_pairs: list[tuple[dict[str, Any], VacancyFit]] = []
        matching_new_pairs: list[tuple[dict[str, Any], VacancyFit]] = []
        for item, fit in matching_now_pairs:
            pub = parse_published_at(item.get('published_at'))
            if pub is not None and pub >= cutoff:
                matching_new_pairs.append((item, fit))
            else:
                matching_before_pairs.append((item, fit))

        matching_now = len(matching_now_pairs)
        matching_before = len(matching_before_pairs)
        new_matching = len(matching_new_pairs)
        new_total = len(recent_raw)

        recent_paired: list[tuple[dict[str, Any], VacancyFit]] = [
            (item, compute_fit(item.get('skills'), user_skills)) for item in recent_raw
        ]
        recent_paired.sort(key=lambda pair: fit_sort_key(pair[1]), reverse=True)
        top_new_pairs = recent_paired[:TOP_NEW_COUNT]

        top_gaps = top_missing_skills([fit for _, fit in all_paired], limit=5)
        top_missing_payload = [{'skill': name, 'count': count} for name, count in top_gaps]
        matching_now_items = [item for item, _ in matching_now_pairs]
        salary_sample_size = len(matching_now_items)
        medians = compute_salary_medians(matching_now_items)

    if top_new_pairs:
        save_last_vacancies([item for item, _ in top_new_pairs])

    payload: dict[str, Any] = {
        'days': days,
        'missing_max': missing_max,
        'skills': user_skills,
        'scope': {
            'country': eff_country.upper(),
            'profession': profession,
            'place': place,
            'city': city,
            'work_format': work_format,
            'eligibility': eligibility,
            'level': level,
        },
        'scanned': scanned_count,
        'total_open': total_open,
        'matching_now': matching_now,
        'matching_before': matching_before,
        'new_matching': new_matching,
        'new_total': new_total,
        'salary_sample_size': salary_sample_size,
        'medians': medians,
        'top_missing': top_missing_payload,
        'top_new': [
            {
                **item,
                'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)},
            }
            for item, fit in top_new_pairs
        ],
    }

    if getattr(args, 'as_json', False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if getattr(args, 'as_md', False):
        sys.stdout.write(_render_me_markdown(payload, lang))
        return 0

    scope_str = _build_scope_label(
        profession=profession,
        place=place,
        city=city,
        work_format=work_format,
        eligibility=eligibility,
        level=level,
        lang=lang,
        country=eff_country,
    )
    title = cli['me_title'].format(days=days)
    if scope_str:
        title = f'{title} · {scope_str}'

    summary = Text()
    summary.append(f"{cli['me_skills_label']}: ", style=TEXT_MUTED)
    summary.append(', '.join(skill_label(s) for s in user_skills) + '\n', style='bold #FAFAFA')

    summary.append(f"{cli['me_matching_label']}: ", style=TEXT_MUTED)
    summary.append(fmt_count(matching_now), style=f'bold {GREEN}')
    summary.append(
        '  '
        + cli['me_week_ago_inline'].format(
            before=fmt_count(matching_before),
            added=fmt_count(new_matching),
        ),
        style=TEXT_MUTED,
    )
    if total_open > scanned_count:
        summary.append(
            f" ({cli['me_sample_note'].format(scanned=fmt_count(scanned_count), total=fmt_count(total_open))})",
            style=TEXT_MUTED,
        )
    summary.append('\n')

    summary.append(f"{cli['me_salary_label']}: ", style=TEXT_MUTED)
    if medians:
        med_parts = [f"{fmt_money(m['median'], m['currency'])}/mo (n={m['count']})" for m in medians]
        summary.append(' · '.join(med_parts), style=f'bold {GREEN}')
        if salary_sample_size > 0:
            summary.append(f'  (sample of {fmt_count(salary_sample_size)})', style=TEXT_MUTED)
        summary.append('\n')
    else:
        summary.append(f"{cli['me_no_salary']}\n", style=TEXT_MUTED)

    summary.append(f"{cli['me_gaps_label']}: ", style=TEXT_MUTED)
    if top_missing_payload:
        gaps_text = ', '.join(f"{g['skill']} ({g['count']})" for g in top_missing_payload)
        summary.append(gaps_text, style=AMBER)
    else:
        summary.append(cli['vac_all_skills_covered'], style=GREEN)

    console.print(Panel(summary, title=title, border_style='#27272A'))

    if total_open == 0 and eff_country != 'kz':
        console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        return 0

    if not top_new_pairs:
        console.print(f"[{TEXT_MUTED}]{cli['me_no_new'].format(days=days)}[/]")
        return 0

    has_eligibility = any(bool(format_vacancy_eligibility(item, lang)) for item, _ in top_new_pairs)
    tbl = Table(
        title=cli['me_top_new_title'].format(count=len(top_new_pairs), days=days),
        border_style='#27272A',
        header_style='bold #A1A1AA',
    )
    tbl.add_column('#', justify='right', style=TEXT_MUTED)
    tbl.add_column('Title', max_width=36)
    tbl.add_column('Company', max_width=18)
    tbl.add_column(cli['vac_col_level'], style=TEXT_MUTED)
    tbl.add_column('Place')
    if has_eligibility:
        tbl.add_column(cli['vac_col_eligibility'], style=TEXT_MUTED)
    tbl.add_column(cli['vac_col_salary'], justify='right')
    tbl.add_column(cli['vac_col_age'], justify='right', style=TEXT_MUTED)
    tbl.add_column(cli['vac_col_fit'], justify='right')
    tbl.add_column(cli['vac_col_missing'], max_width=22, style=TEXT_MUTED)
    tbl.add_column('Source')

    for idx, (item, fit) in enumerate(top_new_pairs, start=1):
        url = str(item.get('url') or '')
        title_str = str(item.get('title') or '')
        title_cell = Text(title_str, style=f'link {url}') if url else Text(title_str)
        sal_str = format_vacancy_salary(item)
        sal_cell = Text(sal_str, style=GREEN if sal_str != '—' else TEXT_MUTED)
        fit_style = f'bold {GREEN}' if (fit.total > 0 and len(fit.missing) <= missing_max) else (AMBER if fit.matched > 0 else TEXT_MUTED)
        missing_str = ', '.join(skill_label(s) for s in fit.missing[:3])
        if len(fit.missing) > 3:
            missing_str += f' +{len(fit.missing) - 3}'
        row: list[Any] = [
            str(idx),
            title_cell,
            str(item.get('company') or '—'),
            format_vacancy_level(item),
            format_vacancy_place(item, lang=lang),
        ]
        if has_eligibility:
            row.append(format_vacancy_eligibility(item, lang) or '—')
        row.extend([
            sal_cell,
            format_vacancy_age(item.get('published_at'), lang, now=ref_now),
            Text(fit.label, style=fit_style),
            missing_str or '—',
            source_name(item.get('source'), url=item.get('url'), country=eff_country),
        ])
        tbl.add_row(*row)

    console.print(tbl)
    console.print(f"[{TEXT_MUTED}]{cli['vac_open_hint']}[/]")
    return 0
