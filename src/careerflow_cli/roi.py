"""`careerflow roi`: empirical marginal impact of learning each missing skill on live vacancies."""
import argparse
import csv
import io
import json
import sys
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
    city_label,
    normalize_city,
    validate_eligibility_for_country,
)
from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.export import (
    filter_by_eligibility,
    format_vacancy_eligibility,
    format_work_format,
)
from careerflow_cli.fit import fit_from_match_item, normalize_skill, resolve_user_skills
from careerflow_cli.i18n import country_market_label, country_short, tr_cli
from careerflow_cli.me import compute_salary_medians
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import (
    format_professions,
    normalize_place,
    profession_value,
    resolve_professions,
)

DEFAULT_ROI_LIMIT = 200
DEFAULT_ROI_TOP = 12


def compute_skill_roi(
    items: list[dict[str, Any]],
    user_skills: list[str],
    *,
    top: int = DEFAULT_ROI_TOP,
    counts: dict[str, Any] | None = None,
    server_top_missing: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Rank missing skills by how many not-ready/almost-ready postings each single skill unlocks."""
    with_skills = 0
    ready_now = 0
    exact_now = 0

    display_names: dict[str, str] = {}
    unlocks_ready: dict[str, int] = {}
    unlocks_exact: dict[str, int] = {}
    demand_items: dict[str, list[dict[str, Any]]] = {}

    for item in items:
        fit = fit_from_match_item(item, user_skills)
        if fit.total == 0:
            continue
        with_skills += 1
        missing_count = len(fit.missing)
        if missing_count == 0:
            exact_now += 1
            ready_now += 1
            continue
        if missing_count == 1:
            ready_now += 1

        for raw_skill in fit.missing:
            norm = normalize_skill(raw_skill)
            if not norm:
                continue
            if norm not in display_names:
                display_names[norm] = skill_label(raw_skill)
            demand_items.setdefault(norm, []).append(item)
            if missing_count == 2:
                unlocks_ready[norm] = unlocks_ready.get(norm, 0) + 1
            elif missing_count == 1:
                unlocks_exact[norm] = unlocks_exact.get(norm, 0) + 1

    server_demand: dict[str, int] = {}
    has_server_one_of_two = False
    if server_top_missing:
        for entry in server_top_missing:
            raw_s = str(entry.get('skill') or '').strip()
            norm = normalize_skill(raw_s)
            if not norm:
                continue
            if norm not in display_names:
                display_names[norm] = skill_label(raw_s)
            server_demand[norm] = max(server_demand.get(norm, 0), int(entry.get('count') or 0))
            only_m = int(entry.get('only_missing') or 0)
            if only_m > unlocks_exact.get(norm, 0):
                unlocks_exact[norm] = only_m
            if entry.get('one_of_two') is not None:
                has_server_one_of_two = True
                unlocks_ready[norm] = int(entry['one_of_two'])

    sampled_count = len(items)
    denom = int((counts or {}).get('all') or 0) or with_skills
    if counts:
        exact_now = int(counts.get('exact') or 0)
        ready_now = exact_now + int(counts.get('one') or 0)
        with_skills = denom

    # With whole-market counts, a skill seen only in the sample would be ranked on a different base: leave it out.
    all_norms = set(server_demand) if has_server_one_of_two else set(demand_items) | set(server_demand)
    rows: list[dict[str, Any]] = []
    for norm in all_norms:
        matched_postings = demand_items.get(norm) or []
        demand = max(len(matched_postings), server_demand.get(norm, 0))
        share_pct = round(demand / denom * 100.0, 1) if denom else 0.0
        rows.append({
            'skill': display_names[norm],
            'unlocks_ready': unlocks_ready.get(norm, 0),
            'unlocks_exact': unlocks_exact.get(norm, 0),
            'demand': demand,
            'share_pct': share_pct,
            'medians': compute_salary_medians(matched_postings),
        })

    rows.sort(key=lambda r: (-r['unlocks_ready'], -r['unlocks_exact'], -r['demand'], r['skill']))
    return {
        'scanned': denom if (counts and has_server_one_of_two) else sampled_count,
        'market_total': denom,
        'sampled': sampled_count,
        'salary_sample_size': sampled_count,
        'unlocks_ready_source': 'market' if has_server_one_of_two else 'sample',
        'with_skills': with_skills,
        'ready_now': ready_now,
        'exact_now': exact_now,
        'skills': rows[: max(1, top)],
    }


def _format_medians_cell(medians: list[dict[str, Any]]) -> str:
    if not medians:
        return '—'
    return ' · '.join(f"{fmt_money(m['median'], m['currency'])} (n={m['count']})" for m in medians[:2])


def _scope_label(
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


async def run_roi(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str | None = None,
) -> int:
    """Rank missing skills by how many additional live postings each single skill unlocks."""
    cli = tr_cli(lang)
    eff_country = normalize_country(country or getattr(args, 'country', None) or cfg.country)
    limit = int(getattr(args, 'limit', DEFAULT_ROI_LIMIT) or DEFAULT_ROI_LIMIT)
    if limit < 1 or limit > MAX_VACANCIES_LIMIT:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] "
            + cli['vac_limit_range'].format(max_limit=MAX_VACANCIES_LIMIT)
        )
        return 2
    top = int(getattr(args, 'top', DEFAULT_ROI_TOP) or DEFAULT_ROI_TOP)
    if top < 1 or top > 30:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['roi_top_range']}")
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

    used_server_match = False
    items: list[dict[str, Any]] = []
    total_open = 0
    counts: dict[str, Any] | None = None
    server_top_missing: list[dict[str, Any]] | None = None
    try:
        match_data = await client.market_vacancies_match_all(
            skills=user_skills,
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            missing_max=2,
            sort='fit',
            limit=limit,
            max_pages=4,
            fresh=False,
        )
        used_server_match = True
        items = filter_by_eligibility(list(match_data.get('items') or []), eligibility)
        counts = dict(match_data.get('counts') or {})
        server_top_missing = list(match_data.get('top_missing') or [])
        total_open = int(counts.get('all') or match_data.get('total') or len(items))
    except ApiError as error:
        if error.status_code not in {404, 405}:
            raise

    if not used_server_match:
        data = await client.market_vacancies_all(
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            limit=limit,
            fresh=False,
        )
        items = filter_by_eligibility(list(data.get('items') or []), eligibility)
        total_open = int(data.get('total') or len(items))
    result = compute_skill_roi(
        items,
        user_skills,
        top=top,
        counts=counts,
        server_top_missing=server_top_missing,
    )

    payload: dict[str, Any] = {
        'skills_used': user_skills,
        'scope': {
            'country': eff_country.upper(),
            'profession': profession,
            'place': place,
            'city': city,
            'work_format': work_format,
            'eligibility': eligibility,
            'level': level,
        },
        'total_open': total_open,
        **result,
    }

    if getattr(args, 'as_json', False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if getattr(args, 'as_csv', False):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(['skill', 'unlocks_ready', 'unlocks_exact', 'demand', 'share_pct', 'median_salary'])
        for row in result['skills']:
            writer.writerow([
                row['skill'],
                row['unlocks_ready'],
                row['unlocks_exact'],
                row['demand'],
                row['share_pct'],
                _format_medians_cell(row['medians']),
            ])
        sys.stdout.write(buf.getvalue())
        return 0

    say = phrases(lang)
    if getattr(args, 'as_md', False):
        sal_hdr = f"{cli['roi_col_salary']} ({say('sample {n}', n=result['salary_sample_size'])})"
        ready_hdr = (
            cli['roi_col_ready']
            if result['unlocks_ready_source'] == 'market'
            else f"{cli['roi_col_ready']} ({say('sample {n}', n=result['sampled'])})"
        )
        lines = [
            f"| # | {say('Skill')} | {ready_hdr} | {cli['roi_col_exact']} | {cli['roi_col_demand']} | {sal_hdr} |",
            '| ---: | --- | ---: | ---: | ---: | --- |',
        ]
        for idx, row in enumerate(result['skills'], start=1):
            lines.append(
                f"| {idx} | {row['skill']} | +{row['unlocks_ready']} | +{row['unlocks_exact']} "
                f"| {row['demand']} ({row['share_pct']}%) | {_format_medians_cell(row['medians'])} |"
            )
        sys.stdout.write('\n'.join(lines) + '\n')
        return 0

    scope = _scope_label(
        profession=profession,
        place=place,
        city=city,
        work_format=work_format,
        eligibility=eligibility,
        level=level,
        lang=lang,
        country=eff_country,
    )
    title = f"{cli['roi_title']} · {scope}" if scope else cli['roi_title']
    summary = Text()
    summary.append(f"{cli['me_skills_label']}: ", style=TEXT_MUTED)
    summary.append(', '.join(skill_label(s) for s in user_skills) + '\n', style='bold #FAFAFA')
    summary.append(
        cli['roi_baseline'].format(
            ready=fmt_count(result['ready_now']),
            exact=fmt_count(result['exact_now']),
            scanned=fmt_count(result['market_total']),
        ),
        style=TEXT_MUTED,
    )
    if result['unlocks_ready_source'] == 'sample':
        summary.append(
            '\n' + say(
                'Sample: {n} of {total} postings (unlocks_ready & salary medians from sample)',
                n=fmt_count(result['sampled']), total=fmt_count(result['market_total']),
            ),
            style=TEXT_MUTED,
        )
    else:
        summary.append(
            '\n' + say('Salary medians: sample of {n} postings', n=fmt_count(result['salary_sample_size'])),
            style=TEXT_MUTED,
        )
    console.print(Panel(summary, title=title, border_style='#27272A'))

    if not items and eff_country != 'kz':
        console.print(f"[{TEXT_MUTED}]{cli['market_no_data'].format(market=country_market_label(eff_country, lang))}[/]")
        return 0

    if not result['skills']:
        console.print(f"[{GREEN}]{cli['vac_all_skills_covered']}[/]")
        return 0

    tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column('#', justify='right', style=TEXT_MUTED)
    tbl.add_column(say('Skill'), style='bold #FAFAFA')
    ready_col = (
        cli['roi_col_ready']
        if result['unlocks_ready_source'] == 'market'
        else f"{cli['roi_col_ready']} ({say('sample {n}', n=result['sampled'])})"
    )
    tbl.add_column(ready_col, justify='right')
    tbl.add_column(cli['roi_col_exact'], justify='right')
    tbl.add_column(cli['roi_col_demand'], justify='right', style=TEXT_MUTED)
    tbl.add_column(f"{cli['roi_col_salary']} ({say('sample {n}', n=result['salary_sample_size'])})")
    for idx, row in enumerate(result['skills'], start=1):
        ready_cell = Text(f"+{row['unlocks_ready']}", style=f'bold {GREEN}' if row['unlocks_ready'] > 0 else TEXT_MUTED)
        exact_cell = Text(f"+{row['unlocks_exact']}", style=AMBER if row['unlocks_exact'] > 0 else TEXT_MUTED)
        sal_str = _format_medians_cell(row['medians'])
        sal_cell = Text(sal_str, style=GREEN if sal_str != '—' else TEXT_MUTED)
        tbl.add_row(
            str(idx),
            markup_escape(row['skill']),
            ready_cell,
            exact_cell,
            f"{row['demand']} ({row['share_pct']}%)",
            sal_cell,
        )
    console.print(tbl)
    console.print(f"[{TEXT_MUTED}]{cli['roi_footnote']}[/]")
    return 0
