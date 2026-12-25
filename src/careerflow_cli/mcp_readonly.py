"""Shared read-only MCP market-tool registration used by both local stdio and remote HTTP servers.

Keeping every public market tool registered in one place prevents the local stdio server
(`careerflow mcp`) and the hosted streamable-HTTP endpoint (`https://careerflow.live/mcp`)
from drifting apart.
"""
# pyright: reportInvalidTypeForm=false
# The parameters below take their JSON Schema hints from tables, which a type checker cannot follow.
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from careerflow_cli.api import (
    BREAKDOWN_DIMENSIONS,
    ELIGIBILITY_VALUES,
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
    CareerFlowClient,
)
from careerflow_cli.config import COUNTRIES
from careerflow_cli.professions import PLACE_VALUES
from careerflow_cli.seen_store import DEFAULT_SEEN_BUCKET

MCP_COUNTRIES: tuple[str, ...] = tuple(c.upper() for c in COUNTRIES)


def _str_enum_hint(values: tuple[str, ...]) -> Any:
    """Attach JSON Schema `enum` hints to a `str` parameter without breaking case/synonym normalization."""
    try:
        from pydantic import WithJsonSchema
    except ImportError:
        return str
    return Annotated[str, WithJsonSchema({'type': 'string', 'enum': list(values)})]


_CountryParam = _str_enum_hint(MCP_COUNTRIES)
_PlaceParam = _str_enum_hint(PLACE_VALUES)
_WorkFormatParam = _str_enum_hint(WORK_FORMATS)
_EligibilityParam = _str_enum_hint(ELIGIBILITY_VALUES)
_LevelParam = _str_enum_hint(VACANCY_LEVELS)
_SourceParam = _str_enum_hint(VACANCY_SOURCES)
_BreakdownDimensionParam = _str_enum_hint(BREAKDOWN_DIMENSIONS)

READONLY_MARKET_TOOL_NAMES: tuple[str, ...] = (
    'market_overview',
    'search_vacancies',
    'top_skills',
    'salary_stats',
    'skill_brief',
    'compare_professions',
    'match_skills_to_vacancies',
    'role_brief',
    'get_cities_breakdown',
    'profession_trend',
    'skill_trend',
    'rising_skills',
    'what_if_skills',
    'salary_trend',
    'market_breakdown_trend',
    'hiring_velocity',
    'top_companies_weekly',
    'compare_cities',
)


def register_readonly_market_tools(
    server: Any,
    get_client: Callable[[], CareerFlowClient],
    *,
    tool_opts: dict[str, Any],
    safe_wrap: Callable[[Callable[..., Any]], Callable[..., Any]],
    seen_path: Path | None = None,
    allow_local_state: bool = True,
) -> None:
    """Register all read-only KZ/RU market tools on `server` (shared by stdio and remote HTTP)."""
    from careerflow_cli.analytics_history import (
        tool_hiring_velocity,
        tool_market_breakdown_trend,
        tool_salary_trend,
        tool_top_companies_weekly,
    )
    from careerflow_cli.compare_cities import empty_cities, tool_compare_cities
    from careerflow_cli.mcp_extras import city_note, tool_get_cities_breakdown, tool_hint, tool_role_brief
    from careerflow_cli.mcp_server import (
        _compact_vacancy,
        tool_compare_professions,
        tool_market_overview,
        tool_match_skills_to_vacancies,
        tool_salary_stats,
        tool_search_vacancies,
        tool_skill_brief,
        tool_top_skills,
    )
    from careerflow_cli.trends import tool_profession_trend, tool_rising_skills, tool_skill_trend
    from careerflow_cli.whatif import tool_what_if_skills

    @server.tool(
        name='market_overview',
        description='Daily IT market snapshot: open, in-country/remote, 7d new, sources, top roles/skills.',
        **tool_opts,
    )
    async def market_overview(
        profession: str | None = None,
        place: _PlaceParam | None = None,
        level: _LevelParam | None = None,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_market_overview)(
            get_client(), profession=profession, place=place, level=level, country=country,
        )

    @server.tool(
        name='search_vacancies',
        description=(
            'Search daily-updated IT vacancies (no descriptions). Filters: profession (or CSV aliases), city, '
            'work_format, eligibility, level, query, salary_only, min_salary, exclude, since, dedupe, place, '
            'source, limit (1-50). with_salary includes hourly; exclude_seen skips seen_bucket; hide_applied needs login.'
            if allow_local_state
            else (
                'Search daily-updated IT vacancies (read-only, no descriptions). Filters: profession (or CSV aliases), '
                'city, work_format, eligibility, level, query, salary_only, min_salary, exclude, since, dedupe, place, '
                'source, limit (1-50).'
            )
        ),
        **tool_opts,
    )
    async def search_vacancies(
        profession: str | None = None,
        city: str | None = None,
        work_format: _WorkFormatParam | None = None,
        eligibility: _EligibilityParam | None = None,
        level: _LevelParam | None = None,
        query: str | None = None,
        salary_only: bool = False,
        min_salary: str | None = None,
        exclude: str | None = None,
        since: str | None = None,
        dedupe: bool = False,
        place: _PlaceParam | None = None,
        source: _SourceParam | None = None,
        country: _CountryParam = 'KZ',
        limit: int = 20,
        exclude_seen: bool = True,
        mark_seen: bool = False,
        seen_bucket: str = DEFAULT_SEEN_BUCKET,
        hide_applied: bool = False,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_search_vacancies)(
            get_client(),
            profession=profession,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            level=level,
            query=query,
            salary_only=salary_only,
            min_salary=min_salary,
            exclude=exclude,
            since=since,
            dedupe=dedupe,
            place=place,
            source=source,
            country=country,
            limit=limit,
            exclude_seen=exclude_seen if allow_local_state else False,
            mark_seen=mark_seen if allow_local_state else False,
            seen_bucket=seen_bucket,
            hide_applied=hide_applied if allow_local_state else False,
            seen_path=seen_path if allow_local_state else None,
        )

    @server.tool(
        name='top_skills',
        description='Top IT skills by share (%) and open count (updated daily). Optional role, place, level, limit.',
        **tool_opts,
    )
    async def top_skills(
        profession: str | None = None,
        place: _PlaceParam | None = None,
        level: _LevelParam | None = None,
        country: _CountryParam = 'KZ',
        limit: int = 15,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_top_skills)(
            get_client(), profession=profession, place=place, level=level, country=country, limit=limit,
        )

    @server.tool(
        name='salary_stats',
        description='Monthly salary p25/median/p75/n by currency (excludes hourly; min_sample=5), in total and by level. Pass role + optional filters.',
        **tool_opts,
    )
    async def salary_stats(
        profession: str,
        place: _PlaceParam | None = None,
        level: _LevelParam | None = None,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_salary_stats)(
            get_client(), profession=profession, place=place, level=level, country=country,
        )

    @server.tool(
        name='skill_brief',
        description=(
            'One skill on the market: open vacancies asking for it, 7d new, junior, salaries (with n) in total and by level, '
            'professions that ask for it, skills asked for along with it, free courses in `lang`.'
        ),
        **tool_opts,
    )
    async def skill_brief(skill: str, country: _CountryParam = 'KZ', lang: Literal['en', 'ru', 'kk'] = 'en') -> dict[str, Any]:
        return await safe_wrap(tool_skill_brief)(get_client(), skill=skill, country=country, lang=lang)

    @server.tool(
        name='compare_professions',
        description='Compare 2-6 IT roles: open, in-country/remote, 7d new, juniors, salaries, sources, top 5 skills.',
        **tool_opts,
    )
    async def compare_professions(
        professions: list[str],
        place: _PlaceParam | None = None,
        level: _LevelParam | None = None,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_compare_professions)(
            get_client(), professions=professions, place=place, level=level, country=country,
        )

    @server.tool(
        name='match_skills_to_vacancies',
        description=(
            'Match skills to daily-updated vacancies: counts (all, missing_0, missing_1, missing_2_3), '
            'ready_count (0+1), matched_count (<=missing_max), top_missing_skills, top matches (with_salary includes '
            'hourly). Filters: profession, place, city, work_format, eligibility, level, since, min_salary, exclude, '
            'dedupe, missing_max (default 1), limit (1-25), exclude_seen, mark_seen, hide_applied.'
            if allow_local_state
            else (
                'Match skills to daily-updated vacancies (read-only): counts, ready_count, matched_count, '
                'top_missing_skills, top matches. Pass skills + optional filters, missing_max (default 1), limit (1-25).'
            )
        ),
        **tool_opts,
    )
    async def match_skills_to_vacancies(
        skills: list[str] | None = None,
        profession: str | None = None,
        place: _PlaceParam | None = None,
        city: str | None = None,
        work_format: _WorkFormatParam | None = None,
        eligibility: _EligibilityParam | None = None,
        level: _LevelParam | None = None,
        since: str | None = None,
        min_salary: str | None = None,
        exclude: str | None = None,
        dedupe: bool = False,
        country: _CountryParam = 'KZ',
        missing_max: int | None = 1,
        limit: int = 20,
        exclude_seen: bool = True,
        mark_seen: bool = False,
        seen_bucket: str = DEFAULT_SEEN_BUCKET,
        hide_applied: bool = False,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_match_skills_to_vacancies)(
            get_client(),
            skills=skills,
            profession=profession,
            place=place,
            city=city,
            work_format=work_format,
            eligibility=eligibility,
            level=level,
            since=since,
            min_salary=min_salary,
            exclude=exclude,
            dedupe=dedupe,
            country=country,
            missing_max=missing_max,
            limit=limit,
            exclude_seen=exclude_seen if allow_local_state else False,
            mark_seen=mark_seen if allow_local_state else False,
            seen_bucket=seen_bucket,
            hide_applied=hide_applied if allow_local_state else False,
            seen_path=seen_path if allow_local_state else None,
        )

    @server.tool(
        name='role_brief',
        description='Single-turn role dossier: open, 7d new, salaries (with n), top 10 skills, sources, top cities, professions close by skills.',
        **tool_opts,
    )
    async def role_brief(
        profession: str,
        country: _CountryParam = 'KZ',
        place: _PlaceParam | None = None,
        level: _LevelParam | None = None,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_role_brief)(
            get_client(), profession=profession, country=country, place=place, level=level,
        )

    @server.tool(
        name='get_cities_breakdown',
        description='City & remote split: server city counts plus sampled formats, salaries, top skills.',
        **tool_opts,
    )
    async def get_cities_breakdown(
        profession: str | None = None,
        country: _CountryParam = 'KZ',
        level: _LevelParam | None = None,
        source: _SourceParam | None = None,
        top: int = 15,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_get_cities_breakdown)(
            get_client(), profession=profession, country=country, level=level, source=source, top=top,
        )

    @server.tool(
        name='profession_trend',
        description='Daily open-vacancy trend, % change & 7d new for one role (days=7..90, KZ|RU). Reports days_counted & insufficient_history.',
        **tool_opts,
    )
    async def profession_trend(
        profession: str,
        days: int = 30,
        country: _CountryParam = 'KZ',
        place: _PlaceParam | None = None,
        level: _LevelParam | None = None,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_profession_trend)(
            get_client(), profession=profession, days=days, country=country, place=place, level=level,
        )

    @server.tool(
        name='skill_trend',
        description='Daily demand share & pp change for skills (list/CSV, optional role, days=7..90, KZ|RU). Reports days_counted & insufficient_history.',
        **tool_opts,
    )
    async def skill_trend(
        skills: list[str] | str,
        profession: str | None = None,
        days: int = 30,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_skill_trend)(
            get_client(), skills=skills, profession=profession, days=days, country=country,
        )

    @server.tool(
        name='rising_skills',
        description='Top rising (>=+1 pp) & falling (<=-1 pp) skills (optional role, days=7..90, KZ|RU, min_sample=5, insufficient_history guard).',
        **tool_opts,
    )
    async def rising_skills(
        profession: str | None = None,
        days: int = 30,
        country: _CountryParam = 'KZ',
        limit: int = 5,
    ) -> dict[str, Any]:
        return await safe_wrap(tool_rising_skills)(
            get_client(), profession=profession, days=days, country=country, limit=limit,
        )

    @server.tool(
        name='what_if_skills',
        description='Simulate adding add_skills to skills: before/after ready counts & unlocked jobs.',
        **tool_opts,
    )
    async def what_if_skills(
        add_skills: list[str] | str,
        skills: list[str] | str | None = None,
        profession: str | None = None,
        place: _PlaceParam | None = None,
        city: str | None = None,
        work_format: _WorkFormatParam | None = None,
        eligibility: _EligibilityParam | None = None,
        level: _LevelParam | None = None,
        country: _CountryParam = 'KZ',
        missing_max: int = 1,
        limit: int = 10,
    ) -> dict[str, Any]:
        data = await safe_wrap(tool_what_if_skills)(
            get_client(),
            add_skills=add_skills,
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
            compact_fn=_compact_vacancy,
        )
        return data if 'error' in data else {**data, **city_note(city, data['country'], data['after']['all'])}

    @server.tool(
        name='salary_trend',
        description='Daily monthly salary quantiles (p25/median/p75, min_sample=5) & salary share over 7-365d.',
        **tool_opts,
    )
    async def salary_trend(
        profession: str | None = None,
        level: _LevelParam | None = None,
        currency: str | None = None,
        days: int = 30,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_salary_trend)(
            get_client(), profession=profession, level=level, currency=currency, days=days, country=country,
        )

    @server.tool(
        name='market_breakdown_trend',
        description='Daily market share trend by level, experience, work_format, eligibility, city, or source.',
        **tool_opts,
    )
    async def market_breakdown_trend(
        dimension: _BreakdownDimensionParam,
        profession: str | None = None,
        days: int = 30,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_market_breakdown_trend)(
            get_client(), dimension=dimension, profession=profession, days=days, country=country,
        )

    @server.tool(
        name='hiring_velocity',
        description='Daily open, new, closed vacancies, net flow, median days open & unique companies (7-365d).',
        **tool_opts,
    )
    async def hiring_velocity(
        profession: str | None = None,
        days: int = 30,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_hiring_velocity)(
            get_client(), profession=profession, days=days, country=country,
        )

    @server.tool(
        name='top_companies_weekly',
        description='Weekly top hiring companies (1-52w): open count, WoW change, salary count, top roles.',
        **tool_opts,
    )
    async def top_companies_weekly(
        weeks: int = 8,
        limit: int = 15,
        country: _CountryParam = 'KZ',
    ) -> dict[str, Any]:
        return await safe_wrap(tool_top_companies_weekly)(
            get_client(), weeks=weeks, limit=limit, country=country,
        )

    @server.tool(
        name='compare_cities',
        description='Compare 2-6 cities (KZ/RU, auto-detects country or accepts city:kz/city:ru): open, share, formats, salaries (n>=5), top skills & roles.',
        **tool_opts,
    )
    async def compare_cities(
        cities: list[str] | str,
        profession: str | None = None,
        level: _LevelParam | None = None,
        source: _SourceParam | None = None,
        country: _CountryParam | None = None,
    ) -> dict[str, Any]:
        data = await safe_wrap(tool_compare_cities)(
            get_client(),
            cities=cities,
            profession=profession,
            level=level,
            source=source,
            country=country,
        )
        notes = [tool_hint(hint) for hint in empty_cities(data.get('cities') or [])]
        return {**data, **({'note': ' '.join(notes)} if notes else {})}


def create_readonly_mcp_server(
    *,
    api_url: str | None = None,
    client_factory: Callable[[], CareerFlowClient] | None = None,
    fastmcp_cls: Any = None,
    warmup: bool = False,
) -> Any:
    """Create a read-only FastMCP instance exposing only public KZ/RU market tools (no login or local files)."""
    from careerflow_cli.mcp_server import create_mcp_server

    return create_mcp_server(
        api_url=api_url,
        client_factory=client_factory,
        fastmcp_cls=fastmcp_cls,
        warmup=warmup,
        readonly=True,
    )
