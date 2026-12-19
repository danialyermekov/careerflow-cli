"""Stdio MCP server (`careerflow mcp`) for Claude Desktop, Cursor, and other MCP clients.

Requires the optional `mcp` extra: `pip install "careerflow-cli[mcp]"` or
`uvx --from "careerflow-cli[mcp]" careerflow mcp`.

Market tools query public, unauthenticated CareerFlow endpoints. When the user has
signed in with `careerflow login`, application tracking tools (`track_application`,
`list_applications`) and `hide_applied` use the stored CLI token. Responses stay
compact without vacancy descriptions, and `source="hh"` rows remain strictly limited
to title, company, url, source, user-owned application status (if tracked), and
top-level aggregates.
"""
import asyncio
import contextlib
import inspect
import sys
from collections import Counter
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

from careerflow_cli.analytics import _sum_new_recent
from careerflow_cli.api import (
    ELIGIBILITY_VALUES,
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
    ApiError,
    CareerFlowClient,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.auth_store import get_token
from careerflow_cli.charts import skill_label
from careerflow_cli.config import load_config, normalize_country
from careerflow_cli.export import (
    applied_status_for,
    build_applied_map,
    filter_by_eligibility,
    format_vacancy_eligibility,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
)
from careerflow_cli.fit import compute_fit, fit_sort_key, top_missing_skills
from careerflow_cli.mcp_extras import (
    tool_get_cities_breakdown,
    tool_get_my_profile,
    tool_role_brief,
    tool_saved_searches,
)
from careerflow_cli.personal import (
    APPLICATION_STATUSES,
    REJECTION_REASONS,
    _match_id_prefix,
    _submit_imported_application,
    extract_profile_skills,
)
from careerflow_cli.professions import (
    ProfessionNotFoundError,
    normalize_place,
    profession_value,
    resolve_profession,
    resolve_professions,
)
from careerflow_cli.seen_store import (
    DEFAULT_SEEN_BUCKET,
    clear_seen,
    filter_unseen,
    get_seen_keys,
    list_seen_summary,
    normalize_bucket,
    unmark_seen,
)
from careerflow_cli.seen_store import mark_seen as store_mark_seen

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
    """Serialize one vacancy compactly without descriptions; restrict `hh` rows to title/company/url."""
    raw_source = str(item.get('source') or '').strip().lower()
    base: dict[str, Any] = {
        'title': str(item.get('title') or ''),
        'company': str(item.get('company') or ''),
        'url': str(item.get('url') or ''),
        'source': raw_source or 'unknown',
    }
    app_status = applied_status_for(item, applied_map) if applied_map else None
    if app_status:
        base['applied_status'] = app_status
    if raw_source == 'hh':
        return base

    out = dict(base)
    if item.get('profession'):
        out['profession'] = str(item['profession'])
    lvl = format_vacancy_level(item)
    if lvl != '—':
        out['level'] = lvl
    out['place'] = format_vacancy_place(item, lang='en')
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
    resolved_place = normalize_place(place) if place and place.strip() else None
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
        resolved_country: in_country,
        'remote': int(snap.get('remote') or 0),
        'new_7d': _sum_new_recent(series, days=7),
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
        result['top_professions'] = [
            {
                'profession': str(p.get('profession') or ''),
                'open': int(p.get('open') or 0),
                'change': int(p.get('change') or 0),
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
        apps_data = await client.list_applications(fresh=False)
    except ApiError:
        if required:
            raise
        return {}
    return build_applied_map(list(apps_data.get('items') or []))


def _compact_application(item: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        'id': str(item.get('id') or ''),
        'title': str(item.get('title') or ''),
        'company': item.get('company'),
        'url': str(item.get('url') or ''),
        'status': str(item.get('status') or ''),
    }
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
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_city = normalize_city(city)
    resolved_fmt = _normalize_optional_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _normalize_optional_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    validate_eligibility_for_country(resolved_elig, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    resolved_src = _normalize_optional_choice(source, VACANCY_SOURCES, 'source')
    resolved_bucket = normalize_bucket(seen_bucket)
    clamped = max(1, min(int(limit), 50))
    clean_q = query.strip()[:100] if query and query.strip() else None

    applied_map = await _load_applied_map_for_mcp(client, required=hide_applied)
    seen_count = len(get_seen_keys(resolved_bucket, path=seen_path)) if exclude_seen else 0
    extra = (min(seen_count, 50) if exclude_seen else 0) + (min(len(applied_map), 30) if hide_applied else 0)
    fetch_limit = min(clamped + extra, 100) if extra > 0 else clamped

    data = await client.market_vacancies_all(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        city=resolved_city,
        work_format=resolved_fmt,
        eligibility=resolved_elig,
        q=clean_q,
        has_salary=True if salary_only else None,
        source=resolved_src,
        country=resolved_country,
        limit=fetch_limit,
    )
    items = filter_by_eligibility(list(data.get('items') or []), resolved_elig)
    seen_skipped = 0
    if exclude_seen:
        items, seen_skipped = filter_unseen(items, bucket=resolved_bucket, path=seen_path)
    applied_skipped = 0
    if hide_applied and applied_map:
        kept: list[dict[str, Any]] = []
        for item in items:
            if applied_status_for(item, applied_map):
                applied_skipped += 1
            else:
                kept.append(item)
        items = kept
    items = items[:clamped]

    marked_seen = 0
    if mark_seen and items:
        marked_seen, _ = store_mark_seen(items, bucket=resolved_bucket, path=seen_path)

    with_salary = sum(1 for i in items if i.get('salary_min') or i.get('salary_max'))
    aggregates: dict[str, Any] = {
        'sources': _aggregate_sources(items, country=resolved_country),
        'with_salary': with_salary,
        'seen_skipped': seen_skipped,
        'seen_bucket': resolved_bucket,
    }
    if hide_applied:
        aggregates['applied_skipped'] = applied_skipped
    if mark_seen:
        aggregates['marked_seen'] = marked_seen
    return {
        'country': resolved_country.upper(),
        'total': int(data.get('total') or len(items)),
        'returned': len(items),
        'aggregates': aggregates,
        'items': [_compact_vacancy(item, applied_map=applied_map) for item in items],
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
    resolved_place = normalize_place(place) if place and place.strip() else None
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
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')

    data = await client.market_salaries(
        resolved_prof,
        place=resolved_place,
        level=resolved_level,
        country=resolved_country,
    )
    groups = [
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
    return {
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'place': resolved_place,
        'level': resolved_level,
        'total_open': int(data.get('open') or data.get('total') or 0),
        'with_salary': int(data.get('with_salary') or 0),
        'groups': groups,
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
    for raw in professions[:6]:
        canon = resolve_profession(raw)
        if canon not in resolved_profs:
            resolved_profs.append(canon)
    if len(resolved_profs) < 2:
        raise ValueError('Provide at least two distinct professions to compare.')

    resolved_place = normalize_place(place) if place and place.strip() else None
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
        jrow = junior_by_prof.get(prof) or {}
        in_country = int(snap.get('country') or 0)
        rows.append({
            'profession': prof,
            'open': int(snap.get('open') or 0),
            'in_country': in_country,
            resolved_country: in_country,
            'remote': int(snap.get('remote') or 0),
            'new_7d': _sum_new_recent(list(hist.get('series') or []), days=7),
            'junior_open': int(jrow.get('junior') or 0),
            'junior_share_pct': round(float(jrow.get('share') or 0.0) * 100.0, 1),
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
    clean_skills = [str(s).strip() for s in (skills or []) if str(s).strip()]
    if not clean_skills:
        if client.is_authenticated:
            with contextlib.suppress(ApiError):
                clean_skills = await extract_profile_skills(client)
        if not clean_skills:
            clean_skills = list(load_config(config_file).skills)
    if not clean_skills:
        raise ValueError(
            'Provide at least one skill (e.g. ["python", "sql"]) or save defaults with `careerflow config --skills ...`.'
        )
    if missing_max is not None and missing_max < 0:
        raise ValueError('missing_max must be >= 0.')

    resolved_prof = profession_value(resolve_professions(profession))
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_city = normalize_city(city)
    resolved_fmt = _normalize_optional_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _normalize_optional_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    validate_eligibility_for_country(resolved_elig, resolved_country)
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    resolved_bucket = normalize_bucket(seen_bucket)
    clamped_limit = max(1, min(int(limit), 25))
    applied_map = await _load_applied_map_for_mcp(client, required=hide_applied)
    seen_count = len(get_seen_keys(resolved_bucket, path=seen_path)) if exclude_seen else 0
    fetch_limit = min(max(clamped_limit * 3, 50) + min(seen_count, 50), 150)

    data = await client.market_vacancies_all(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        city=resolved_city,
        work_format=resolved_fmt,
        eligibility=resolved_elig,
        country=resolved_country,
        limit=fetch_limit,
    )
    raw_items = filter_by_eligibility(list(data.get('items') or []), resolved_elig)
    seen_skipped = 0
    if exclude_seen:
        raw_items, seen_skipped = filter_unseen(raw_items, bucket=resolved_bucket, path=seen_path)
    applied_skipped = 0
    if hide_applied and applied_map:
        kept_raw: list[dict[str, Any]] = []
        for item in raw_items:
            if applied_status_for(item, applied_map):
                applied_skipped += 1
            else:
                kept_raw.append(item)
        raw_items = kept_raw

    paired = [(item, compute_fit(item.get('skills'), clean_skills)) for item in raw_items]
    ready_count = sum(1 for _, fit in paired if fit.total > 0 and len(fit.missing) <= 1)

    filtered = (
        [(item, fit) for item, fit in paired if fit.total > 0 and len(fit.missing) <= missing_max]
        if missing_max is not None
        else paired
    )
    filtered.sort(key=lambda pair: fit_sort_key(pair[1]), reverse=True)
    top_pairs = filtered[:clamped_limit]

    marked_seen = 0
    if mark_seen and top_pairs:
        marked_seen, _ = store_mark_seen([item for item, _ in top_pairs], bucket=resolved_bucket, path=seen_path)

    out_items: list[dict[str, Any]] = []
    for item, fit in top_pairs:
        compact = _compact_vacancy(item, applied_map=applied_map)
        if compact.get('source') != 'hh':
            compact['fit'] = {
                'matched': fit.matched,
                'total': fit.total,
                'missing': [skill_label(s) for s in fit.missing],
            }
        out_items.append(compact)

    aggregates: dict[str, Any] = {
        'sources': _aggregate_sources(raw_items, country=resolved_country),
        'top_missing_skills': [
            {'skill': name, 'count': cnt}
            for name, cnt in top_missing_skills([fit for _, fit in paired], limit=5)
        ],
        'seen_skipped': seen_skipped,
        'seen_bucket': resolved_bucket,
    }
    if hide_applied:
        aggregates['applied_skipped'] = applied_skipped
    if mark_seen:
        aggregates['marked_seen'] = marked_seen

    return {
        'country': resolved_country.upper(),
        'skills': clean_skills,
        'scanned': len(raw_items),
        'total_open': int(data.get('total') or len(raw_items)),
        'ready_count': ready_count,
        'matched_count': len(filtered),
        'aggregates': aggregates,
        'items': out_items,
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
    if act not in {'mark', 'unmark', 'list', 'clear'}:
        raise ValueError(f'Invalid action "{action}". Allowed: mark, unmark, list, clear.')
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
    status: str = 'applied',
    note: str | None = None,
    reason: str | None = None,
    mark_seen: bool = True,
    seen_bucket: str = DEFAULT_SEEN_BUCKET,
    seen_path: Path | None = None,
) -> dict[str, Any]:
    """Track a vacancy application or update an existing application's status (requires `careerflow login`)."""
    if not client.is_authenticated:
        raise ValueError('Authentication required. Ask the user to run `careerflow login` in their terminal first.')
    resolved_status = _normalize_optional_choice(status, APPLICATION_STATUSES, 'status') or 'applied'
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
        changes: dict[str, Any] = {'status': resolved_status}
        if clean_note is not None:
            changes['note'] = clean_note
        if resolved_reason is not None:
            changes['reason'] = resolved_reason
        updated = await client.update_application(str(target['id']), changes)
        target_url = str(updated.get('url') or target.get('url') or clean_url or '')
        marked = False
        if mark_seen and target_url:
            added, _ = store_mark_seen([target_url], bucket=resolved_bucket, path=seen_path)
            marked = added > 0
        return {
            'created': False,
            'updated': True,
            'marked_seen': marked,
            'seen_bucket': resolved_bucket if mark_seen else None,
            'application': _compact_application(updated),
        }

    assert clean_url is not None
    if not clean_url.startswith(('http://', 'https://')):
        raise ValueError('`url` must start with http:// or https://.')

    imported = await client.import_application(clean_url)
    item, created = await _submit_imported_application(client, imported, clean_url, resolved_status, clean_note)
    updated_flag = False
    if not created and item.get('id'):
        changes = {}
        if item.get('status') != resolved_status:
            changes['status'] = resolved_status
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
        except (ProfessionNotFoundError, ValueError, ApiError) as error:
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
        from mcp.server.fastmcp import FastMCP
        return FastMCP
    except ImportError as error:
        raise ImportError(MCP_INSTALL_HINT) from error


def create_mcp_server(
    *,
    api_url: str | None = None,
    client_factory: Callable[[], CareerFlowClient] | None = None,
    fastmcp_cls: Any = None,
    seen_path: Path | None = None,
    warmup: bool = True,
) -> Any:
    """Create and configure the CareerFlow stdio MCP server."""
    if fastmcp_cls is None:
        fastmcp_cls = _load_mcp_server_class()

    def _make_client() -> CareerFlowClient:
        if client_factory is not None:
            return client_factory()
        return CareerFlowClient(base_url=api_url, token=get_token(api_url))

    @contextlib.asynccontextmanager
    async def _server_lifespan(_srv: Any) -> AsyncIterator[None]:
        warm_task: asyncio.Task[None] | None = None
        if warmup:
            async def _warm_api() -> None:
                with contextlib.suppress(Exception):
                    async with _make_client() as client:
                        await client.market_history(days=7)

            warm_task = asyncio.create_task(_warm_api())
        try:
            yield
        finally:
            if warm_task is not None and not warm_task.done():
                warm_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await warm_task

    init_kwargs: dict[str, Any] = {
        'instructions': (
            'Daily-updated IT job market data for Kazakhstan (country="KZ", default) and Russia (country="RU") '
            'plus personal application tracking from careerflow.live. Pick one tool per question: use `role_brief` '
            'for single-role analytics, `compare_professions` for 2-6 roles, `get_cities_breakdown` for city splits, '
            '`match_skills_to_vacancies` for skill fit (auto-uses saved profile/config skills when omitted), and '
            '`saved_searches` for saved search deltas. Always cite vacancy URLs and total vs shown counts. '
            'After presenting a shortlist, call `manage_seen(action="mark", urls=[...])` for the shown URLs.'
        ),
    }
    try:
        sig = inspect.signature(fastmcp_cls.__init__)
        if 'lifespan' in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        ):
            init_kwargs['lifespan'] = _server_lifespan
    except (TypeError, ValueError):
        pass

    server = fastmcp_cls('careerflow', **init_kwargs)

    @server.tool(
        name='market_overview',
        description=(
            'Get a read-only snapshot of Kazakhstan or Russia IT job market activity: open vacancies, '
            'in-country vs remote split, new postings in the last 7 days, source breakdown, '
            'top professions, and top skills. Accepts optional country ("KZ" default, or "RU"), '
            'profession name/alias (e.g. "da", "ml", "Backend Developer"), place ("country"/"kz"/"ru" '
            'or "remote"), and level ("junior", "junior-1-3", "middle", "senior", "lead").'
        ),
    )
    async def market_overview(
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        country: str = 'KZ',
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_market_overview)(
                client, profession=profession, place=place, level=level, country=country,
            )

    @server.tool(
        name='search_vacancies',
        description=(
            'Search live IT vacancies open to candidates in Kazakhstan (country="KZ", default) or '
            'Russia (country="RU"). Supports filtering by profession (single or comma-separated '
            'names/aliases like "da", "ds, ml", "be"), city (KZ: "astana", "almaty"; RU: "moscow", '
            '"saint-petersburg", "kazan", "novosibirsk", "innopolis", etc.), work_format ("office", '
            '"hybrid", "remote"), eligibility (KZ: "kz", "worldwide", "kz_listed"; RU: "ru", '
            '"worldwide", "ru_listed"), level ("junior", "junior-1-3", "middle", "senior", "lead"), '
            'free-text query, salary_only flag, place ("country" or "remote"), '
            'source ("hh", "freehire", "himalayas", "remoteok"), and limit (1-50). '
            'By default `exclude_seen=True` skips vacancies previously marked seen in `seen_bucket` '
            '(pass `exclude_seen=False` to disable, or `mark_seen=True` to mark returned items immediately). '
            'Pass `hide_applied=True` (requires `careerflow login`) to omit already-tracked applications. '
            'Returns compact metadata including salary_period (month/year/hourly) without descriptions.'
        ),
    )
    async def search_vacancies(
        profession: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        level: str | None = None,
        query: str | None = None,
        salary_only: bool = False,
        place: str | None = None,
        source: str | None = None,
        country: str = 'KZ',
        limit: int = 20,
        exclude_seen: bool = True,
        mark_seen: bool = False,
        seen_bucket: str = DEFAULT_SEEN_BUCKET,
        hide_applied: bool = False,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_search_vacancies)(
                client,
                profession=profession,
                city=city,
                work_format=work_format,
                eligibility=eligibility,
                level=level,
                query=query,
                salary_only=salary_only,
                place=place,
                source=source,
                country=country,
                limit=limit,
                exclude_seen=exclude_seen,
                mark_seen=mark_seen,
                seen_bucket=seen_bucket,
                hide_applied=hide_applied,
                seen_path=seen_path,
            )

    @server.tool(
        name='top_skills',
        description=(
            'List the most demanded IT skills in Kazakhstan or Russia with vacancy share (%) and open counts. '
            'Pass optional country ("KZ" default, or "RU"), omit profession for the entire IT market or '
            'pass a profession name/alias (e.g. "da", "ml", "qa"), optional place, level, and limit (1-30).'
        ),
    )
    async def top_skills(
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        country: str = 'KZ',
        limit: int = 15,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_top_skills)(
                client, profession=profession, place=place, level=level, country=country, limit=limit,
            )

    @server.tool(
        name='salary_stats',
        description=(
            'Get monthly salary percentiles (p25, median, p75) separated by currency (KZT, RUB, USD, EUR) '
            'for an IT profession in Kazakhstan (country="KZ", default) or Russia (country="RU"). '
            'Pass a profession name or alias (e.g. "da", "ml", "Backend Developer") and optional place and level.'
        ),
    )
    async def salary_stats(
        profession: str,
        place: str | None = None,
        level: str | None = None,
        country: str = 'KZ',
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_salary_stats)(
                client, profession=profession, place=place, level=level, country=country,
            )

    @server.tool(
        name='compare_professions',
        description=(
            'Compare 2 to 6 IT professions side by side on Kazakhstan (country="KZ", default) or '
            'Russia (country="RU") market demand: open vacancies, in-country vs remote split, new '
            'postings in the last 7 days, junior share, monthly salary percentiles (p25, median, p75, '
            'count, with_salary), sources, updated date, and top 5 skills. Pass professions as a list '
            'of names or aliases (e.g. ["da", "ds", "de"]) plus optional place, level, and country.'
        ),
    )
    async def compare_professions(
        professions: list[str],
        place: str | None = None,
        level: str | None = None,
        country: str = 'KZ',
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_compare_professions)(
                client, professions=professions, place=place, level=level, country=country,
            )

    @server.tool(
        name='match_skills_to_vacancies',
        description=(
            'Match a list of candidate skills (e.g. ["python", "sql", "docker"]) against live open '
            'vacancies for Kazakhstan (country="KZ", default) or Russia (country="RU"). Returns '
            'readiness counts, most frequently missing skills, and top matching vacancies filtered by '
            'optional profession (single or comma-separated like "ds, ml"), place, city, work_format, '
            'eligibility, level, country, missing_max (default 1 = ready to apply; pass null to inspect '
            'all), and limit (1-25). By default `exclude_seen=True` skips vacancies marked seen in '
            '`seen_bucket` (set `exclude_seen=False` to disable; `mark_seen=True` marks returned items '
            'immediately; `hide_applied=True` skips tracked applications when signed in).'
        ),
    )
    async def match_skills_to_vacancies(
        skills: list[str] | None = None,
        profession: str | None = None,
        place: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        level: str | None = None,
        country: str = 'KZ',
        missing_max: int | None = 1,
        limit: int = 20,
        exclude_seen: bool = True,
        mark_seen: bool = False,
        seen_bucket: str = DEFAULT_SEEN_BUCKET,
        hide_applied: bool = False,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_match_skills_to_vacancies)(
                client,
                skills=skills,
                profession=profession,
                place=place,
                city=city,
                work_format=work_format,
                eligibility=eligibility,
                level=level,
                country=country,
                missing_max=missing_max,
                limit=limit,
                exclude_seen=exclude_seen,
                mark_seen=mark_seen,
                seen_bucket=seen_bucket,
                hide_applied=hide_applied,
                seen_path=seen_path,
            )

    @server.tool(
        name='manage_seen',
        description=(
            'Manage local seen-vacancy buckets (`agent_seen.json`) so repeat searches skip postings '
            'you already showed to the user. Actions: "mark" (record `urls` in `bucket`, default "default"), '
            '"unmark" (remove specific `urls` from `bucket`), "list" (inspect buckets and recent entries), '
            '"clear" (clear one `bucket` or all buckets when `bucket` is omitted or "*"). '
            'Call with action="mark" for the exact vacancy URLs included in your final answer.'
        ),
    )
    async def manage_seen(
        action: str = 'list',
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
            'Track a vacancy in the user\'s CareerFlow applications tracker or update an existing '
            'application\'s status/note. Requires the user to be signed in via `careerflow login`. '
            'ONLY call when the user explicitly confirms they applied or asks to track/update an application. '
            'Pass `url` (https://...) to track a posting or `application_id` (full ID or prefix) to update it; '
            '`status` is one of "applied" (default), "interview", "offer", "rejected", "no_response"; '
            'optional `note`, `reason` ("skills", "experience", "english", "other", "unknown"), '
            '`mark_seen` (default True), and `seen_bucket` (default "default").'
        ),
    )
    async def track_application(
        url: str | None = None,
        application_id: str | None = None,
        status: str = 'applied',
        note: str | None = None,
        reason: str | None = None,
        mark_seen: bool = True,
        seen_bucket: str = DEFAULT_SEEN_BUCKET,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_track_application)(
                client,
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
            'List the signed-in user\'s tracked job applications and funnel summary (total, interviews, '
            'offers, answer rate, top missing skills in rejections). Requires `careerflow login`. '
            'Accepts optional `status` filter ("applied", "interview", "offer", "rejected", "no_response") '
            'and `limit` (1-100, default 30).'
        ),
    )
    async def list_applications(
        status: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_list_applications)(
                client,
                status=status,
                limit=limit,
            )

    @server.tool(
        name='role_brief',
        description=(
            'Get a complete single-turn market dossier for one IT role in KZ or RU: open count, '
            '7d new count, junior share, monthly salary percentiles by currency (with n), top 10 skills, '
            'source breakdown, and top cities. Prefer this over calling market_overview + top_skills + salary_stats.'
        ),
    )
    async def role_brief(
        profession: str,
        country: str = 'KZ',
        place: str | None = None,
        level: str | None = None,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_role_brief)(
                client, profession=profession, country=country, place=place, level=level,
            )

    @server.tool(
        name='get_cities_breakdown',
        description=(
            'Compare cities and remote buckets in KZ or RU: open counts, share %, office/hybrid/remote '
            'split, median salaries, and top skills. Accepts optional profession (single or comma-separated), '
            'country ("KZ" default or "RU"), level, source, and top (1-30).'
        ),
    )
    async def get_cities_breakdown(
        profession: str | None = None,
        country: str = 'KZ',
        level: str | None = None,
        source: str | None = None,
        top: int = 15,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_get_cities_breakdown)(
                client, profession=profession, country=country, level=level, source=source, top=top,
            )

    @server.tool(
        name='get_my_profile',
        description=(
            'Read the user\'s saved local defaults (country, lang, place, saved skills from account or '
            'config.toml, and saved search names) without exposing any secrets or email.'
        ),
    )
    async def get_my_profile() -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_get_my_profile)(client)

    @server.tool(
        name='saved_searches',
        description=(
            'List the user\'s locally saved CLI searches (action="list") or check newly appeared '
            'unseen vacancies across one or all saved searches (action="check_new", optional name, '
            'mark_seen=False default, limit 1-25).'
        ),
    )
    async def saved_searches(
        action: str = 'list',
        name: str | None = None,
        mark_seen: bool = False,
        limit: int = 15,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_saved_searches)(
                client,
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
    server.run(transport='stdio')
    return 0
