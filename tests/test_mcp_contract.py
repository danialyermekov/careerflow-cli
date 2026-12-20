"""Contract snapshot tests locking the response key schemas of every MCP tool.

Policy: renaming or removing any response key is a breaking contract change and is
allowed ONLY in a minor release (`0.X.0`) with an explicit note in `CHANGELOG.md`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.mcp_extras import (
    tool_get_cities_breakdown,
    tool_get_my_profile,
    tool_role_brief,
    tool_saved_searches,
)
from careerflow_cli.mcp_server import (
    _compact_vacancy,
    create_mcp_server,
    tool_compare_professions,
    tool_list_applications,
    tool_manage_seen,
    tool_market_overview,
    tool_match_skills_to_vacancies,
    tool_salary_stats,
    tool_search_vacancies,
    tool_top_skills,
    tool_track_application,
)
from careerflow_cli.trends import tool_profession_trend, tool_rising_skills, tool_skill_trend
from careerflow_cli.whatif import tool_what_if_skills


def _key_shape(obj: Any) -> Any:
    """Recursively extract a deterministic key-structure snapshot (ignoring values)."""
    if isinstance(obj, dict):
        return {k: _key_shape(v) for k, v in sorted(obj.items())}
    if isinstance(obj, list):
        if not obj:
            return []
        if isinstance(obj[0], dict):
            # Merge keys across list elements so optional item fields are captured stably.
            merged: dict[str, Any] = {}
            for item in obj:
                if isinstance(item, dict):
                    for k, v in item.items():
                        if k not in merged or (merged[k] == 'scalar' and isinstance(v, (dict, list))):
                            merged[k] = _key_shape(v)
            return [dict(sorted(merged.items()))]
        return ['scalar']
    return 'scalar'


def _contract_mock_client(*, authenticated: bool = False) -> CareerFlowClient:
    vac_items = [
        {
            'id': 'hh-1',
            'source': 'hh',
            'source_id': '101',
            'title': 'Senior Data Analyst',
            'company': 'Kaspi',
            'profession': 'Data Analyst',
            'seniority': 'senior',
            'location_country': 'KZ',
            'location_city': 'almaty',
            'work_format': 'office',
            'eligibility': 'kz',
            'salary_min': 900000,
            'salary_max': 1200000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': '2026-12-19',
            'skills': ['sql', 'python'],
            'url': 'https://hh.kz/vacancy/101',
        },
        {
            'id': 'fh-2',
            'source': 'freehire',
            'source_id': '202',
            'title': 'Remote BI Analyst',
            'company': 'GlobalCo',
            'profession': 'Data Analyst',
            'seniority': 'middle',
            'is_remote': True,
            'worldwide': True,
            'work_format': 'remote',
            'eligibility': 'worldwide',
            'salary_min': 3500,
            'salary_max': 5000,
            'salary_currency': 'USD',
            'salary_period': 'month',
            'published_at': '2026-12-19',
            'skills': ['sql', 'python', 'power bi'],
            'url': 'https://freehire.me/jobs/202',
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == '/market/history':
            if request.url.params.get('profession'):
                return httpx.Response(
                    200,
                    json={
                        'updated': '2026-12-19',
                        'snapshot': {'open': 85, 'country': 35, 'remote': 50, 'sources': {'hh': 30, 'freehire': 55}},
                        'series': [{'day': '2026-12-19', 'open': 85, 'new': 8, 'reconstructed': False}],
                        'skills': [{'skill': 'sql', 'share': 0.72, 'count': 61}, {'skill': 'python', 'share': 0.50, 'count': 42}],
                    },
                )
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 300, 'country': 120, 'remote': 180, 'sources': {'hh': 110, 'freehire': 190}},
                    'series': [{'day': '2026-12-19', 'open': 300, 'new': 25, 'reconstructed': False}],
                    'professions': [{'profession': 'Data Analyst', 'open': 85, 'change': 4}],
                    'skills': [{'skill': 'sql', 'share': 0.65, 'count': 195}],
                },
            )
        if path == '/market/skills/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'counted_since': '2026-12-16',
                    'compared_from': '2026-12-18',
                    'dates': ['2026-12-18', '2026-12-19'],
                    'totals': [80, 85],
                    'reconstructed': [False, False],
                    'skills': [
                        {'skill': 'sql', 'open': 61, 'share': 0.72, 'change': 0.03, 'series': [55, 61], 'shares': [0.69, 0.72]},
                        {'skill': 'excel', 'open': 25, 'share': 0.29, 'change': -0.02, 'series': [25, 25], 'shares': [0.31, 0.29]},
                    ],
                },
            )
        if path == '/market/salaries':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'profession': 'Data Analyst',
                    'with_salary': 12,
                    'groups': [{'currency': 'KZT', 'period': 'month', 'p25': 500000, 'median': 750000, 'p75': 1000000, 'count': 10}],
                },
            )
        if path == '/market/juniors':
            return httpx.Response(
                200,
                json={
                    'open': 300,
                    'junior': 25,
                    'professions': [
                        {'profession': 'Data Analyst', 'junior': 8, 'open': 85, 'share': 0.094},
                        {'profession': 'Data Scientist', 'junior': 3, 'open': 42, 'share': 0.071},
                    ],
                },
            )
        if path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 2,
                    'sources': {'hh': 1, 'freehire': 1},
                    'with_salary': 2,
                    'cities': [{'city': 'almaty', 'count': 1}],
                    'items': vac_items,
                },
            )
        if path == '/market/vacancies/match' and request.method == 'POST':
            matched_items = [
                {**vac_items[0], 'matched_skills': ['sql', 'python'], 'missing_skills': []},
                {**vac_items[1], 'matched_skills': ['sql', 'python'], 'missing_skills': ['power bi']},
            ]
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 2,
                    'offset': 0,
                    'counts': {'all': 2, 'exact': 1, 'one': 1, 'almost': 0, 'matched': 2},
                    'top_missing': [{'skill': 'power bi', 'count': 1, 'only_missing': 1}],
                    'sources': {'hh': 1, 'freehire': 1},
                    'with_salary': 2,
                    'cities': [{'city': 'almaty', 'count': 1}],
                    'items': matched_items,
                },
            )
        if path == '/applications' and request.method == 'GET':
            return httpx.Response(
                200,
                json={
                    'items': [
                        {
                            'id': 'app-1',
                            'title': 'Senior Data Analyst',
                            'company': 'Kaspi',
                            'status': 'applied',
                            'source': 'hh',
                            'source_id': '101',
                            'url': 'https://hh.kz/vacancy/101',
                            'note': 'sent',
                            'created_at': '2026-12-19T10:00:00Z',
                            'updated_at': '2026-12-19T10:00:00Z',
                        },
                    ],
                },
            )
        if path == '/applications/import' and request.method == 'POST':
            return httpx.Response(
                200,
                json={
                    'title': 'ML Engineer',
                    'company': 'AI Lab',
                    'url': 'https://hh.kz/vacancy/999',
                    'source': 'hh',
                    'source_id': '999',
                },
            )
        if path == '/applications' and request.method == 'POST':
            return httpx.Response(
                201,
                json={
                    'id': 'app-2',
                    'title': 'ML Engineer',
                    'company': 'AI Lab',
                    'status': 'applied',
                    'url': 'https://hh.kz/vacancy/999',
                    'note': 'test',
                },
            )
        return httpx.Response(404)

    return CareerFlowClient(
        transport=httpx.MockTransport(handler),
        token='tok-test' if authenticated else None,
        retries=0,
    )


EXPECTED_REGISTERED_TOOLS = {
    'market_overview',
    'role_brief',
    'search_vacancies',
    'match_skills_to_vacancies',
    'compare_professions',
    'top_skills',
    'salary_stats',
    'get_cities_breakdown',
    'get_my_profile',
    'saved_searches',
    'manage_seen',
    'track_application',
    'list_applications',
    'profession_trend',
    'skill_trend',
    'rising_skills',
    'what_if_skills',
}

EXPECTED_SCHEMAS: dict[str, dict[str, Any]] = {
    'compare_professions': {
        'country': 'scalar',
        'level': 'scalar',
        'min_sample_per_currency': 'scalar',
        'place': 'scalar',
        'professions': [{
            'in_country': 'scalar',
            'junior_open': 'scalar',
            'junior_share_pct': 'scalar',
            'new_7d': 'scalar',
            'open': 'scalar',
            'profession': 'scalar',
            'remote': 'scalar',
            'salaries': [{'count': 'scalar', 'currency': 'scalar', 'median': 'scalar', 'p25': 'scalar', 'p75': 'scalar', 'period': 'scalar'}],
            'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'},
            'top_skills': ['scalar'],
            'with_salary': 'scalar',
        }],
        'updated': 'scalar',
    },
    'get_cities_breakdown': {
        'country': 'scalar',
        'level': 'scalar',
        'locations': [{
            'count_source': 'scalar',
            'location': 'scalar',
            'open': 'scalar',
            'sample_formats': {'hybrid': 'scalar', 'office': 'scalar', 'remote': 'scalar'},
            'sample_hourly': 'scalar',
            'sample_top_skills': ['scalar'],
            'sample_with_salary': 'scalar',
            'sampled_open': 'scalar',
            'share_pct': 'scalar',
            'slug': 'scalar',
        }],
        'min_sample_per_currency': 'scalar',
        'profession': 'scalar',
        'sample_note': 'scalar',
        'sample_size': 'scalar',
        'source': 'scalar',
        'top_cities_note': 'scalar',
        'total_open': 'scalar',
        'updated': 'scalar',
    },
    'get_my_profile': {
        'authenticated': 'scalar',
        'country': 'scalar',
        'default_place': 'scalar',
        'lang': 'scalar',
        'saved_searches': ['scalar'],
        'skills': ['scalar'],
        'skills_source': 'scalar',
    },
    'list_applications': {
        'items': [{
            'company': 'scalar',
            'id': 'scalar',
            'note': 'scalar',
            'status': 'scalar',
            'title': 'scalar',
            'updated_at': 'scalar',
            'url': 'scalar',
        }],
        'summary': {'answer_rate': 'scalar', 'missing_in_rejections': [], 'reached': {}, 'total': 'scalar'},
        'total': 'scalar',
    },
    'manage_seen': {
        'action': 'scalar',
        'buckets': {},
        'total': 'scalar',
    },
    'market_overview': {
        'country': 'scalar',
        'in_country': 'scalar',
        'new_7d': 'scalar',
        'open': 'scalar',
        'remote': 'scalar',
        'scope': {'country': 'scalar', 'level': 'scalar', 'place': 'scalar', 'profession': 'scalar'},
        'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'},
        'top_professions': [{'change': 'scalar', 'open': 'scalar', 'profession': 'scalar'}],
        'top_skills': [{'share_pct': 'scalar', 'skill': 'scalar'}],
        'updated': 'scalar',
    },
    'match_skills_to_vacancies': {
        'aggregates': {
            'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'},
            'top_missing_skills': [{'count': 'scalar', 'only_missing': 'scalar', 'skill': 'scalar'}],
            'with_salary': 'scalar',
        },
        'country': 'scalar',
        'counts': {'all': 'scalar', 'missing_0': 'scalar', 'missing_1': 'scalar', 'missing_2_3': 'scalar'},
        'filters': {'seen_bucket': 'scalar', 'seen_skipped': 'scalar'},
        'items': [{
            'applied_status': 'scalar',
            'company': 'scalar',
            'eligibility': 'scalar',
            'fit': {'matched': 'scalar', 'missing': [], 'total': 'scalar'},
            'level': 'scalar',
            'place': 'scalar',
            'profession': 'scalar',
            'published_at': 'scalar',
            'salary': 'scalar',
            'salary_period': 'scalar',
            'skills': ['scalar'],
            'source': 'scalar',
            'title': 'scalar',
            'url': 'scalar',
            'work_format': 'scalar',
        }],
        'matched_count': 'scalar',
        'missing_max': 'scalar',
        'page_aggregates': {'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'}, 'with_salary': 'scalar'},
        'ready_count': 'scalar',
        'skills': ['scalar'],
        'total_open': 'scalar',
        'updated': 'scalar',
    },
    'role_brief': {
        'country': 'scalar',
        'in_country': 'scalar',
        'junior_open': 'scalar',
        'junior_share_pct': 'scalar',
        'level': 'scalar',
        'min_sample_per_currency': 'scalar',
        'new_7d': 'scalar',
        'open': 'scalar',
        'place': 'scalar',
        'profession': 'scalar',
        'remote': 'scalar',
        'salaries': [{'count': 'scalar', 'currency': 'scalar', 'median': 'scalar', 'p25': 'scalar', 'p75': 'scalar', 'period': 'scalar'}],
        'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'},
        'top_cities': [{'city': 'scalar', 'label': 'scalar', 'open': 'scalar'}],
        'top_cities_note': 'scalar',
        'top_skills': [{'open': 'scalar', 'share_pct': 'scalar', 'skill': 'scalar'}],
        'updated': 'scalar',
        'with_salary': 'scalar',
    },
    'salary_stats': {
        'country': 'scalar',
        'groups': [{'count': 'scalar', 'currency': 'scalar', 'median': 'scalar', 'p25': 'scalar', 'p75': 'scalar', 'period': 'scalar'}],
        'level': 'scalar',
        'min_sample_per_currency': 'scalar',
        'place': 'scalar',
        'profession': 'scalar',
        'total_open': 'scalar',
        'updated': 'scalar',
        'with_salary': 'scalar',
    },
    'saved_searches': {
        'count': 'scalar',
        'searches': [{'country': 'scalar', 'name': 'scalar', 'profession': 'scalar'}],
    },
    'search_vacancies': {
        'aggregates': {'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'}, 'with_salary': 'scalar'},
        'country': 'scalar',
        'filters': {'seen_bucket': 'scalar', 'seen_skipped': 'scalar'},
        'items': [{
            'applied_status': 'scalar',
            'company': 'scalar',
            'eligibility': 'scalar',
            'level': 'scalar',
            'place': 'scalar',
            'profession': 'scalar',
            'published_at': 'scalar',
            'salary': 'scalar',
            'salary_period': 'scalar',
            'skills': ['scalar'],
            'source': 'scalar',
            'title': 'scalar',
            'url': 'scalar',
            'work_format': 'scalar',
        }],
        'page_aggregates': {'sources': {'freehire.me': 'scalar', 'hh.kz': 'scalar'}, 'with_salary': 'scalar'},
        'returned': 'scalar',
        'total': 'scalar',
        'updated': 'scalar',
    },
    'top_skills': {
        'country': 'scalar',
        'level': 'scalar',
        'open_vacancies': 'scalar',
        'place': 'scalar',
        'profession': 'scalar',
        'skills': [{'open': 'scalar', 'share_pct': 'scalar', 'skill': 'scalar'}],
        'updated': 'scalar',
    },
    'track_application': {
        'application': {
            'company': 'scalar',
            'id': 'scalar',
            'note': 'scalar',
            'status': 'scalar',
            'title': 'scalar',
            'url': 'scalar',
        },
        'created': 'scalar',
        'marked_seen': 'scalar',
        'seen_bucket': 'scalar',
        'updated': 'scalar',
    },
    'profession_trend': {
        'change_abs': 'scalar',
        'change_pct': 'scalar',
        'comparable_days': 'scalar',
        'compared_from': 'scalar',
        'counted_since': 'scalar',
        'country': 'scalar',
        'days': 'scalar',
        'days_counted': 'scalar',
        'insufficient_history': 'scalar',
        'level': 'scalar',
        'min_sample': 'scalar',
        'new_7d': 'scalar',
        'note': 'scalar',
        'open_base': 'scalar',
        'open_now': 'scalar',
        'place': 'scalar',
        'profession': 'scalar',
        'series': [{'day': 'scalar', 'new': 'scalar', 'open': 'scalar', 'reconstructed': 'scalar'}],
        'updated': 'scalar',
    },
    'skill_trend': {
        'comparable_days': 'scalar',
        'compared_from': 'scalar',
        'counted_since': 'scalar',
        'country': 'scalar',
        'days': 'scalar',
        'days_counted': 'scalar',
        'insufficient_history': 'scalar',
        'min_sample': 'scalar',
        'not_found': [],
        'note': 'scalar',
        'open_now': 'scalar',
        'profession': 'scalar',
        'skills': [{
            'change_pp': 'scalar',
            'open_now': 'scalar',
            'series': [{'day': 'scalar', 'open': 'scalar', 'share_pct': 'scalar'}],
            'share_pct': 'scalar',
            'skill': 'scalar',
            'small_sample': 'scalar',
        }],
        'updated': 'scalar',
    },
    'rising_skills': {
        'comparable_days': 'scalar',
        'compared_from': 'scalar',
        'counted_since': 'scalar',
        'country': 'scalar',
        'days': 'scalar',
        'days_counted': 'scalar',
        'falling': [{'change_pp': 'scalar', 'open': 'scalar', 'share_pct': 'scalar', 'skill': 'scalar'}],
        'insufficient_history': 'scalar',
        'min_sample': 'scalar',
        'note': 'scalar',
        'open_now': 'scalar',
        'profession': 'scalar',
        'rising': [{'change_pp': 'scalar', 'open': 'scalar', 'share_pct': 'scalar', 'skill': 'scalar'}],
        'threshold_pp': 'scalar',
        'updated': 'scalar',
    },
    'what_if_skills': {
        'added_skills': ['scalar'],
        'after': {'all': 'scalar', 'exact': 'scalar', 'matched': 'scalar', 'missing_1': 'scalar', 'missing_2_3': 'scalar', 'ready': 'scalar'},
        'already_have': [],
        'base_skills': ['scalar'],
        'before': {'all': 'scalar', 'exact': 'scalar', 'matched': 'scalar', 'missing_1': 'scalar', 'missing_2_3': 'scalar', 'ready': 'scalar'},
        'country': 'scalar',
        'delta': {'exact': 'scalar', 'matched': 'scalar', 'ready': 'scalar'},
        'missing_max': 'scalar',
        'professions': ['scalar'],
        'unlocked_count_shown': 'scalar',
        'unlocked_vacancies': [],
        'updated': 'scalar',
    },
}


async def test_registered_tools_match_contract_list() -> None:
    class _FakeFastMCP:
        def __init__(self, name: str, instructions: str = '') -> None:
            self.tools: dict[str, Any] = {}

        def tool(self, *, name: str, description: str) -> Any:
            def dec(fn: Any) -> Any:
                self.tools[name] = fn
                return fn
            return dec

    mcp = create_mcp_server(fastmcp_cls=_FakeFastMCP, warmup=False)
    names = set(mcp.tools.keys())
    assert names == EXPECTED_REGISTERED_TOOLS
    assert set(EXPECTED_SCHEMAS) == EXPECTED_REGISTERED_TOOLS


async def test_all_mcp_tool_response_key_schemas_match_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen_path = tmp_path / 'agent_seen.json'
    monkeypatch.setattr('careerflow_cli.mcp_extras.load_config', lambda *_a, **_kw: UserConfig(lang='en', country='kz', skills=['Python', 'SQL']))
    monkeypatch.setattr(
        'careerflow_cli.mcp_extras.load_searches',
        lambda *_a, **_kw: {'da-kz': {'country': 'kz', 'profession': 'Data Analyst'}},
    )
    monkeypatch.setattr('careerflow_cli.mcp_extras.load_seen', lambda *_a, **_kw: set())

    client = _contract_mock_client(authenticated=True)
    async with client:
        actual: dict[str, Any] = {
            'market_overview': await tool_market_overview(client, country='KZ'),
            'role_brief': await tool_role_brief(client, profession='da', country='KZ'),
            'search_vacancies': await tool_search_vacancies(client, profession='da', country='KZ', seen_path=seen_path),
            'match_skills_to_vacancies': await tool_match_skills_to_vacancies(
                client, skills=['python', 'sql'], profession='da', country='KZ', seen_path=seen_path
            ),
            'compare_professions': await tool_compare_professions(client, professions=['da', 'ds'], country='KZ'),
            'top_skills': await tool_top_skills(client, profession='da', country='KZ'),
            'salary_stats': await tool_salary_stats(client, profession='da', country='KZ'),
            'get_cities_breakdown': await tool_get_cities_breakdown(client, profession='da', country='KZ'),
            'get_my_profile': await tool_get_my_profile(client),
            'saved_searches': await tool_saved_searches(client, action='list', compact_fn=_compact_vacancy),
            'manage_seen': await tool_manage_seen(action='list', seen_path=seen_path),
            'track_application': await tool_track_application(
                client, url='https://hh.kz/vacancy/999', status='applied', note='test', seen_path=seen_path
            ),
            'list_applications': await tool_list_applications(client),
            'profession_trend': await tool_profession_trend(client, profession='da', days=30, country='KZ'),
            'skill_trend': await tool_skill_trend(client, skills=['sql', 'excel'], profession='da', days=30, country='KZ'),
            'rising_skills': await tool_rising_skills(client, profession='da', days=30, country='KZ'),
            'what_if_skills': await tool_what_if_skills(
                client, skills=['python', 'sql'], add_skills=['pytorch'], profession='da', country='KZ', compact_fn=_compact_vacancy
            ),
        }

    for name, expected_shape in EXPECTED_SCHEMAS.items():
        assert _key_shape(actual[name]) == expected_shape, f'Response key contract drifted for MCP tool `{name}`'
