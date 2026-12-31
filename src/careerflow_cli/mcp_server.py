"""Stdio MCP server (`careerflow mcp`) for Claude Desktop, Cursor, and other MCP clients.

Requires the optional `mcp` extra: `pip install "careerflow-cli[mcp]"` or
`uvx --from "careerflow-cli[mcp]" careerflow mcp`.

Market tools query public, unauthenticated CareerFlow endpoints. When the user has
signed in with `careerflow login`, application tracking tools (`track_application`,
`list_applications`) and `hide_applied` use the stored CLI token. Responses stay
compact and never carry vacancy descriptions; every source, hh included, returns the
same extracted fields (place, work format, level, salary, date, skills and fit).
"""
# pyright: reportInvalidTypeForm=false
# The parameters below take their JSON Schema hints from tables, which a type checker cannot follow.
from __future__ import annotations

import asyncio
import contextlib
import inspect
import os
import sys
from collections import Counter
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Annotated, Any

from careerflow_cli import __version__
from careerflow_cli.api import (
    ELIGIBILITY_VALUES,
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
    ApiError,
    CareerFlowClient,
    junior_part,
    normalize_city,
    server_exclude,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.auth_store import get_token
from careerflow_cli.charts import comparable_since, new_in_week, skill_label
from careerflow_cli.config import COUNTRIES, load_config, normalize_country
from careerflow_cli.export import (
    applied_status_for,
    applied_to_same_job,
    build_applied_map,
    dedupe_vacancies,
    format_vacancy_eligibility,
    format_vacancy_place,
    format_vacancy_salary,
    normalize_vacancy_level,
    parse_exclude_terms,
)
from careerflow_cli.fit import canonicalize_skills, count_or, fit_from_match_item
from careerflow_cli.mcp_extras import (
    city_note,
    tool_get_my_profile,
    tool_saved_searches,
)
from careerflow_cli.me import MIN_SALARY_SAMPLE
from careerflow_cli.professions import (
    ALIASES,
    LANGUAGE_ALIASES,
    LANGUAGES,
    PLACE_VALUES,
    PROFESSIONS,
    ProfessionNotFoundError,
    market_place,
    profession_value,
    resolve_profession,
    resolve_professions,
)
from careerflow_cli.seen_store import (
    DEFAULT_SEEN_BUCKET,
    clear_seen,
    get_seen_keys,
    list_seen_summary,
    normalize_bucket,
    normalize_seen_key,
    unmark_seen,
)
from careerflow_cli.seen_store import mark_seen as store_mark_seen
from careerflow_cli.vacancy_filter import VacancyFilter

MCP_COUNTRIES: tuple[str, ...] = tuple(c.upper() for c in COUNTRIES)
APPLICATION_STATUSES: tuple[str, ...] = ('applied', 'interview', 'offer', 'rejected', 'no_response')
REJECTION_REASONS: tuple[str, ...] = ('skills', 'experience', 'english', 'other', 'unknown')
SEEN_ACTIONS: tuple[str, ...] = ('mark', 'unmark', 'list', 'clear')
SAVED_SEARCH_ACTIONS: tuple[str, ...] = ('list', 'check_new')


def _str_enum_hint(values: tuple[str, ...]) -> Any:
    """Attach JSON Schema `enum` hints to a `str` parameter without breaking case/synonym normalization."""
    try:
        from pydantic import WithJsonSchema
    except ImportError:
        return str
    return Annotated[str, WithJsonSchema({'type': 'string', 'enum': list(values)})]


_CountryParam = _str_enum_hint(MCP_COUNTRIES)
_PlaceParam = _str_enum_hint(PLACE_VALUES)
_LevelParam = _str_enum_hint(VACANCY_LEVELS)
_WorkFormatParam = _str_enum_hint(WORK_FORMATS)
_EligibilityParam = _str_enum_hint(ELIGIBILITY_VALUES)
_SourceParam = _str_enum_hint(VACANCY_SOURCES)
_SeenActionParam = _str_enum_hint(SEEN_ACTIONS)
_SavedSearchActionParam = _str_enum_hint(SAVED_SEARCH_ACTIONS)
_AppStatusParam = _str_enum_hint(APPLICATION_STATUSES)
_RejectionReasonParam = _str_enum_hint(REJECTION_REASONS)


def _format_mcp_profession_error(error: ProfessionNotFoundError) -> str:
    """Format an unknown-profession error for MCP agents without referring to CLI commands."""
    primary_alias: dict[str, str] = {}
    for alias, canonical in (ALIASES | LANGUAGE_ALIASES).items():
        if canonical not in primary_alias:
            primary_alias[canonical] = alias
    catalog = ', '.join(
        f'{primary_alias[p]}={p}' if p in primary_alias else p
        for p in PROFESSIONS + LANGUAGES
    )
    hint = f" Did you mean: {', '.join(error.suggestions)}?" if error.suggestions else ''
    return f"Unknown profession '{error.query}'.{hint} Valid aliases and names: {catalog}."


MCP_INSTALL_HINT = (
    'The optional `mcp` package is required for `careerflow mcp`.\n'
    'Install it with: uv tool install "careerflow-cli[mcp]" '
    'or run directly via: uvx --from "careerflow-cli[mcp]" careerflow mcp'
)


def _normalize_optional_choice(value: str | None, allowed: tuple[str, ...], label: str) -> str | None:
    if value is None or not str(value).strip():
        return None
    clean = str(value).strip().lower()
    if clean not in allowed:
        raise ValueError(f'Invalid {label} "{value}". Allowed: {", ".join(allowed)}.')
    return clean


def _compact_vacancy(
    item: dict[str, Any],
    *,
    applied_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Serialize one vacancy compactly without its description; all sources return the same fields."""
    raw_source = str(item.get('source') or '').strip().lower()
    clean_company = str(item.get('company') or '').strip()
    base: dict[str, Any] = {
        'title': str(item.get('title') or ''),
        'url': str(item.get('url') or ''),
        'source': raw_source or 'unknown',
    }
    if clean_company:
        base['company'] = clean_company
    app_status = applied_status_for(item, applied_map) if applied_map else None
    if app_status:
        base['applied_status'] = app_status
    elif same_job := applied_to_same_job(item, applied_map):
        base['applied_to_same_job'] = same_job

    out = dict(base)
    if item.get('profession'):
        out['profession'] = str(item['profession'])
    lvl = normalize_vacancy_level(item)
    if lvl:
        out['level'] = lvl
    out['place'] = format_vacancy_place(item, lang='en', every_city=True)
    if item.get('work_format'):
        out['work_format'] = str(item['work_format'])
    elig = format_vacancy_eligibility(item, lang='en')
    if elig:
        out['eligibility'] = str(item.get('eligibility'))
    sal = format_vacancy_salary(item)
    if sal != '—':
        out['salary'] = sal
        if item.get('salary_period'):
            out['salary_period'] = str(item['salary_period']).strip().lower()
    if item.get('published_at'):
        pub_raw = str(item['published_at']).strip()
        out['published_at'] = pub_raw[:10] if len(pub_raw) >= 10 else pub_raw
    skills = [skill_label(str(s)) for s in (item.get('skills') or [])[:8] if str(s).strip()]
    if skills:
        out['skills'] = skills
    return out


def _aggregate_sources(items: list[dict[str, Any]], *, country: str | None = None) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for item in items:
        src = str(item.get('source') or 'unknown').strip().lower()
        label = source_name(src, url=item.get('url'), country=item.get('location_country') or country) or src
        counts[label] += 1
    return dict(counts.most_common())


def _format_server_sources(raw: dict[str, Any], *, country: str | None = None) -> dict[str, int]:
    return {
        source_name(str(k), country=country): int(v)
        for k, v in raw.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0
    }


def _extract_server_aggregates(data: dict[str, Any], *, country: str | None = None) -> dict[str, Any]:
    agg: dict[str, Any] = {}
    raw_sources = data.get('sources')
    if isinstance(raw_sources, dict):
        agg['sources'] = _format_server_sources(raw_sources, country=country)
    raw_with_salary = data.get('with_salary')
    if isinstance(raw_with_salary, int) and not isinstance(raw_with_salary, bool):
        agg['with_salary'] = int(raw_with_salary)
    return agg


async def tool_market_overview(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    place: str | None = None,
    level: str | None = None,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Read-only snapshot of Kazakhstan or Russia IT job market (open counts, sources, top professions and skills)."""
    resolved_country = normalize_country(country)
    resolved_prof = resolve_profession(profession) if profession and profession.strip() else None
    resolved_place = market_place(place, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')

    data = await client.market_history(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        country=resolved_country,
        days=30,
    )
    snap = data.get('snapshot') or {}
    series = list(data.get('series') or [])
    in_country = int(snap.get('country') or 0)
    result: dict[str, Any] = {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'scope': {
            'country': resolved_country.upper(),
            'profession': resolved_prof,
            'place': resolved_place,
            'level': resolved_level,
        },
        'open': int(snap.get('open') or 0),
        'in_country': in_country,
        'remote': int(snap.get('remote') or 0),
        'new_7d': new_in_week(series),
        'sources': {
            source_name(k, country=resolved_country): int(v)
            for k, v in (snap.get('sources') or {}).items()
            if isinstance(v, (int, float)) and int(v) > 0
        },
        'top_skills': [
            {
                'skill': skill_label(str(s.get('skill') or '')),
                'share_pct': round(float(s.get('share') or 0.0) * 100.0, 1),
            }
            for s in (data.get('skills') or [])[:10]
        ],
    }
    if not resolved_prof:
        comparable = comparable_since([str(row.get('day')) for row in series], data.get('compared_from')) is not None  # else 0 says nothing
        result['top_professions'] = [
            {
                'profession': str(p.get('profession') or ''),
                'open': int(p.get('open') or 0),
                'change': int(p.get('change') or 0) if comparable else None,
            }
            for p in (data.get('professions') or [])[:10]
        ]
    return result


async def _load_applied_map_for_mcp(
    client: CareerFlowClient,
    *,
    required: bool = False,
) -> dict[str, str]:
    if not client.is_authenticated:
        if required:
            raise ValueError('Authentication required. Ask the user to run `careerflow login` in their terminal first.')
        return {}
    try:
        apps_data = await client.list_applications(fresh=True)
    except ApiError:
        if required:
            raise
        return {}
    return build_applied_map(list(apps_data.get('items') or []))


def _compact_application(item: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        'id': str(item.get('id') or ''),
        'title': str(item.get('title') or ''),
        'url': str(item.get('url') or ''),
        'status': str(item.get('status') or ''),
    }
    clean_company = str(item.get('company') or '').strip()
    if clean_company:
        out['company'] = clean_company
    if item.get('note'):
        out['note'] = str(item['note'])
    if item.get('reason'):
        out['reason'] = str(item['reason'])
    if item.get('updated_at'):
        out['updated_at'] = str(item['updated_at'])
    return out


async def tool_search_vacancies(
    client: CareerFlowClient,
    *,
    profession: str | list[str] | None = None,
    city: str | None = None,
    work_format: str | None = None,
    eligibility: str | None = None,
    level: str | None = None,
    query: str | None = None,
    salary_only: bool = False,
    min_salary: str | None = None,
    exclude: str | None = None,
    since: str | None = None,
    dedupe: bool = False,
    place: str | None = None,
    source: str | None = None,
    country: str = 'KZ',
    limit: int = 20,
    exclude_seen: bool = True,
    mark_seen: bool = False,
    seen_bucket: str = DEFAULT_SEEN_BUCKET,
    hide_applied: bool = False,
    seen_path: Path | None = None,
) -> dict[str, Any]:
    """Search live IT vacancies open to candidates in Kazakhstan or Russia with compact, description-free output."""
    resolved_country = normalize_country(country)
    resolved_prof = profession_value(resolve_professions(profession))
    resolved_place = market_place(place, resolved_country)
    resolved_city = normalize_city(city)
    resolved_fmt = _normalize_optional_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _normalize_optional_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    validate_eligibility_for_country(resolved_elig, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    resolved_src = _normalize_optional_choice(source, VACANCY_SOURCES, 'source')
    resolved_bucket = normalize_bucket(seen_bucket)
    clamped = max(1, min(int(limit), 50))
    clean_q = query.strip()[:100] if query and query.strip() else None
    wanted = VacancyFilter.parse(
        resolved_country,
        eligibility=resolved_elig,
        since=since,
        min_salary=min_salary,
        exclude=exclude,
        salary_only=salary_only,
    )

    applied_map = await _load_applied_map_for_mcp(client, required=hide_applied)
    seen_keys = get_seen_keys(resolved_bucket, path=seen_path) if exclude_seen else set()
    # The server filters by salary and exclusions; only a list longer than it accepts is finished here.
    unsent_exclude = parse_exclude_terms(server_exclude(exclude)) != parse_exclude_terms(exclude)
    has_client_filter = bool(dedupe or unsent_exclude)
    seen_skipped = 0
    applied_skipped = 0

    def keep(item: dict[str, Any]) -> bool:
        nonlocal seen_skipped, applied_skipped
        if not wanted.apply([item]):
            return False
        if seen_keys and normalize_seen_key(item) in seen_keys:
            seen_skipped += 1
            return False
        if hide_applied and applied_status_for(item, applied_map):
            applied_skipped += 1
            return False
        return True

    data = await client.market_vacancies_all(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        city=resolved_city,
        work_format=resolved_fmt,
        q=clean_q,
        source=resolved_src,
        **wanted.query(),
        limit=clamped * 2 if dedupe else clamped,
        item_filter=keep if wanted.active or seen_keys or (hide_applied and applied_map) else None,
    )
    items = list(data.get('items') or [])
    deduped_skipped = 0
    if dedupe:
        items, deduped_skipped = dedupe_vacancies(items, country=resolved_country)
    items = items[:clamped]

    marked_seen = 0
    if mark_seen and items:
        marked_seen, _ = store_mark_seen(items, bucket=resolved_bucket, path=seen_path)

    page_with_salary = sum(1 for i in items if i.get('salary_min') or i.get('salary_max'))
    page_aggregates: dict[str, Any] = {
        'sources': _aggregate_sources(items, country=resolved_country),
        'with_salary': page_with_salary,
    }
    aggregates = {} if has_client_filter else _extract_server_aggregates(data, country=resolved_country)
    filters: dict[str, Any] = {
        'seen_skipped': seen_skipped,
        'seen_bucket': resolved_bucket,
    }
    if hide_applied:
        filters['applied_skipped'] = applied_skipped
    if mark_seen:
        filters['marked_seen'] = marked_seen
    if dedupe:
        filters['deduped_skipped'] = deduped_skipped
    return {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'total': int(data.get('total') or len(items)),
        'returned': len(items),
        'aggregates': aggregates,
        'page_aggregates': page_aggregates,
        'filters': filters,
        'items': [_compact_vacancy(item, applied_map=applied_map) for item in items],
        **city_note(city, resolved_country, int(data.get('total') or 0)),
    }


async def tool_top_skills(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    place: str | None = None,
    level: str | None = None,
    country: str = 'KZ',
    limit: int = 15,
) -> dict[str, Any]:
    """Return top in-demand skills with vacancy share (%) and estimated open counts."""
    resolved_country = normalize_country(country)
    resolved_prof = resolve_profession(profession) if profession and profession.strip() else None
    resolved_place = market_place(place, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    clamped = max(1, min(int(limit), 30))

    data = await client.market_history(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        country=resolved_country,
        days=30,
    )
    snap = data.get('snapshot') or {}
    open_total = int(snap.get('open') or 0)
    skills_out = []
    for entry in (data.get('skills') or [])[:clamped]:
        share = float(entry.get('share') or 0.0)
        count = entry.get('count')
        open_est = int(count) if isinstance(count, (int, float)) else round(share * open_total)
        skills_out.append({
            'skill': skill_label(str(entry.get('skill') or '')),
            'share_pct': round(share * 100.0, 1),
            'open': open_est,
        })
    return {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'place': resolved_place,
        'level': resolved_level,
        'open_vacancies': open_total,
        'skills': skills_out,
    }


def _percent(share: float | None) -> float | None:
    return None if share is None else round(float(share) * 100, 1)


def _salary_groups(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            'currency': str(g.get('currency') or ''),
            'period': str(g.get('period') or 'month'),
            'p25': g.get('p25'),
            'median': g.get('median'),
            'p75': g.get('p75'),
            'count': int(g.get('count') or 0),
        }
        for g in (data.get('groups') or [])
    ]


def _level_salaries(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Every level's open count and salaries; empty when one level was asked for or the server is older."""
    return [
        {
            'level': row.get('level'),
            'open': int(row.get('open') or 0),
            'with_salary': int(row.get('with_salary') or 0),
            'groups': _salary_groups(row),
        }
        for row in (data.get('levels') or [])
    ]


async def tool_salary_stats(
    client: CareerFlowClient,
    *,
    profession: str,
    place: str | None = None,
    level: str | None = None,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Return monthly salary percentiles (p25, median, p75) separated by currency for a profession."""
    resolved_country = normalize_country(country)
    resolved_prof = resolve_profession(profession)
    resolved_place = market_place(place, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')

    data = await client.market_salaries(
        resolved_prof,
        place=resolved_place,
        level=resolved_level,
        country=resolved_country,
    )
    return {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'place': resolved_place,
        'level': resolved_level,
        'total_open': int(data.get('open') or data.get('total') or 0),
        'with_salary': int(data.get('with_salary') or 0),
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'groups': _salary_groups(data),
        'levels': _level_salaries(data),
    }


async def tool_skill_brief(client: CareerFlowClient, *, skill: str, country: str = 'KZ', lang: str = 'en') -> dict[str, Any]:
    """One skill on the market: demand, pay in total and by level, who asks for it, along with what, and free courses."""
    resolved_country = normalize_country(country)
    asked = (skill or '').strip()
    if not asked:
        raise ValueError('`skill` is required.')
    if ',' in asked:
        raise ValueError('Pass one skill at a time.')
    try:
        data = await client.market_skill(asked, country=resolved_country)
    except ApiError as error:
        if error.status_code != 404 or error.kind == 'not_offered':
            raise
        raise ValueError(f'Unknown skill: "{asked[:60]}". Pass one skill name, e.g. "python", "k8s" or "power bi".') from None
    try:
        courses = (await client.skill_courses(str(data.get('skill') or asked), lang=lang)).get('items')
    except ApiError:
        courses = None  # the market of the skill is worth having without them
    return {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'skill': data.get('skill'),
        'open': int(data.get('open') or 0),
        'share_pct': _percent(data.get('share')),
        'in_country': int(data.get('in_country') or 0),
        'remote': int(data.get('remote') or 0),
        'new_7d': data.get('new_7d'),
        'junior_open': int(data.get('junior') or 0),
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'with_salary': int(data.get('with_salary') or 0),
        'salaries': _salary_groups(data),
        'levels': _level_salaries(data),
        'professions': [
            {'profession': row.get('profession'), 'open': int(row.get('open') or 0), 'share_pct': _percent(row.get('share'))}
            for row in data.get('professions') or []
        ],
        'asked_with': [
            {'skill': row.get('skill'), 'open': int(row.get('open') or 0), 'share_pct': _percent(row.get('share'))}
            for row in data.get('with') or []
        ],
        'free_courses': courses,
        'shares_note': 'share_pct: of all open vacancies; in professions, of that profession\'s own; in asked_with, of the '
                       'vacancies that ask for this skill.',
    }


async def tool_compare_professions(
    client: CareerFlowClient,
    *,
    professions: list[str],
    place: str | None = None,
    level: str | None = None,
    country: str = 'KZ',
) -> dict[str, Any]:
    """Compare 2 to 6 IT professions side by side (open counts, 7d new, juniors, salaries, sources, skills)."""
    resolved_country = normalize_country(country)
    if not professions or len(professions) < 2:
        raise ValueError('Provide at least two professions to compare (e.g. ["da", "ds", "de"]).')
    resolved_profs: list[str] = []
    for raw in professions:
        canon = resolve_profession(raw)
        if canon not in resolved_profs:
            resolved_profs.append(canon)
    if len(resolved_profs) > 6:
        raise ValueError(f'Provide at most 6 professions to compare, got {len(resolved_profs)}.')
    if len(resolved_profs) < 2:
        raise ValueError('Provide at least two distinct professions to compare.')

    resolved_place = market_place(place, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')

    histories, salaries, juniors = await asyncio.gather(
        asyncio.gather(*(
            client.market_history(
                profession=p,
                place=resolved_place,
                level=resolved_level,
                country=resolved_country,
                days=30,
            )
            for p in resolved_profs
        )),
        asyncio.gather(*(
            client.market_salaries(
                p,
                place=resolved_place,
                level=resolved_level,
                country=resolved_country,
            )
            for p in resolved_profs
        )),
        client.market_juniors(country=resolved_country),
    )
    junior_by_prof = {
        str(row.get('profession') or ''): row for row in (juniors.get('professions') or [])
    }

    rows: list[dict[str, Any]] = []
    for prof, hist, sal in zip(resolved_profs, histories, salaries, strict=True):
        snap = hist.get('snapshot') or {}
        junior_open, junior_share = junior_part(junior_by_prof.get(prof), sal)
        in_country = int(snap.get('country') or 0)
        rows.append({
            'profession': prof,
            'open': int(snap.get('open') or 0),
            'in_country': in_country,
            'remote': int(snap.get('remote') or 0),
            'new_7d': new_in_week(hist.get('series')),
            # The junior count covers the whole market, so it is left out next to filtered numbers.
            **({} if resolved_place or resolved_level else {
                'junior_open': junior_open,
                'junior_share_pct': None if junior_share is None else round(junior_share * 100.0, 1),
            }),
            'with_salary': int(sal.get('with_salary') or 0),
            'salaries': [
                {
                    'currency': g.get('currency'),
                    'period': str(g.get('period') or 'month'),
                    'p25': g.get('p25'),
                    'median': g.get('median'),
                    'p75': g.get('p75'),
                    'count': int(g.get('count') or 0),
                }
                for g in (sal.get('groups') or [])
            ],
            'sources': {
                source_name(k, country=resolved_country): int(v)
                for k, v in (snap.get('sources') or {}).items()
                if isinstance(v, (int, float)) and int(v) > 0
            },
            'top_skills': [skill_label(str(s.get('skill') or '')) for s in (hist.get('skills') or [])[:5]],
        })
    updated = next((h.get('updated') for h in histories if h.get('updated')), None)
    return {
        'updated': updated,
        'country': resolved_country.upper(),
        'place': resolved_place,
        'level': resolved_level,
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'professions': rows,
    }


async def tool_match_skills_to_vacancies(
    client: CareerFlowClient,
    *,
    skills: list[str] | None = None,
    profession: str | list[str] | None = None,
    place: str | None = None,
    city: str | None = None,
    work_format: str | None = None,
    eligibility: str | None = None,
    level: str | None = None,
    since: str | None = None,
    min_salary: str | None = None,
    exclude: str | None = None,
    dedupe: bool = False,
    country: str = 'KZ',
    missing_max: int | None = 1,
    limit: int = 20,
    exclude_seen: bool = True,
    mark_seen: bool = False,
    seen_bucket: str = DEFAULT_SEEN_BUCKET,
    hide_applied: bool = False,
    seen_path: Path | None = None,
    config_file: Path | None = None,
) -> dict[str, Any]:
    """Match a candidate's skills (or saved profile/config skills) against open vacancies."""
    resolved_country = normalize_country(country)
    clean_skills = canonicalize_skills([str(s).strip() for s in (skills or []) if str(s).strip()])
    if not clean_skills:
        if client.is_authenticated:
            from careerflow_cli.personal import extract_profile_skills

            with contextlib.suppress(ApiError):
                clean_skills = canonicalize_skills(await extract_profile_skills(client))
        if not clean_skills:
            clean_skills = canonicalize_skills(list(load_config(config_file).skills))
    if not clean_skills:
        raise ValueError(
            'No skills provided and no saved profile skills found. Pass `skills` explicitly (e.g. ["python", "sql"]).'
        )
    if missing_max is not None and missing_max < 0:
        raise ValueError('missing_max must be >= 0.')

    resolved_prof = profession_value(resolve_professions(profession))
    resolved_place = market_place(place, resolved_country)
    resolved_city = normalize_city(city)
    resolved_fmt = _normalize_optional_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _normalize_optional_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    validate_eligibility_for_country(resolved_elig, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    wanted = VacancyFilter.parse(
        resolved_country, eligibility=resolved_elig, since=since, min_salary=min_salary, exclude=exclude
    )
    resolved_bucket = normalize_bucket(seen_bucket)
    clamped_limit = max(1, min(int(limit), 25))
    applied_map = await _load_applied_map_for_mcp(client, required=hide_applied)
    seen_keys = get_seen_keys(resolved_bucket, path=seen_path) if exclude_seen else set()

    seen_skipped = 0
    applied_skipped = 0

    def _keep_item(item: dict[str, Any]) -> bool:
        nonlocal seen_skipped, applied_skipped
        if not wanted.apply([item]):
            return False
        if exclude_seen and seen_keys:
            key = normalize_seen_key(item)
            if key and key in seen_keys:
                seen_skipped += 1
                return False
        if hide_applied and applied_map and applied_status_for(item, applied_map):
            applied_skipped += 1
            return False
        return True

    use_filter = bool(
        wanted.active
        or (exclude_seen and seen_keys)
        or (hide_applied and applied_map)
    )
    fetch_target = min(clamped_limit * 2, 50) if dedupe else clamped_limit
    data = await client.market_vacancies_match_all(
        skills=clean_skills,
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        city=resolved_city,
        work_format=resolved_fmt,
        **wanted.query(),
        missing_max=missing_max,
        sort='fit',
        limit=fetch_target,
        item_filter=_keep_item if use_filter else None,
    )
    items = list(data.get('items') or [])
    deduped_skipped = 0
    if dedupe:
        items, deduped_skipped = dedupe_vacancies(items, country=resolved_country)
    items = items[:clamped_limit]
    counts = dict(data.get('counts') or {})
    missing_0 = int(counts.get('exact') or 0)
    missing_1 = int(counts.get('one') or 0)
    missing_2_3 = int(counts.get('almost') or 0)
    ready_count = missing_0 + missing_1
    total_open = int(counts.get('all') or data.get('total') or len(items))
    matched_count = count_or(data, 'total', len(items))

    marked_seen = 0
    if mark_seen and items:
        marked_seen, _ = store_mark_seen(items, bucket=resolved_bucket, path=seen_path)

    out_items: list[dict[str, Any]] = []
    for item in items:
        fit = fit_from_match_item(item, clean_skills)
        compact = _compact_vacancy(item, applied_map=applied_map)
        compact['fit'] = {
            'matched': fit.matched,
            'total': fit.total,
            'missing': [skill_label(s) for s in fit.missing],
        }
        out_items.append(compact)

    top_missing_out = [
        {
            'skill': skill_label(str(row.get('skill') or '')),
            'count': int(row.get('count') or 0),
            'only_missing': int(row.get('only_missing') or 0),
        }
        for row in (data.get('top_missing') or [])[:8]
        if str(row.get('skill') or '').strip()
    ]

    page_with_salary = sum(1 for i in items if i.get('salary_min') or i.get('salary_max'))
    page_aggregates: dict[str, Any] = {
        'sources': _aggregate_sources(items, country=resolved_country),
        'with_salary': page_with_salary,
    }
    aggregates: dict[str, Any] = {
        'top_missing_skills': top_missing_out,
        **({} if dedupe else _extract_server_aggregates(data, country=resolved_country)),
    }
    filters: dict[str, Any] = {
        'seen_skipped': seen_skipped,
        'seen_bucket': resolved_bucket,
    }
    if hide_applied:
        filters['applied_skipped'] = applied_skipped
    if mark_seen:
        filters['marked_seen'] = marked_seen
    if dedupe:
        filters['deduped_skipped'] = deduped_skipped

    return {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'skills': clean_skills,
        'counts': {
            'all': int(counts.get('all') or 0),
            'missing_0': missing_0,
            'missing_1': missing_1,
            'missing_2_3': missing_2_3,
        },
        'total_open': total_open,
        'ready_count': ready_count,
        'matched_count': matched_count,
        'missing_max': missing_max,
        'aggregates': aggregates,
        'page_aggregates': page_aggregates,
        'filters': filters,
        'items': out_items,
        **city_note(city, resolved_country, matched_count),
    }


async def tool_manage_seen(
    *,
    action: str = 'list',
    urls: list[str] | None = None,
    bucket: str | None = None,
    limit: int = 50,
    seen_path: Path | None = None,
) -> dict[str, Any]:
    """Manage local seen-vacancy buckets so agents do not repeat already shown postings."""
    act = str(action or 'list').strip().lower()
    if act not in SEEN_ACTIONS:
        raise ValueError(f'Invalid action "{action}". Allowed: {", ".join(SEEN_ACTIONS)}.')
    if act == 'list':
        return {'action': 'list', **list_seen_summary(bucket=bucket, limit=limit, path=seen_path)}
    if act == 'clear':
        cleared = clear_seen(bucket=bucket, path=seen_path)
        return {'action': 'clear', 'cleared': cleared, 'total_cleared': sum(cleared.values())}
    clean_urls = [str(u).strip() for u in (urls or []) if str(u).strip()]
    if not clean_urls:
        raise ValueError(f'Provide at least one vacancy URL in `urls` for action="{act}".')
    resolved_bucket = normalize_bucket(bucket)
    if act == 'mark':
        added, total = store_mark_seen(clean_urls, bucket=resolved_bucket, path=seen_path)
        return {'action': 'mark', 'bucket': resolved_bucket, 'added': added, 'total_in_bucket': total}
    removed, remaining = unmark_seen(clean_urls, bucket=resolved_bucket, path=seen_path)
    return {'action': 'unmark', 'bucket': resolved_bucket, 'removed': removed, 'total_in_bucket': remaining}


async def tool_track_application(
    client: CareerFlowClient,
    *,
    url: str | None = None,
    application_id: str | None = None,
    status: str | None = None,
    note: str | None = None,
    reason: str | None = None,
    mark_seen: bool = True,
    seen_bucket: str = DEFAULT_SEEN_BUCKET,
    seen_path: Path | None = None,
) -> dict[str, Any]:
    """Track a vacancy application or update an existing application's status (requires `careerflow login`)."""
    if not client.is_authenticated:
        raise ValueError('Authentication required. Ask the user to run `careerflow login` in their terminal first.')
    from careerflow_cli.personal import _match_id_prefix, _submit_imported_application

    explicit_status = _normalize_optional_choice(status, APPLICATION_STATUSES, 'status')
    resolved_reason = _normalize_optional_choice(reason, REJECTION_REASONS, 'reason')
    clean_url = str(url).strip() if url and str(url).strip() else None
    clean_app_id = str(application_id).strip() if application_id and str(application_id).strip() else None
    clean_note = str(note).strip() if note is not None and str(note).strip() else None

    if not clean_url and not clean_app_id:
        raise ValueError('Provide either a vacancy `url` (https://...) or an existing `application_id`.')

    resolved_bucket = normalize_bucket(seen_bucket)

    if clean_app_id:
        apps_data = await client.list_applications(fresh=True)
        target = _match_id_prefix(list(apps_data.get('items') or []), clean_app_id, lang='en')
        changes: dict[str, Any] = {}
        if explicit_status is not None:
            changes['status'] = explicit_status
        if clean_note is not None:
            changes['note'] = clean_note
        if resolved_reason is not None:
            changes['reason'] = resolved_reason
        if changes:
            updated = await client.update_application(str(target['id']), changes)
        else:
            updated = target
        target_url = str(updated.get('url') or target.get('url') or clean_url or '')
        marked = False
        if mark_seen and target_url:
            added, _ = store_mark_seen([target_url], bucket=resolved_bucket, path=seen_path)
            marked = added > 0
        return {
            'created': False,
            'updated': bool(changes),
            'marked_seen': marked,
            'seen_bucket': resolved_bucket if mark_seen else None,
            'application': _compact_application(updated),
        }

    assert clean_url is not None
    if not clean_url.startswith(('http://', 'https://')):
        raise ValueError('`url` must start with http:// or https://.')

    imported = await client.import_application(clean_url)
    item, created = await _submit_imported_application(client, imported, clean_url, explicit_status or 'applied', clean_note)
    updated_flag = False
    if not created and item.get('id'):
        changes = {}
        if explicit_status is not None and item.get('status') != explicit_status:
            changes['status'] = explicit_status
        if clean_note is not None and item.get('note') != clean_note:
            changes['note'] = clean_note
        if resolved_reason is not None and item.get('reason') != resolved_reason:
            changes['reason'] = resolved_reason
        if changes:
            item = await client.update_application(str(item['id']), changes)
            updated_flag = True
    elif created and resolved_reason is not None and item.get('id'):
        item = await client.update_application(str(item['id']), {'reason': resolved_reason})

    marked = False
    if mark_seen:
        added, _ = store_mark_seen([str(item.get('url') or clean_url)], bucket=resolved_bucket, path=seen_path)
        marked = added > 0

    return {
        'created': created,
        'updated': updated_flag,
        'marked_seen': marked,
        'seen_bucket': resolved_bucket if mark_seen else None,
        'application': _compact_application(item),
    }


async def tool_list_applications(
    client: CareerFlowClient,
    *,
    status: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """List the signed-in user's tracked job applications and funnel summary (requires `careerflow login`)."""
    if not client.is_authenticated:
        raise ValueError('Authentication required. Ask the user to run `careerflow login` in their terminal first.')
    resolved_status = _normalize_optional_choice(status, APPLICATION_STATUSES, 'status')
    clamped = max(1, min(int(limit), 100))

    data = await client.list_applications(fresh=True)
    items = list(data.get('items') or [])
    if resolved_status:
        items = [i for i in items if i.get('status') == resolved_status]
    summary = data.get('summary') or {}
    return {
        'total': len(items),
        'summary': {
            'total': int(summary.get('total', len(items))),
            'reached': summary.get('reached') or {},
            'answer_rate': summary.get('answer_rate'),
            'missing_in_rejections': (summary.get('missing_in_rejections') or [])[:5],
        },
        'items': [_compact_application(i) for i in items[:clamped]],
    }


def _safe_tool(fn: Callable[..., Any]) -> Callable[..., Any]:
    async def wrapper(*args: Any, **kwargs: Any) -> dict[str, Any]:
        try:
            return await fn(*args, **kwargs)
        except ProfessionNotFoundError as error:
            return {'error': _format_mcp_profession_error(error)}
        except (ValueError, ApiError) as error:
            return {'error': str(error)}

    return wrapper


def _load_mcp_server_class() -> Any:
    """Import MCPServer (mcp>=2) or FastMCP (mcp 1.x), raising a clear install hint if absent."""
    try:
        from mcp.server.mcpserver import MCPServer
        return MCPServer
    except ImportError:
        pass
    try:
        from mcp.server.fastmcp import FastMCP  # pyright: ignore[reportAttributeAccessIssue]
        return FastMCP
    except ImportError as error:
        raise ImportError(MCP_INSTALL_HINT) from error


def create_mcp_server(
    *,
    api_url: str | None = None,
    client_factory: Callable[[], CareerFlowClient] | None = None,
    token_provider: Callable[[str | None], str | None] | None = None,
    fastmcp_cls: Any = None,
    seen_path: Path | None = None,
    warmup: bool = True,
    readonly: bool = False,
) -> Any:
    """Create and configure the CareerFlow MCP server with a single shared session client.

    When `readonly=True`, registers only public market tools (no auth, no local files) for hosted HTTP use.
    """
    if fastmcp_cls is None:
        fastmcp_cls = _load_mcp_server_class()
    # The sign-in is looked up for the server the client really asks.
    api_url = api_url or os.environ.get('CAREERFLOW_API_URL') or None

    shared_client: CareerFlowClient | None = None
    sync_token = (not readonly) and (token_provider is not None or client_factory is None)
    resolve_token = token_provider or get_token

    def _get_client() -> CareerFlowClient:
        nonlocal shared_client
        if shared_client is None:
            if client_factory is not None:
                shared_client = client_factory()
            else:
                tok = None if readonly else resolve_token(api_url)
                shared_client = CareerFlowClient(base_url=api_url, token=tok)
        if sync_token:
            latest = resolve_token(shared_client.base_url)
            if latest != shared_client.token:
                shared_client.set_token(latest)
        return shared_client

    async def _close_client() -> None:
        nonlocal shared_client
        if shared_client is not None:
            client_to_close = shared_client
            shared_client = None
            await client_to_close.aclose()

    @contextlib.asynccontextmanager
    async def _lifespan(_srv: Any) -> AsyncIterator[None]:
        warm_task: asyncio.Task[None] | None = None
        if warmup:
            async def _warm_api() -> None:
                with contextlib.suppress(Exception):
                    await _get_client().market_history(days=7)

            warm_task = asyncio.create_task(_warm_api())
        try:
            yield
        finally:
            if warm_task is not None and not warm_task.done():
                warm_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await warm_task
            await _close_client()

    init_kwargs: dict[str, Any] = {
        'instructions': (
            'Daily-updated IT job market data for KZ (default) and RU plus personal application tracking '
            'from careerflow.live. Pick one tool per question (`role_brief`, `compare_professions`, '
            '`get_cities_breakdown`, `match_skills_to_vacancies`, `saved_searches`). Always cite URLs '
            'and shown vs total/ready counts. Mark shown shortlist URLs with `manage_seen(action="mark")`. '
            'Call `track_application` only on explicit user request.'
        ),
    }
    try:
        sig = inspect.signature(fastmcp_cls.__init__)
        if 'lifespan' in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            init_kwargs['lifespan'] = _lifespan
        if 'version' in sig.parameters:
            init_kwargs['version'] = __version__
    except (TypeError, ValueError):
        pass

    server = fastmcp_cls('careerflow', **init_kwargs)
    server._careerflow_close = _close_client

    try:
        _supports_structured_output = 'structured_output' in inspect.signature(server.tool).parameters
    except (TypeError, ValueError):
        _supports_structured_output = False

    _tool_opts: dict[str, Any] = {'structured_output': False} if _supports_structured_output else {}

    from careerflow_cli.mcp_readonly import register_readonly_market_tools

    register_readonly_market_tools(
        server,
        _get_client,
        tool_opts=_tool_opts,
        safe_wrap=_safe_tool,
        seen_path=seen_path,
        allow_local_state=not readonly,
    )
    if readonly:
        return server

    @server.tool(
        name='manage_seen',
        description=(
            'Manage local seen-vacancy buckets (`agent_seen.json`): action, urls, '
            'bucket (default "default"; omit/"*" clears/lists all). Mark exact URLs shown to user.'
        ),
        **_tool_opts,
    )
    async def manage_seen(
        action: _SeenActionParam = 'list',
        urls: list[str] | None = None,
        bucket: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        return await _safe_tool(tool_manage_seen)(
            action=action,
            urls=urls,
            bucket=bucket,
            limit=limit,
            seen_path=seen_path,
        )

    @server.tool(
        name='track_application',
        description=(
            'Track or update a job application (requires `careerflow login`). Call ONLY on explicit user '
            'request. Pass url or application_id; status, optional note, reason, mark_seen (default True), seen_bucket.'
        ),
        **_tool_opts,
    )
    async def track_application(
        url: str | None = None,
        application_id: str | None = None,
        status: _AppStatusParam | None = None,
        note: str | None = None,
        reason: _RejectionReasonParam | None = None,
        mark_seen: bool = True,
        seen_bucket: str = DEFAULT_SEEN_BUCKET,
    ) -> dict[str, Any]:
        return await _safe_tool(tool_track_application)(
            _get_client(),
            url=url,
            application_id=application_id,
            status=status,
            note=note,
            reason=reason,
            mark_seen=mark_seen,
            seen_bucket=seen_bucket,
            seen_path=seen_path,
        )

    @server.tool(
        name='list_applications',
        description=(
            'List signed-in user applications and funnel summary (requires `careerflow login`). '
            'Optional status filter and limit (1-100, default 30).'
        ),
        **_tool_opts,
    )
    async def list_applications(
        status: _AppStatusParam | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        return await _safe_tool(tool_list_applications)(
            _get_client(),
            status=status,
            limit=limit,
        )

    @server.tool(
        name='get_my_profile',
        description='Read saved local defaults (country, lang, place, saved skills, saved search names). No secrets.',
        **_tool_opts,
    )
    async def get_my_profile() -> dict[str, Any]:
        return await _safe_tool(tool_get_my_profile)(_get_client())

    @server.tool(
        name='saved_searches',
        description=(
            'List saved CLI searches or check unseen new vacancies (optional name, '
            'mark_seen=False marks only shown items, limit 1-25).'
        ),
        **_tool_opts,
    )
    async def saved_searches(
        action: _SavedSearchActionParam = 'list',
        name: str | None = None,
        mark_seen: bool = False,
        limit: int = 15,
    ) -> dict[str, Any]:
        return await _safe_tool(tool_saved_searches)(
            _get_client(),
            action=action,
            name=name,
            mark_seen=mark_seen,
            limit=limit,
            compact_fn=_compact_vacancy,
        )

    return server


def run_mcp_stdio(*, api_url: str | None = None) -> int:
    """Launch the stdio MCP server; prints install instructions to stderr if `mcp` is missing."""
    try:
        server = create_mcp_server(api_url=api_url)
    except ImportError as error:
        sys.stderr.write(f'{error}\n')
        return 2
    try:
        server.run(transport='stdio')
    finally:
        close_fn = getattr(server, '_careerflow_close', None)
        if close_fn is not None:
            with contextlib.suppress(RuntimeError):
                asyncio.run(close_fn())
    return 0
