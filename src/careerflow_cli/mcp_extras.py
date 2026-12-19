"""Additional high-leverage MCP tools: `role_brief`, `get_cities_breakdown`, `saved_searches`, `get_my_profile`."""
from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from careerflow_cli.analytics import _sum_new_recent
from careerflow_cli.api import (
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    ApiError,
    CareerFlowClient,
    city_label,
    source_name,
)
from careerflow_cli.charts import skill_label
from careerflow_cli.cities import compute_city_breakdown
from careerflow_cli.config import load_config, normalize_country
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
from careerflow_cli.personal import extract_profile_skills
from careerflow_cli.professions import normalize_place, profession_value, resolve_profession, resolve_professions
from careerflow_cli.searches import load_searches, load_seen, update_seen, vacancy_id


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
    """Single-turn dossier for one IT role: demand, 7d delta, juniors, salaries, top 10 skills, sources, top cities."""
    resolved_country = normalize_country(country)
    resolved_prof = resolve_profession(profession)
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_level = _normalize_choice(level, VACANCY_LEVELS, 'level')

    hist, sal, juniors, vac_head = await asyncio.gather(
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
        client.market_juniors(country=resolved_country),
        client.market_vacancies(
            profession=resolved_prof,
            place=resolved_place,
            level=resolved_level,
            country=resolved_country,
            limit=1,
        ),
    )

    snap = hist.get('snapshot') or {}
    in_country = int(snap.get('country') or 0)
    jrow = next(
        (r for r in (juniors.get('professions') or []) if str(r.get('profession') or '') == resolved_prof),
        {},
    )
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

    return {
        'updated': hist.get('updated'),
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'place': resolved_place,
        'level': resolved_level,
        'open': int(snap.get('open') or 0),
        'in_country': in_country,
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
        'top_skills': [
            {
                'skill': skill_label(str(s.get('skill') or '')),
                'share_pct': round(float(s.get('share') or 0.0) * 100.0, 1),
                'open': int(s.get('open') or s.get('count') or 0),
            }
            for s in (hist.get('skills') or [])[:10]
        ],
        'top_cities': top_cities,
    }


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
    """Compare cities and remote buckets (open count, office/hybrid/remote split, median salary, top skills)."""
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
    breakdown = compute_city_breakdown(items, lang='en', top=clamped_top)
    compact_rows = [
        {
            'location': r['location'],
            'slug': r['key'],
            'open': r['open'],
            'share_pct': r['share_pct'],
            'office': r['office'],
            'hybrid': r['hybrid'],
            'remote': r['remote'],
            'with_salary': r['with_salary'],
            **({'salaries': r['medians']} if r.get('medians') else {}),
            **({'top_skills': r['top_skills'][:4]} if r.get('top_skills') else {}),
        }
        for r in breakdown
    ]
    return {
        'country': resolved_country.upper(),
        'profession': resolved_prof,
        'level': resolved_level,
        'source': resolved_source,
        'total_open': int(data.get('total') or 0),
        'sampled': len(items),
        'locations': compact_rows,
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
    """List local saved searches (`action='list'`) or fetch unseen vacancies (`action='check_new'`)."""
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
        fetched_ids: list[str] = []
        new_items: list[dict[str, Any]] = []
        for item in items:
            vid = vacancy_id(item)
            fetched_ids.append(vid)
            if vid and vid not in seen:
                new_items.append(item)
        if mark_seen and fetched_ids:
            update_seen(s_name, fetched_ids, path=seen_file)
        return {
            'name': s_name,
            'country': spec_country.upper(),
            'new_count': len(new_items),
            'items': [compact_fn(i) for i in new_items[:clamped_limit]],
        }

    reports = list(await asyncio.gather(*(_run_one(s_name, spec) for s_name, spec in targets)))
    return {
        'checked': len(reports),
        'total_new': sum(r['new_count'] for r in reports),
        'marked_seen': mark_seen,
        'reports': reports,
    }
