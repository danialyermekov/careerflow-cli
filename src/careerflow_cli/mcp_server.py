"""Read-only stdio MCP server (`careerflow mcp`) for Claude Desktop, Cursor, and other MCP clients.

Requires the optional `mcp` extra: `pip install "careerflow-cli[mcp]"` or
`uvx --from "careerflow-cli[mcp]" careerflow mcp`.

All tools query public, unauthenticated CareerFlow market endpoints only. Responses are
kept compact without vacancy descriptions, and `source="hh"` rows are strictly limited to
title, company, url, source, and top-level aggregates.
"""
import asyncio
import sys
from collections import Counter
from collections.abc import Callable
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
)
from careerflow_cli.charts import skill_label
from careerflow_cli.export import (
    filter_by_eligibility,
    format_vacancy_eligibility,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
)
from careerflow_cli.fit import compute_fit, fit_sort_key, top_missing_skills
from careerflow_cli.professions import (
    ProfessionNotFoundError,
    normalize_place,
    profession_value,
    resolve_profession,
    resolve_professions,
)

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


def _compact_vacancy(item: dict[str, Any]) -> dict[str, Any]:
    """Serialize one vacancy compactly without descriptions; restrict `hh` rows to title/company/url."""
    raw_source = str(item.get('source') or '').strip().lower()
    base: dict[str, Any] = {
        'title': str(item.get('title') or ''),
        'company': str(item.get('company') or ''),
        'url': str(item.get('url') or ''),
        'source': raw_source or 'unknown',
    }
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
        out['published_at'] = str(item['published_at'])
    skills = [skill_label(str(s)) for s in (item.get('skills') or [])[:8] if str(s).strip()]
    if skills:
        out['skills'] = skills
    return out


def _aggregate_sources(items: list[dict[str, Any]]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for item in items:
        src = str(item.get('source') or 'unknown').strip().lower()
        counts[source_name(src) or src] += 1
    return dict(counts.most_common())


async def tool_market_overview(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    place: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    """Read-only snapshot of Kazakhstan's IT job market (open counts, sources, top professions and skills)."""
    resolved_prof = resolve_profession(profession) if profession and profession.strip() else None
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')

    data = await client.market_history(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        days=30,
    )
    snap = data.get('snapshot') or {}
    series = list(data.get('series') or [])
    result: dict[str, Any] = {
        'updated': data.get('updated'),
        'scope': {
            'profession': resolved_prof,
            'place': resolved_place,
            'level': resolved_level,
        },
        'open': int(snap.get('open') or 0),
        'kz': int(snap.get('country') or 0),
        'remote': int(snap.get('remote') or 0),
        'new_7d': _sum_new_recent(series, days=7),
        'sources': {
            source_name(k): int(v)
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
    limit: int = 20,
) -> dict[str, Any]:
    """Search live IT vacancies open to candidates in Kazakhstan with compact, description-free output."""
    resolved_prof = profession_value(resolve_professions(profession))
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_city = normalize_city(city)
    resolved_fmt = _normalize_optional_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _normalize_optional_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    resolved_src = _normalize_optional_choice(source, VACANCY_SOURCES, 'source')
    clamped = max(1, min(int(limit), 50))
    clean_q = query.strip()[:100] if query and query.strip() else None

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
        limit=clamped,
    )
    items = filter_by_eligibility(list(data.get('items') or []), resolved_elig)
    with_salary = sum(1 for i in items if i.get('salary_min') or i.get('salary_max'))
    return {
        'total': int(data.get('total') or len(items)),
        'returned': len(items),
        'aggregates': {
            'sources': _aggregate_sources(items),
            'with_salary': with_salary,
        },
        'items': [_compact_vacancy(item) for item in items],
    }


async def tool_top_skills(
    client: CareerFlowClient,
    *,
    profession: str | None = None,
    place: str | None = None,
    level: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    """Return top in-demand skills with vacancy share (%) and estimated open counts."""
    resolved_prof = resolve_profession(profession) if profession and profession.strip() else None
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    clamped = max(1, min(int(limit), 30))

    data = await client.market_history(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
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
) -> dict[str, Any]:
    """Return monthly salary percentiles (p25, median, p75) separated by currency for a profession."""
    resolved_prof = resolve_profession(profession)
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')

    data = await client.market_salaries(
        resolved_prof,
        place=resolved_place,
        level=resolved_level,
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
) -> dict[str, Any]:
    """Compare 2 to 6 IT professions side by side (open counts, 7d new, juniors, salaries, sources, skills)."""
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
            client.market_history(profession=p, place=resolved_place, level=resolved_level, days=30)
            for p in resolved_profs
        )),
        asyncio.gather(*(
            client.market_salaries(p, place=resolved_place, level=resolved_level)
            for p in resolved_profs
        )),
        client.market_juniors(),
    )
    junior_by_prof = {
        str(row.get('profession') or ''): row for row in (juniors.get('professions') or [])
    }

    rows: list[dict[str, Any]] = []
    for prof, hist, sal in zip(resolved_profs, histories, salaries, strict=True):
        snap = hist.get('snapshot') or {}
        jrow = junior_by_prof.get(prof) or {}
        rows.append({
            'profession': prof,
            'open': int(snap.get('open') or 0),
            'kz': int(snap.get('country') or 0),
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
                source_name(k): int(v)
                for k, v in (snap.get('sources') or {}).items()
                if isinstance(v, (int, float)) and int(v) > 0
            },
            'top_skills': [skill_label(str(s.get('skill') or '')) for s in (hist.get('skills') or [])[:5]],
        })
    updated = next((h.get('updated') for h in histories if h.get('updated')), None)
    return {
        'updated': updated,
        'place': resolved_place,
        'level': resolved_level,
        'professions': rows,
    }


async def tool_match_skills_to_vacancies(
    client: CareerFlowClient,
    *,
    skills: list[str],
    profession: str | list[str] | None = None,
    place: str | None = None,
    city: str | None = None,
    work_format: str | None = None,
    eligibility: str | None = None,
    level: str | None = None,
    missing_max: int | None = 1,
    limit: int = 20,
) -> dict[str, Any]:
    """Match a candidate's skills against live open vacancies and report readiness aggregates and top matches."""
    clean_skills = [str(s).strip() for s in (skills or []) if str(s).strip()]
    if not clean_skills:
        raise ValueError('Provide at least one skill (e.g. ["python", "sql"]).')
    if missing_max is not None and missing_max < 0:
        raise ValueError('missing_max must be >= 0.')

    resolved_prof = profession_value(resolve_professions(profession))
    resolved_place = normalize_place(place) if place and place.strip() else None
    resolved_city = normalize_city(city)
    resolved_fmt = _normalize_optional_choice(work_format, WORK_FORMATS, 'work_format')
    resolved_elig = _normalize_optional_choice(eligibility, ELIGIBILITY_VALUES, 'eligibility')
    resolved_level = _normalize_optional_choice(level, VACANCY_LEVELS, 'level')
    clamped_limit = max(1, min(int(limit), 25))
    fetch_limit = min(max(clamped_limit * 3, 50), 100)

    data = await client.market_vacancies_all(
        profession=resolved_prof,
        place=resolved_place,
        level=resolved_level,
        city=resolved_city,
        work_format=resolved_fmt,
        eligibility=resolved_elig,
        limit=fetch_limit,
    )
    raw_items = filter_by_eligibility(list(data.get('items') or []), resolved_elig)
    paired = [(item, compute_fit(item.get('skills'), clean_skills)) for item in raw_items]
    ready_count = sum(1 for _, fit in paired if fit.total > 0 and len(fit.missing) <= 1)

    filtered = (
        [(item, fit) for item, fit in paired if fit.total > 0 and len(fit.missing) <= missing_max]
        if missing_max is not None
        else paired
    )
    filtered.sort(key=lambda pair: fit_sort_key(pair[1]), reverse=True)
    top_pairs = filtered[:clamped_limit]

    out_items: list[dict[str, Any]] = []
    for item, fit in top_pairs:
        compact = _compact_vacancy(item)
        if compact.get('source') != 'hh':
            compact['fit'] = {
                'matched': fit.matched,
                'total': fit.total,
                'missing': [skill_label(s) for s in fit.missing],
            }
        out_items.append(compact)

    return {
        'skills': clean_skills,
        'scanned': len(raw_items),
        'total_open': int(data.get('total') or len(raw_items)),
        'ready_count': ready_count,
        'matched_count': len(filtered),
        'aggregates': {
            'sources': _aggregate_sources(raw_items),
            'top_missing_skills': [
                {'skill': name, 'count': cnt}
                for name, cnt in top_missing_skills([fit for _, fit in paired], limit=5)
            ],
        },
        'items': out_items,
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
) -> Any:
    """Create and configure the read-only CareerFlow stdio MCP server."""
    if fastmcp_cls is None:
        fastmcp_cls = _load_mcp_server_class()

    server = fastmcp_cls(
        'careerflow',
        instructions=(
            'Read-only market data for Kazakhstan IT jobs from careerflow.live. '
            'No authentication required. Always cite vacancy URLs when recommending postings.'
        ),
    )

    def _make_client() -> CareerFlowClient:
        if client_factory is not None:
            return client_factory()
        return CareerFlowClient(base_url=api_url)

    @server.tool(
        name='market_overview',
        description=(
            'Get a read-only snapshot of Kazakhstan IT job market activity: open vacancies, '
            'Kazakhstan vs remote split, new postings in the last 7 days, source breakdown, '
            'top professions, and top skills. Accepts optional profession name/alias '
            '(e.g. "da", "ml", "Backend Developer"), place ("kz" or "remote"), and '
            'level ("junior", "junior-1-3", "middle", "senior", "lead").'
        ),
    )
    async def market_overview(
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_market_overview)(
                client, profession=profession, place=place, level=level,
            )

    @server.tool(
        name='search_vacancies',
        description=(
            'Search live IT vacancies open to candidates in Kazakhstan. Supports filtering by '
            'profession (single or comma-separated names/aliases like "da", "ds, ml", "be"), '
            'Kazakhstan city (e.g. "astana", "almaty"), work_format ("office", "hybrid", "remote"), '
            'eligibility ("kz", "worldwide", "kz_listed"), level ("junior", "junior-1-3", "middle", '
            '"senior", "lead"), free-text query, salary_only flag, place ("kz" or "remote"), '
            'source ("hh", "freehire", "himalayas", "remoteok"), and limit (1-50). '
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
        limit: int = 20,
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
                limit=limit,
            )

    @server.tool(
        name='top_skills',
        description=(
            'List the most demanded IT skills in Kazakhstan with vacancy share (%) and open counts. '
            'Omit profession for the entire IT market, or pass a profession name/alias '
            '(e.g. "da", "ml", "qa"), optional place ("kz" or "remote"), level, and limit (1-30).'
        ),
    )
    async def top_skills(
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        limit: int = 15,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_top_skills)(
                client, profession=profession, place=place, level=level, limit=limit,
            )

    @server.tool(
        name='salary_stats',
        description=(
            'Get monthly salary percentiles (p25, median, p75) separated by currency (KZT, USD, EUR) '
            'for an IT profession in Kazakhstan. Pass a profession name or alias (e.g. "da", "ml", '
            '"Backend Developer") and optional place ("kz" or "remote") and level.'
        ),
    )
    async def salary_stats(
        profession: str,
        place: str | None = None,
        level: str | None = None,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_salary_stats)(
                client, profession=profession, place=place, level=level,
            )

    @server.tool(
        name='compare_professions',
        description=(
            'Compare 2 to 6 IT professions side by side on Kazakhstan market demand: open vacancies, '
            'KZ vs remote split, new postings in the last 7 days, junior share, monthly salary '
            'percentiles (p25, median, p75, count, with_salary), sources, updated date, and top 5 skills. '
            'Pass professions as a list of names or aliases (e.g. ["da", "ds", "de"]) plus optional place and level.'
        ),
    )
    async def compare_professions(
        professions: list[str],
        place: str | None = None,
        level: str | None = None,
    ) -> dict[str, Any]:
        async with _make_client() as client:
            return await _safe_tool(tool_compare_professions)(
                client, professions=professions, place=place, level=level,
            )

    @server.tool(
        name='match_skills_to_vacancies',
        description=(
            'Match a list of candidate skills (e.g. ["python", "sql", "docker"]) against live open '
            'vacancies for Kazakhstan. Returns readiness counts, most frequently missing skills, '
            'and top matching vacancies filtered by optional profession (single or comma-separated '
            'like "ds, ml"), place, city, work_format, eligibility, level, missing_max '
            '(default 1 = ready to apply; pass null to inspect all), and limit (1-25).'
        ),
    )
    async def match_skills_to_vacancies(
        skills: list[str],
        profession: str | None = None,
        place: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        level: str | None = None,
        missing_max: int | None = 1,
        limit: int = 20,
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
                missing_max=missing_max,
                limit=limit,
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
