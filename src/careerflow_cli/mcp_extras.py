"""Additional high-leverage MCP tools: `role_brief`, `get_cities_breakdown`, `saved_searches`, `get_my_profile`."""
from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from careerflow_cli.api import (
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    ApiError,
    CareerFlowClient,
    city_label,
    source_name,
)
from careerflow_cli.charts import skill_label
from careerflow_cli.config import load_config, normalize_country
from careerflow_cli.me import MIN_SALARY_SAMPLE
from careerflow_cli.professions import normalize_place, profession_value, resolve_profession, resolve_professions
from careerflow_cli.searches import load_searches, load_seen, update_seen, vacancy_id

TOP_CITIES_NOTE = 'Employer city; may include remote jobs based abroad that accept this country.'


def _sum_new_7d(series: list[dict[str, Any]]) -> int:
    real = [pt for pt in series if not pt.get('reconstructed')]
    return sum(int(pt.get('new') or 0) for pt in real[-7:])


def _normalize_choice(value: str | None, allowed: tuple[str, ...], label: str) -> str | None:
    if value is None or not str(value).strip():
        return None
    clean = str(value).strip().lower()
    if clean not in allowed:
        raise ValueError(f'Invalid {label} "{value}". Allowed: {", ".join(allowed)}.')
    return clean


async def tool_role_brief(
    client: CareerFlowClient,
    *,
    profession: str,
    country: str = 'KZ',
    place: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    """Single-turn dossier for one IT role: demand, 7d delta, salaries, top 10 skills, sources, top cities.

    Omits `junior_open` / `junior_share_pct` when `place` or `level` is set because `/market/juniors`
    is not filtered by place or level.
    """
    resolved_country = normalize_country(country)
    resolved_prof = resolve_profession(profession)
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_level = _normalize_choice(level, VACANCY_LEVELS, 'level')
    include_juniors = resolved_place is None and resolved_level is None

    tasks: list[Any] = [
        client.market_history(
            profession=resolved_prof,
            place=resolved_place,
            level=resolved_level,
            country=resolved_country,
            days=30,
        ),
        client.market_salaries(
            resolved_prof,
            place=resolved_place,
            level=resolved_level,
            country=resolved_country,
        ),
        client.market_vacancies(
            profession=resolved_prof,
            place=resolved_place,
            level=resolved_level,
            country=resolved_country,
            limit=1,
        ),
    ]
    if include_juniors:
        tasks.append(client.market_juniors(country=resolved_country))

    results = await asyncio.gather(*tasks)
    hist, sal, vac_head = results[0], results[1], results[2]
    juniors = results[3] if include_juniors else None

    snap = hist.get('snapshot') or {}
    in_country = int(snap.get('country') or 0)
    raw_cities = list(vac_head.get('cities') or [])[:8]
    top_cities = [
        {
            'city': str(c.get('city') or ''),
            'label': city_label(str(c.get('city') or ''), 'en') or str(c.get('city') or ''),
            'open': int(c.get('count') or c.get('open') or 0),
        }
        for c in raw_cities
        if isinstance(c, dict) and str(c.get('city') or '').strip()
    ]

    out: dict[str, Any] = {
        'updated': hist.get('updated'),
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'place': resolved_place,
        'level': resolved_level,
        'open': int(snap.get('open') or 0),
        'in_country': in_country,
        'remote': int(snap.get('remote') or 0),
        'new_7d': _sum_new_7d(list(hist.get('series') or [])),
        'with_salary': int(sal.get('with_salary') or 0),
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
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
        'top_skills': [
            {
                'skill': skill_label(str(s.get('skill') or '')),
                'share_pct': round(float(s.get('share') or 0.0) * 100.0, 1),
                'open': int(s.get('open') or s.get('count') or 0),
            }
            for s in (hist.get('skills') or [])[:10]
        ],
        'top_cities': top_cities,
        'top_cities_note': TOP_CITIES_NOTE,
    }
    if juniors is not None:
        jrow = next(
            (r for r in (juniors.get('professions') or []) if str(r.get('profession') or '') == resolved_prof),
            {},
        )
        out['junior_open'] = int(jrow.get('junior') or 0)
        out['junior_share_pct'] = round(float(jrow.get('share') or 0.0) * 100.0, 1)
    return out


async def tool_get_cities_breakdown(
    client: CareerFlowClient,
    *,
    profession: str | list[str] | None = None,
    country: str = 'KZ',
    level: str | None = None,
    source: str | None = None,
    top: int = 15,
    limit: int = 150,
) -> dict[str, Any]:
    """Compare cities using authoritative server `cities` counts, plus sample-based format, salary, and skill stats."""
    from careerflow_cli.cities import compute_city_breakdown

    resolved_country = normalize_country(country)
    resolved_prof = profession_value(resolve_professions(profession)) if profession else None
    resolved_level = _normalize_choice(level, VACANCY_LEVELS, 'level')
    resolved_source = _normalize_choice(source, VACANCY_SOURCES, 'source')
    clamped_top = max(1, min(int(top), 30))
    clamped_limit = max(10, min(int(limit), 200))

    data = await client.market_vacancies_all(
        profession=resolved_prof,
        level=resolved_level,
        source=resolved_source,
        country=resolved_country,
        limit=clamped_limit,
    )
    items = list(data.get('items') or [])
    total_open = int(data.get('total') or 0)

    # Authoritative server-side city counts across the full filtered market
    server_cities: dict[str, int] = {}
    for entry in data.get('cities') or []:
        if not isinstance(entry, dict):
            continue
        slug = str(entry.get('city') or '').strip().lower()
        cnt = int(entry.get('count') or entry.get('open') or 0)
        if slug and cnt > 0:
            server_cities[slug] = server_cities.get(slug, 0) + cnt

    sampled_rows = compute_city_breakdown(items, lang='en', top=max(clamped_top * 2, 50))
    sampled_by_key = {str(r['key']).lower(): r for r in sampled_rows}

    merged_rows: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for slug, srv_count in server_cities.items():
        seen_keys.add(slug)
        sample_row = sampled_by_key.get(slug)
        share_pct = round(srv_count / total_open * 100.0, 1) if total_open > 0 else 0.0
        row: dict[str, Any] = {
            'location': city_label(slug, 'en') or slug.capitalize(),
            'slug': slug,
            'open': srv_count,
            'count_source': 'server',
            'share_pct': share_pct,
            'sampled_open': int(sample_row['open']) if sample_row else 0,
        }
        if sample_row:
            row['sample_formats'] = {
                'office': sample_row['office'],
                'hybrid': sample_row['hybrid'],
                'remote': sample_row['remote'],
            }
            row['sample_with_salary'] = sample_row['with_salary']
            row['sample_hourly'] = sample_row['hourly']
            if sample_row.get('medians'):
                row['sample_salaries'] = sample_row['medians']
            if sample_row.get('top_skills'):
                row['sample_top_skills'] = sample_row['top_skills'][:4]
        merged_rows.append(row)

    for key, sample_row in sampled_by_key.items():
        if key in seen_keys:
            continue
        merged_rows.append({
            'location': sample_row['location'],
            'slug': key,
            'open': int(sample_row['open']),
            'count_source': 'sample',
            'share_pct': sample_row['share_pct'],
            'sampled_open': int(sample_row['open']),
            'sample_formats': {
                'office': sample_row['office'],
                'hybrid': sample_row['hybrid'],
                'remote': sample_row['remote'],
            },
            'sample_with_salary': sample_row['with_salary'],
            'sample_hourly': sample_row['hourly'],
            **({'sample_salaries': sample_row['medians']} if sample_row.get('medians') else {}),
            **({'sample_top_skills': sample_row['top_skills'][:4]} if sample_row.get('top_skills') else {}),
        })

    merged_rows.sort(key=lambda r: (-int(r['open']), str(r['location'])))

    return {
        'updated': data.get('updated'),
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'level': resolved_level,
        'source': resolved_source,
        'total_open': total_open,
        'sample_size': len(items),
        'min_sample_per_currency': MIN_SALARY_SAMPLE,
        'sample_note': (
            f'City open counts with count_source="server" cover the full market; '
            f'sample_formats, sample_salaries (min {MIN_SALARY_SAMPLE} per currency, month/annual only), '
            f'and sample_top_skills are computed from {len(items)} sampled postings.'
        ),
        'top_cities_note': TOP_CITIES_NOTE,
        'locations': merged_rows[:clamped_top],
    }


async def tool_get_my_profile(
    client: CareerFlowClient,
    *,
    config_file: Path | None = None,
    searches_file: Path | None = None,
) -> dict[str, Any]:
    """Return local CLI defaults, saved skills (account or config.toml), and saved search names without secrets."""
    cfg = load_config(config_file)
    skills: list[str] = []
    skills_source: str | None = None
    if client.is_authenticated:
        from careerflow_cli.personal import extract_profile_skills

        with contextlib.suppress(ApiError):
            acct_skills = await extract_profile_skills(client)
            if acct_skills:
                skills = acct_skills
                skills_source = 'account'
    if not skills and cfg.skills:
        skills = list(cfg.skills)
        skills_source = 'config'

    saved = load_searches(path=searches_file)
    return {
        'authenticated': client.is_authenticated,
        'country': cfg.country.upper(),
        'default_place': cfg.default_place or None,
        'lang': cfg.lang,
        'skills': skills,
        'skills_source': skills_source,
        'saved_searches': sorted(saved.keys()),
    }


async def tool_saved_searches(
    client: CareerFlowClient,
    *,
    action: str = 'list',
    name: str | None = None,
    mark_seen: bool = False,
    limit: int = 15,
    compact_fn: Callable[[dict[str, Any]], dict[str, Any]],
    searches_file: Path | None = None,
    seen_file: Path | None = None,
) -> dict[str, Any]:
    """List local saved searches (`action='list'`) or fetch unseen vacancies (`action='check_new'`).

    When `mark_seen=True`, marks ONLY the returned/shown vacancies and reports `remaining_new`.
    """
    from careerflow_cli.export import (
        filter_by_eligibility,
        filter_exclude,
        filter_min_salary,
        filter_since,
        parse_exclude_terms,
        parse_min_salary,
        parse_since,
        since_to_published_after,
    )

    act = (action or 'list').strip().lower()
    if act not in {'list', 'check_new'}:
        raise ValueError('Invalid action. Use: "list" or "check_new".')

    all_searches = load_searches(path=searches_file)
    if act == 'list':
        return {
            'count': len(all_searches),
            'searches': [
                {
                    'name': s_name,
                    'country': normalize_country(spec.get('country') or 'kz').upper(),
                    **({k: spec[k] for k in ('profession', 'city', 'work_format', 'level', 'query', 'source', 'missing_max') if spec.get(k) is not None}),
                }
                for s_name, spec in all_searches.items()
            ],
        }

    if name:
        if name not in all_searches:
            raise ValueError(f'Saved search "{name}" not found. Available: {", ".join(sorted(all_searches)) or "none"}.')
        targets = [(name, all_searches[name])]
    else:
        targets = list(all_searches.items())

    clamped_limit = max(1, min(int(limit), 25))
    sem = asyncio.Semaphore(4)

    async def _run_one(s_name: str, spec: dict[str, Any]) -> dict[str, Any]:
        spec_country = normalize_country(spec.get('country') or 'kz')
        pub_after = None
        if spec.get('since'):
            with contextlib.suppress(ValueError):
                pub_after = since_to_published_after(str(spec['since']))
        async with sem:
            data = await client.market_vacancies_all(
                profession=spec.get('profession'),
                place=spec.get('place'),
                level=spec.get('level'),
                city=spec.get('city'),
                work_format=spec.get('work_format'),
                eligibility=spec.get('eligibility'),
                published_after=pub_after,
                q=spec.get('query'),
                has_salary=True if (spec.get('salary_only') or spec.get('min_salary')) else None,
                source=spec.get('source'),
                country=spec_country,
                limit=int(spec.get('limit') or 50),
                fresh=True,
            )
        items = filter_by_eligibility(list(data.get('items') or []), spec.get('eligibility'))
        if spec.get('since'):
            with contextlib.suppress(ValueError):
                items = filter_since(items, parse_since(str(spec['since'])))
        if spec.get('min_salary'):
            with contextlib.suppress(ValueError):
                items = filter_min_salary(items, parse_min_salary(str(spec['min_salary']), default_country=spec_country))
        if spec.get('exclude'):
            items = filter_exclude(items, parse_exclude_terms(str(spec['exclude'])))

        seen = set(load_seen(s_name, path=seen_file))
        new_items: list[dict[str, Any]] = []
        for item in items:
            vid = vacancy_id(item)
            if vid and vid not in seen:
                new_items.append(item)

        shown_items = new_items[:clamped_limit]
        remaining_new = max(0, len(new_items) - len(shown_items))
        if mark_seen and shown_items:
            shown_ids = [vacancy_id(i) for i in shown_items if vacancy_id(i)]
            update_seen(s_name, shown_ids, path=seen_file)
        return {
            'name': s_name,
            'country': spec_country.upper(),
            'new_count': len(new_items),
            'shown_count': len(shown_items),
            'remaining_new': remaining_new,
            'items': [compact_fn(i) for i in shown_items],
        }

    reports = list(await asyncio.gather(*(_run_one(s_name, spec) for s_name, spec in targets)))
    return {
        'checked': len(reports),
        'total_new': sum(r['new_count'] for r in reports),
        'total_shown': sum(r['shown_count'] for r in reports),
        'total_remaining_new': sum(r['remaining_new'] for r in reports),
        'marked_seen': mark_seen,
        'reports': reports,
    }
