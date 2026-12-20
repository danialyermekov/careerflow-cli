"""Shared read-only MCP market-tool registration used by both local stdio and remote HTTP servers.

Keeping every public market tool registered in one place prevents the local stdio server
(`careerflow mcp`) and the hosted streamable-HTTP endpoint (`https://careerflow.live/mcp`)
from drifting apart.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from careerflow_cli.api import (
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
_CountryParam = Literal['KZ', 'RU']
_PlaceParam = Literal['country', 'remote']
_WorkFormatParam = Literal['office', 'hybrid', 'remote']
_EligibilityParam = Literal['kz', 'kz_listed', 'ru', 'ru_listed', 'worldwide']
_LevelParam = Literal['junior', 'junior-1-3', 'middle', 'senior', 'lead']
_SourceParam = Literal['hh', 'freehire', 'himalayas', 'remoteok']

assert set(_CountryParam.__args__) == set(MCP_COUNTRIES)
assert set(_PlaceParam.__args__) == set(PLACE_VALUES)
assert set(_WorkFormatParam.__args__) == set(WORK_FORMATS)
assert set(_EligibilityParam.__args__) == set(ELIGIBILITY_VALUES)
assert set(_LevelParam.__args__) == set(VACANCY_LEVELS)
assert set(_SourceParam.__args__) == set(VACANCY_SOURCES)

READONLY_MARKET_TOOL_NAMES: tuple[str, ...] = (
    'market_overview',
    'search_vacancies',
    'top_skills',
    'salary_stats',
    'compare_professions',
    'match_skills_to_vacancies',
    'role_brief',
    'get_cities_breakdown',
    'profession_trend',
    'skill_trend',
    'rising_skills',
    'what_if_skills',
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
    from careerflow_cli.mcp_extras import tool_get_cities_breakdown, tool_role_brief
    from careerflow_cli.mcp_server import (
        _compact_vacancy,
        tool_compare_professions,
        tool_market_overview,
        tool_match_skills_to_vacancies,
        tool_salary_stats,
        tool_search_vacancies,
        tool_top_skills,
    )
    from careerflow_cli.trends import tool_profession_trend, tool_rising_skills, tool_skill_trend
    from careerflow_cli.whatif import tool_what_if_skills

    @server.tool(
        name='market_overview',
        description=(
            'Daily-updated IT market snapshot: open counts, in-country vs remote, 7d new, '
            'sources, top professions/skills. Filters: country, profession/alias, place, level.'
        ),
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
            'Search IT vacancies (updated daily). Filters: profession (single or comma-separated aliases), '
            'city, work_format, eligibility, level, query, salary_only, min_salary (e.g. 500k, 200k₽, $3k), '
            'exclude (comma-separated), since (24h|3d|7d|2w), dedupe, place, source, limit (1-50). '
            'aggregates.with_salary includes hourly (salary_stats excludes hourly). '
            'exclude_seen=True skips seen_bucket; hide_applied=True needs login. No descriptions.'
            if allow_local_state
            else (
                'Search IT vacancies (updated daily, read-only). Filters: profession (single or comma-separated aliases), '
                'city, work_format, eligibility, level, query, salary_only, min_salary (e.g. 500k, 200k₽, $3k), '
                'exclude, since (24h|3d|7d|2w), dedupe, place, source, limit (1-50). No descriptions.'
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
        description=(
            'Top IT skills by vacancy share (%) and open count (updated daily). '
            'Filters: country, optional profession/alias, place, level, limit (1-30).'
        ),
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
        description=(
            'Monthly salary percentiles (p25, median, p75, n) by currency (KZT/RUB/USD/EUR), updated daily. '
            'with_salary counts month/annual postings only (excludes hourly). '
            'Pass profession/alias plus optional country, place, level.'
        ),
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
        name='compare_professions',
        description=(
            'Compare 2-6 IT professions side by side (updated daily): open, in-country/remote, 7d new, '
            'junior share, salary percentiles, sources, top 5 skills. Pass professions list, country, place, level.'
        ),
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
            'Match candidate skills against daily-updated vacancies. Returns counts (all, missing_0, '
            'missing_1, missing_2_3), ready_count (missing_0+missing_1), matched_count (passing missing_max), '
            'top_missing_skills, and top matches (with_salary includes hourly; salary_stats excludes hourly). '
            'Filters: profession (single or comma-separated), place, city, work_format, eligibility, level, '
            'since (24h|3d|7d|2w), min_salary, exclude, dedupe, missing_max (default 1; null=all), limit (1-25), '
            'exclude_seen (default True), mark_seen, seen_bucket, hide_applied.'
            if allow_local_state
            else (
                'Match candidate skills against daily-updated vacancies (read-only). Pass skills list plus optional '
                'profession, place, city, work_format, eligibility, level, since, min_salary, exclude, dedupe, '
                'missing_max (default 1), limit (1-25).'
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
        description=(
            'Single-turn dossier for one IT role (updated daily): open, 7d new, salaries (with n), '
            'top 10 skills, sources, top cities (juniors omitted when place/level filtered).'
        ),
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
        description=(
            'City & remote breakdown (updated daily): server open counts per city plus sampled '
            'office/hybrid/remote split, salaries, and top skills. Optional profession, level, source, top (1-30).'
        ),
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
        return await safe_wrap(tool_what_if_skills)(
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
