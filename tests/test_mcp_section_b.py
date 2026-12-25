"""TDD tests for Section B: MCP schema enums with synonym/case tolerance, MCP errors, and dropping duplicate kz/ru keys."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import (
    ELIGIBILITY_VALUES,
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
    CareerFlowClient,
)
from careerflow_cli.config import COUNTRIES
from careerflow_cli.mcp_server import (
    create_mcp_server,
    tool_compare_professions,
    tool_market_overview,
    tool_match_skills_to_vacancies,
)
from careerflow_cli.professions import PROFESSIONS, ProfessionNotFoundError, resolve_profession


def _extract_param_enum(prop_schema: dict[str, Any]) -> list[str] | None:
    if 'enum' in prop_schema:
        return list(prop_schema['enum'])
    for branch in prop_schema.get('anyOf') or ():
        if isinstance(branch, dict) and 'enum' in branch:
            return list(branch['enum'])
    return None


def _mock_client() -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 100, 'country': 60, 'remote': 40, 'sources': {'hh': 60}},
                    'series': [{'day': '2026-12-19', 'open': 100, 'new': 5, 'reconstructed': False}],
                    'skills': [{'skill': 'python', 'share': 0.8, 'open': 80}],
                },
            )
        if request.url.path == '/market/salaries':
            return httpx.Response(200, json={'open': 100, 'with_salary': 10, 'groups': []})
        if request.url.path == '/market/juniors':
            return httpx.Response(
                200,
                json={
                    'professions': [
                        {'profession': 'Data Analyst', 'junior': 5, 'share': 0.05},
                        {'profession': 'Data Scientist', 'junior': 2, 'share': 0.02},
                    ]
                },
            )
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 0, 'cities': [], 'items': []})
        return httpx.Response(404)

    return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)


def test_b1_mcp_schemas_expose_enums_matching_constants() -> None:
    pytest.importorskip('mcp')
    from careerflow_cli.mcp_server import (
        APPLICATION_STATUSES,
        MCP_COUNTRIES,
        REJECTION_REASONS,
        SAVED_SEARCH_ACTIONS,
        SEEN_ACTIONS,
    )
    from careerflow_cli.professions import PLACE_VALUES

    assert MCP_COUNTRIES == tuple(c.upper() for c in COUNTRIES)

    srv = create_mcp_server(client_factory=_mock_client, warmup=False)
    tools = {t.name: t.parameters for t in srv._tool_manager.list_tools()}

    expected_enums: dict[str, dict[str, tuple[str, ...]]] = {
        'market_overview': {'country': MCP_COUNTRIES, 'place': PLACE_VALUES, 'level': VACANCY_LEVELS},
        'search_vacancies': {
            'country': MCP_COUNTRIES,
            'work_format': WORK_FORMATS,
            'eligibility': ELIGIBILITY_VALUES,
            'level': VACANCY_LEVELS,
            'place': PLACE_VALUES,
            'source': VACANCY_SOURCES,
        },
        'top_skills': {'country': MCP_COUNTRIES, 'place': PLACE_VALUES, 'level': VACANCY_LEVELS},
        'salary_stats': {'country': MCP_COUNTRIES, 'place': PLACE_VALUES, 'level': VACANCY_LEVELS},
        'compare_professions': {'country': MCP_COUNTRIES, 'place': PLACE_VALUES, 'level': VACANCY_LEVELS},
        'match_skills_to_vacancies': {
            'country': MCP_COUNTRIES,
            'place': PLACE_VALUES,
            'work_format': WORK_FORMATS,
            'eligibility': ELIGIBILITY_VALUES,
            'level': VACANCY_LEVELS,
        },
        'manage_seen': {'action': SEEN_ACTIONS},
        'track_application': {'status': APPLICATION_STATUSES, 'reason': REJECTION_REASONS},
        'list_applications': {'status': APPLICATION_STATUSES},
        'role_brief': {'country': MCP_COUNTRIES, 'place': PLACE_VALUES, 'level': VACANCY_LEVELS},
        'get_cities_breakdown': {'country': MCP_COUNTRIES, 'level': VACANCY_LEVELS, 'source': VACANCY_SOURCES},
        'saved_searches': {'action': SAVED_SEARCH_ACTIONS},
    }

    for tool_name, param_map in expected_enums.items():
        props = tools[tool_name]['properties']
        for param_name, expected in param_map.items():
            got = _extract_param_enum(props[param_name])
            assert got == list(expected), f'{tool_name}.{param_name}: got {got}, expected {list(expected)}'


async def test_b1_mcp_schema_still_accepts_case_variants_and_place_synonyms() -> None:
    pytest.importorskip('mcp')
    srv = create_mcp_server(client_factory=_mock_client, warmup=False)

    # Lowercase country + synonym place="ru" + mixed-case level/work_format/source MUST NOT be rejected by Pydantic
    res_ov = await srv.call_tool('market_overview', {'country': 'ru', 'place': 'ru', 'level': 'Middle'})
    content_ov = res_ov.content if hasattr(res_ov, 'content') else res_ov
    payload_ov = json.loads(content_ov[0].text)
    assert 'error' not in payload_ov
    assert payload_ov['country'] == 'RU'
    assert payload_ov['scope']['place'] == 'country'
    assert payload_ov['scope']['level'] == 'middle'

    res_vac = await srv.call_tool(
        'search_vacancies',
        {'country': 'kz', 'place': 'local', 'work_format': 'Office', 'source': 'HH', 'eligibility': 'KZ'},
    )
    content_vac = res_vac.content if hasattr(res_vac, 'content') else res_vac
    payload_vac = json.loads(content_vac[0].text)
    assert 'error' not in payload_vac
    assert payload_vac['country'] == 'KZ'


async def test_b2_mcp_errors_omit_cli_commands_except_login(tmp_path: Path) -> None:
    # CLI ProfessionNotFoundError keeps its original message unchanged
    with pytest.raises(ProfessionNotFoundError, match=r"Run 'careerflow professions'"):
        resolve_profession('data analyt')

    class _StubMCP:
        def __init__(self, name: str, instructions: str = '') -> None:
            self.tools: dict[str, Any] = {}

        def tool(self, *, name: str, description: str = '') -> Any:
            def dec(fn: Any) -> Any:
                self.tools[name] = fn
                return fn

            return dec

    srv = create_mcp_server(client_factory=_mock_client, fastmcp_cls=_StubMCP, warmup=False)

    # Unknown profession in MCP: no CLI command, includes suggestions AND valid aliases/names
    bad_prof = await srv.tools['salary_stats'](profession='data analyt')
    assert 'error' in bad_prof
    assert 'careerflow' not in bad_prof['error'].lower()
    assert 'Data Analyst' in bad_prof['error']
    assert 'da' in bad_prof['error']
    for canonical in PROFESSIONS:
        assert canonical in bad_prof['error']

    # Missing skills error in MCP must not refer to `careerflow config`
    cfg_file = tmp_path / 'empty_config.toml'
    async with _mock_client() as client:
        with pytest.raises(ValueError) as exc_info:
            await tool_match_skills_to_vacancies(client, skills=[], config_file=cfg_file)
    assert 'careerflow' not in str(exc_info.value).lower()

    # Auth error still keeps `careerflow login`
    auth_err = await srv.tools['list_applications']()
    assert 'careerflow login' in auth_err['error']


async def test_b3_market_overview_and_compare_omit_duplicate_kz_ru_key() -> None:
    async with _mock_client() as client:
        ov_kz = await tool_market_overview(client, country='KZ')
        ov_ru = await tool_market_overview(client, country='RU')
        cmp_kz = await tool_compare_professions(client, professions=['da', 'ds'], country='KZ')
        cmp_ru = await tool_compare_professions(client, professions=['da', 'ds'], country='RU')

    assert ov_kz['in_country'] == 60
    assert 'kz' not in ov_kz
    assert 'ru' not in ov_kz

    assert ov_ru['in_country'] == 60
    assert 'kz' not in ov_ru
    assert 'ru' not in ov_ru

    for row in cmp_kz['professions']:
        assert row['in_country'] == 60
        assert 'kz' not in row
        assert 'ru' not in row

    for row in cmp_ru['professions']:
        assert row['in_country'] == 60
        assert 'kz' not in row
        assert 'ru' not in row
