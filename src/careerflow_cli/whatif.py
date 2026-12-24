"""`careerflow whatif <skills...>`: before/after skill simulator across the full KZ/RU job market."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Callable, Sequence
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import (
    ELIGIBILITY_VALUES,
    VACANCY_LEVELS,
    WORK_FORMATS,
    CareerFlowClient,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED, fmt_count, skill_label
from careerflow_cli.config import UserConfig, load_config, normalize_country
from careerflow_cli.export import (
    format_vacancy_age,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
)
from careerflow_cli.fit import (
    canonicalize_skill,
    count_or,
    fit_from_match_item,
    normalize_skill,
    resolve_user_skills,
)
from careerflow_cli.i18n import country_market_label, tr_cli
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import (
    PROFESSIONS,
    ProfessionNotFoundError,
    format_professions,
    normalize_place,
    profession_value,
    resolve_professions,
)
from careerflow_cli.searches import vacancy_id
from careerflow_cli.vacancies_store import save_last_vacancies

TOP_UNLOCKED_LIMIT = 15


def parse_added_skills(raw_tokens: Sequence[str]) -> list[str]:
    """Parse `+pytorch +airflow` or `pytorch, airflow` into deduplicated canonical skill labels."""
    out: list[str] = []
    seen: set[str] = set()
    for token in raw_tokens:
        for chunk in str(token).replace(';', ',').split(','):
            clean = chunk.strip().lstrip('+').strip()
            if not clean:
                continue
            canon = canonicalize_skill(clean)
            norm = normalize_skill(canon)
            if not norm or norm in seen:
                continue
            seen.add(norm)
            out.append(skill_label(canon))
    return out


def _extract_counts(match_data: dict[str, Any]) -> dict[str, int]:
    counts = match_data.get('counts')
    raw: dict[str, Any] = counts if isinstance(counts, dict) else {}
    exact = int(raw.get('exact') or 0)
    one = int(raw.get('one') or 0)
    almost = int(raw.get('almost') or 0)
    total_open = int(raw.get('all') or match_data.get('total') or 0)
    matched = count_or(match_data, 'total', exact + one)
    return {
        'all': total_open,
        'exact': exact,
        'missing_1': one,
        'missing_2_3': almost,
        'ready': exact + one,
        'matched': matched,
    }


def _norm_choice(raw: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if raw is None or not str(raw).strip():
        return None
    val = str(raw).strip().lower()
    if val in allowed:
        return val
    raise ValueError(f'Invalid {field} "{raw}". Allowed: {", ".join(allowed)}.')


async def tool_what_if_skills(
    client: CareerFlowClient,
    *,
    add_skills: list[str] | str,
    skills: list[str] | str | None = None,
    profession: str | None = None,
    place: str | None = None,
    city: str | None = None,
    work_format: str | None = None,
    eligibility: str | None = None,
    level: str | None = None,
    country: str = 'KZ',
    missing_max: int = 1,
    limit: int = 10,
    compact_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """MCP tool: simulate adding skills to your stack via two server `/market/vacancies/match` calls."""
    resolved_country = normalize_country(country)
    raw_base = [skills] if isinstance(skills, str) else (list(skills) if skills is not None else None)
    if raw_base is not None:
        base_skills = parse_added_skills(raw_base)
    else:
        cfg = load_config()
        base_skills = await resolve_user_skills(None, client, cfg)
    if not base_skills:
        raise ValueError('No baseline skills provided or saved. Pass `skills` (e.g. ["python", "sql"]).')

    raw_add = [add_skills] if isinstance(add_skills, str) else list(add_skills or [])
    requested = parse_added_skills(raw_add)
    if not requested:
        raise ValueError('Provide at least one skill in `add_skills` (e.g. ["pytorch", "airflow"]).')

    base_norms = {normalize_skill(canonicalize_skill(s)) for s in base_skills}
    added_skills: list[str] = []
    already_have: list[str] = []
    for sk in requested:
        if normalize_skill(canonicalize_skill(sk)) in base_norms:
            already_have.append(sk)
        else:
            added_skills.append(sk)
    if not added_skills:
        raise ValueError(f'All requested add_skills are already in the baseline stack ({", ".join(already_have)}).')

    clamped_missing = max(0, min(3, int(missing_max)))
    clamped_limit = max(1, min(25, int(limit)))

    professions: list[str] = []
    if profession and str(profession).strip():
        try:
            professions = resolve_professions([str(profession).strip()])
        except ProfessionNotFoundError as err:
            raise ValueError(f'Unknown profession "{profession}". Valid professions: {", ".join(PROFESSIONS)}.') from err
    prof_param = profession_value(professions)
    resolved_place = normalize_place(place) if place else None
    resolved_city = normalize_city(city)
    resolved_fmt = _norm_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _norm_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    validate_eligibility_for_country(resolved_elig, resolved_country)
    resolved_level = _norm_choice(level, VACANCY_LEVELS, 'level')

    combined = [*base_skills, *added_skills]
    before_data, after_data = await asyncio.gather(
        client.market_vacancies_match_all(
            skills=base_skills,
            profession=prof_param,
            place=resolved_place,
            level=resolved_level,
            city=resolved_city,
            work_format=resolved_fmt,
            eligibility=resolved_elig,
            country=resolved_country,
            missing_max=clamped_missing,
            sort='fit',
            limit=50,
            max_pages=2,
            fresh=False,
        ),
        client.market_vacancies_match_all(
            skills=combined,
            unlocked_by=added_skills,
            profession=prof_param,
            place=resolved_place,
            level=resolved_level,
            city=resolved_city,
            work_format=resolved_fmt,
            eligibility=resolved_elig,
            country=resolved_country,
            missing_max=clamped_missing,
            sort='fit',
            limit=50,
            max_pages=2,
            fresh=False,
        ),
    )

    before_counts = _extract_counts(before_data)
    after_counts = _extract_counts(after_data)
    delta = {
        'exact': after_counts['exact'] - before_counts['exact'],
        'ready': after_counts['ready'] - before_counts['ready'],
        'matched': after_counts['matched'] - before_counts['matched'],
    }
    # The server lists only what the new skills unlock; the comparison is for one that does not know `unlocked_by` yet.
    before_ids = {vacancy_id(item) for item in (before_data.get('items') or []) if vacancy_id(item)}
    unlocked_raw = [
        item for item in (after_data.get('items') or [])
        if vacancy_id(item) not in before_ids
    ][:clamped_limit]

    unlocked: list[dict[str, Any]] = []
    for item in unlocked_raw:
        fit = fit_from_match_item(item, combined)
        if compact_fn is not None:
            row = compact_fn(item)
            row['fit'] = {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)}
        else:
            row = {
                'title': str(item.get('title') or ''),
                'url': str(item.get('url') or ''),
                'source': source_name(item.get('source'), url=item.get('url'), country=resolved_country),
                'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)},
            }
            if item.get('company'):
                row['company'] = str(item['company'])
        unlocked.append(row)

    return {
        'country': resolved_country.upper(),
        'updated': after_data.get('updated') or before_data.get('updated'),
        'professions': professions,
        'missing_max': clamped_missing,
        'base_skills': [skill_label(canonicalize_skill(s)) for s in base_skills],
        'added_skills': added_skills,
        'already_have': already_have,
        'before': before_counts,
        'after': after_counts,
        'delta': delta,
        'unlocked_count_shown': len(unlocked),
        'unlocked_vacancies': unlocked,
    }


def _render_whatif_markdown(payload: dict[str, Any], *, lang: str) -> str:
    market_lbl = country_market_label(str(payload['country']).lower(), lang)
    added_str = ', '.join(f'+{s}' for s in payload['added_skills'])
    say = phrases(lang)
    lines: list[str] = [
        f'# {say("What-if")}: {added_str} · {market_lbl}',
        '',
        f"- **{say('Current skills ({n})', n=len(payload['base_skills']))}:** {', '.join(payload['base_skills'])}",
        f"- **{say('Added')}:** {', '.join(payload['added_skills'])}",
    ]
    if payload.get('professions'):
        lines.append(f"- **{say('Roles')}:** {format_professions(payload['professions'], lang)}")
    if payload.get('updated'):
        lines.append(f"- **{say('Updated')}:** {payload['updated']}")
    lines.append('')
    lines.append('| ' + ' | '.join((say('Metric'), say('Before'), say('After'), say('Delta'))) + ' |')
    lines.append('| --- | ---: | ---: | ---: |')
    b, a, d = payload['before'], payload['after'], payload['delta']
    lines.append(f"| {say('Exact (0 missing)')} | {b['exact']} | **{a['exact']}** | +{d['exact']} |")
    lines.append(f"| {say('Ready (<=1 missing)')} | {b['ready']} | **{a['ready']}** | **+{d['ready']}** |")
    if payload['missing_max'] != 1:
        lines.append(
            f"| {say('Matched (<={n} missing)', n=payload['missing_max'])} | {b['matched']} | **{a['matched']}** | +{d['matched']} |"
        )
    lines.append(f"| {say('Total open')} | {a['all']} | {a['all']} | 0 |")
    lines.append('')

    unlocked = payload.get('unlocked_vacancies') or []
    if unlocked:
        lines.append(f'## {say("Newly Unlocked Vacancies")} ({len(unlocked)})')
        lines.append('')
        lines.append('| ' + ' | '.join(('#', say('Title'), say('Company'), say('Place'), say('Fit'), say('Missing'), say('Source'))) + ' |')
        lines.append('| ---: | --- | --- | --- | ---: | --- | --- |')
        for idx, item in enumerate(unlocked, start=1):
            title = str(item.get('title') or '').replace('|', '\\|')
            url = str(item.get('url') or '')
            t_md = f'[{title}]({url})' if url else title
            comp = str(item.get('company') or '—').replace('|', '\\|')
            place = format_vacancy_place(item, lang=lang).replace('|', '\\|')
            fit = item.get('fit') or {}
            fit_lbl = f"{fit.get('matched', 0)}/{fit.get('total', 0)}"
            miss = ', '.join(skill_label(s) for s in (fit.get('missing') or [])[:3]) or '—'
            src = source_name(item.get('source'), url=url, country=str(payload['country']).lower())
            lines.append(f'| {idx} | {t_md} | {comp} | {place} | {fit_lbl} | {miss} | {src} |')
        lines.append('')
    return '\n'.join(lines)


async def run_whatif(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str = 'kz',
) -> int:
    """Execute `careerflow whatif <skills...>`."""
    cli = tr_cli(lang)
    say = phrases(lang)
    eff_country = normalize_country(country or cfg.country)
    base_skills = await resolve_user_skills(getattr(args, 'skills', None), client, cfg)
    if not base_skills:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] "
            + say(
                'No baseline skills configured. Pass `--skills "python, sql"`, save them with '
                '`careerflow config --skills ...`, or run `careerflow login`.'
            )
        )
        return 2

    requested = parse_added_skills(getattr(args, 'add_skills', None) or ())
    if not requested:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] "
            + say('Provide at least one skill to add, e.g. `careerflow whatif +pytorch +airflow`.')
        )
        return 2

    base_norms = {normalize_skill(canonicalize_skill(s)) for s in base_skills}
    added_skills: list[str] = []
    already_have: list[str] = []
    for sk in requested:
        if normalize_skill(canonicalize_skill(sk)) in base_norms:
            already_have.append(sk)
        else:
            added_skills.append(sk)

    if not added_skills:
        console.print(
            f"[bold #EF4444]{cli['error']}:[/] {say('You already have all specified skills ({skills}).', skills=', '.join(already_have))}"
        )
        return 2

    missing_max = int(getattr(args, 'missing_max', 1))
    if missing_max < 0:
        console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['vac_missing_max_negative']}")
        return 2

    professions = resolve_professions(getattr(args, 'profession', None))
    profession = profession_value(professions)
    place = normalize_place(args.place) if getattr(args, 'place', None) else (cfg.default_place or None)
    city = normalize_city(getattr(args, 'city', None))
    work_format = getattr(args, 'work_format', None)
    eligibility = validate_eligibility_for_country(getattr(args, 'eligibility', None), eff_country)
    level = getattr(args, 'level', None)

    combined_skills = [*base_skills, *added_skills]
    before_data, after_data = await asyncio.gather(
        client.market_vacancies_match_all(
            skills=base_skills,
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            missing_max=missing_max,
            sort='fit',
            limit=50,
            max_pages=2,
            fresh=False,
        ),
        client.market_vacancies_match_all(
            skills=combined_skills,
            unlocked_by=added_skills,
            profession=profession,
            place=place,
            level=level,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            country=eff_country,
            missing_max=missing_max,
            sort='fit',
            limit=50,
            max_pages=2,
            fresh=False,
        ),
    )

    before_counts = _extract_counts(before_data)
    after_counts = _extract_counts(after_data)
    delta = {
        'exact': after_counts['exact'] - before_counts['exact'],
        'ready': after_counts['ready'] - before_counts['ready'],
        'matched': after_counts['matched'] - before_counts['matched'],
    }

    # The server lists only what the new skills unlock; the comparison is for one that does not know `unlocked_by` yet.
    before_ids = {vacancy_id(item) for item in (before_data.get('items') or []) if vacancy_id(item)}
    unlocked_items = [
        item for item in (after_data.get('items') or [])
        if vacancy_id(item) not in before_ids
    ][:TOP_UNLOCKED_LIMIT]
    unlocked_fits = [fit_from_match_item(item, combined_skills) for item in unlocked_items]
    if unlocked_items:
        save_last_vacancies(unlocked_items)

    payload: dict[str, Any] = {
        'country': eff_country.upper(),
        'updated': after_data.get('updated') or before_data.get('updated'),
        'professions': professions,
        'missing_max': missing_max,
        'base_skills': [skill_label(canonicalize_skill(s)) for s in base_skills],
        'added_skills': added_skills,
        'already_have': already_have,
        'before': before_counts,
        'after': after_counts,
        'delta': delta,
        'unlocked_vacancies': [
            {
                **item,
                'fit': {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)},
            }
            for item, fit in zip(unlocked_items, unlocked_fits, strict=True)
        ],
    }

    if getattr(args, 'as_json', False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if getattr(args, 'as_md', False):
        sys.stdout.write(_render_whatif_markdown(payload, lang=lang))
        return 0

    summary = Text()
    summary.append(say('Adding') + ': ', style=TEXT_MUTED)
    summary.append(', '.join(f'+{s}' for s in added_skills) + '\n', style=f'bold {GREEN}')
    if already_have:
        summary.append(say('Already in stack (skipped)') + ': ', style=TEXT_MUTED)
        summary.append(', '.join(already_have) + '\n', style=AMBER)
    if professions:
        summary.append(say('Roles') + ': ', style=TEXT_MUTED)
        summary.append(format_professions(professions, lang) + '\n', style='bold #FAFAFA')
    summary.append(say('Exact (0 missing)') + ': ', style=TEXT_MUTED)
    summary.append(f"{fmt_count(before_counts['exact'])} -> {fmt_count(after_counts['exact'])} ", style='bold #FAFAFA')
    summary.append(f"(+{fmt_count(delta['exact'])})\n", style=f'bold {GREEN}' if delta['exact'] > 0 else TEXT_MUTED)
    summary.append(say('Ready (<=1 missing)') + ': ', style=TEXT_MUTED)
    summary.append(f"{fmt_count(before_counts['ready'])} -> {fmt_count(after_counts['ready'])} ", style='bold #FAFAFA')
    summary.append(f"(+{fmt_count(delta['ready'])})", style=f'bold {GREEN}' if delta['ready'] > 0 else TEXT_MUTED)
    summary.append('  ' + say('of {n} open', n=fmt_count(after_counts['all'])), style=TEXT_MUTED)
    if missing_max != 1:
        summary.append(
            f"\n{say('Matched (<={n} missing)', n=missing_max)}: {fmt_count(before_counts['matched'])} -> "
            f"{fmt_count(after_counts['matched'])} (+{fmt_count(delta['matched'])})",
            style=TEXT_MUTED,
        )

    title = f"{say('What-if')} · {', '.join(f'+{s}' for s in added_skills)} · {country_market_label(eff_country, lang)}"
    console.print(Panel(summary, title=title, border_style='#27272A'))

    if unlocked_items:
        tbl = Table(
            title=f"{say('Newly unlocked vacancies')} ({len(unlocked_items)})",
            border_style='#27272A',
            header_style='bold #A1A1AA',
        )
        tbl.add_column('#', justify='right', style=TEXT_MUTED)
        tbl.add_column(say('Title'), max_width=36)
        tbl.add_column(say('Company'), max_width=18)
        tbl.add_column(say('Lvl'), style=TEXT_MUTED)
        tbl.add_column(say('Place'))
        tbl.add_column(say('Salary'), justify='right')
        tbl.add_column(say('Age'), justify='right', style=TEXT_MUTED)
        tbl.add_column(say('Fit'), justify='right')
        tbl.add_column(say('Missing'), max_width=22, style=TEXT_MUTED)
        tbl.add_column(say('Source'))
        for idx, (item, fit) in enumerate(zip(unlocked_items, unlocked_fits, strict=True), start=1):
            url = str(item.get('url') or '')
            title_str = str(item.get('title') or '')
            tcell = Text(title_str, style=f'link {url}') if url else Text(title_str)
            sal_str = format_vacancy_salary(item)
            scell = Text(sal_str, style=GREEN if sal_str != '—' else TEXT_MUTED)
            fstyle = f'bold {GREEN}' if (fit.total > 0 and len(fit.missing) <= missing_max) else AMBER
            miss_str = ', '.join(skill_label(s) for s in fit.missing[:3]) or '—'
            tbl.add_row(
                str(idx),
                tcell,
                Text(str(item.get('company') or '—')),
                format_vacancy_level(item),
                Text(format_vacancy_place(item, lang=lang)),
                scell,
                format_vacancy_age(item.get('published_at'), lang),
                Text(fit.label, style=fstyle),
                Text(miss_str),
                Text(source_name(item.get('source'), url=url, country=eff_country)),
            )
        console.print(tbl)
        console.print(f"[{TEXT_MUTED}]{cli['vac_open_hint']}[/]")
    return 0
