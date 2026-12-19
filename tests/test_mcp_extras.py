"""Tests for new MCP tools (`role_brief`, `get_cities_breakdown`, `get_my_profile`, `saved_searches`), profile auto-fill, compact dates, and warm-up lifespan."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig, save_config
from careerflow_cli.mcp_extras import (
    tool_get_cities_breakdown,
    tool_get_my_profile,
    tool_role_brief,
    tool_saved_searches,
)
from careerflow_cli.mcp_server import (
    _compact_vacancy,
    create_mcp_server,
    tool_match_skills_to_vacancies,
)
from careerflow_cli.searches import save_search


async def test_tool_role_brief_aggregates_all_sections() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 85, 'country': 45, 'remote': 40, 'sources': {'hh': 35, 'freehire': 50}},
                    'series': [{'day': '2026-12-18', 'open': 85, 'new': 11, 'reconstructed': False}],
                    'skills': [{'skill': 'python', 'share': 0.8, 'open': 68}],
                },
            )
        if request.url.path == '/market/salaries':
            return httpx.Response(
                200,
                json={
                    'with_salary': 14,
                    'groups': [{'currency': 'KZT', 'period': 'month', 'p25': 700000, 'median': 1000000, 'p75': 1400000, 'count': 12}],
                },
            )
        if request.url.path == '/market/juniors':
            return httpx.Response(
                200,
                json={'professions': [{'profession': 'Data Scientist', 'junior': 6, 'open': 85, 'share': 0.071}]},
            )
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={'total': 85, 'items': [], 'cities': [{'city': 'almaty', 'count': 28}, {'city': 'astana', 'count': 17}]},
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_role_brief(client, profession='ds', country='KZ')

    assert res['profession'] == 'Data Scientist'
    assert res['open'] == 85
    assert res['new_7d'] == 11
    assert res['junior_open'] == 6
    assert res['salaries'][0]['median'] == 1000000
    assert res['top_skills'][0]['skill'] == 'Python'
    assert res['top_cities'][0] == {'city': 'almaty', 'label': 'Almaty', 'open': 28}


async def test_tool_get_cities_breakdown_ru_and_kz() -> None:
    items = [
        {
            'id': '1',
            'location_country': 'RU',
            'location_city': 'moscow',
            'work_format': 'hybrid',
            'salary_min': 250000,
            'salary_currency': 'RUB',
            'skills': ['python', 'pytorch'],
        },
        {
            'id': '2',
            'location_country': 'RU',
            'location_city': 'saint-petersburg',
            'work_format': 'office',
            'skills': ['python', 'sql'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            assert request.url.params.get('country') == 'RU'
            return httpx.Response(200, json={'total': 2, 'items': items})
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_get_cities_breakdown(client, profession='ml', country='RU', top=10)

    assert res['country'] == 'RU'
    assert res['total_open'] == 2
    assert len(res['locations']) == 2
    assert res['locations'][0]['location'] in {'Moscow', 'Saint Petersburg'}


async def test_profile_tool_and_match_auto_skills(tmp_path: Path) -> None:
    cfg_file = tmp_path / 'config.toml'
    searches_file = tmp_path / 'searches.json'
    save_config(UserConfig(lang='ru', country='ru', default_place='remote', skills=['Python', 'SQL']), path=cfg_file)
    save_search('moscow-ds', {'country': 'ru', 'profession': 'Data Scientist'}, path=searches_file)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'total': 1,
                    'items': [
                        {
                            'id': 'fh-1',
                            'title': 'Data Scientist',
                            'company': 'Lab',
                            'source': 'freehire',
                            'url': 'https://freehire.me/jobs/1',
                            'published_at': '2026-12-19T14:22:10+00:00',
                            'skills': ['Python', 'SQL', 'Docker'],
                        },
                    ],
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        prof = await tool_get_my_profile(client, config_file=cfg_file, searches_file=searches_file)
        assert prof['country'] == 'RU'
        assert prof['skills'] == ['Python', 'SQL']
        assert prof['skills_source'] == 'config'
        assert prof['saved_searches'] == ['moscow-ds']

        # Match without passing explicit `skills` auto-loads from config.toml
        matched = await tool_match_skills_to_vacancies(
            client,
            skills=None,
            country='RU',
            exclude_seen=False,
            config_file=cfg_file,
        )
        assert matched['skills'] == ['Python', 'SQL']
        assert matched['ready_count'] == 1
        # Compact published_at trimmed to YYYY-MM-DD
        assert matched['items'][0]['published_at'] == '2026-12-19'


async def test_tool_saved_searches_list_and_check_new_respects_hh(tmp_path: Path) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    save_search('daily-kz', {'country': 'kz', 'profession': 'Data Scientist', 'city': 'astana'}, path=searches_file)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'total': 1,
                    'items': [
                        {
                            'source': 'hh',
                            'source_id': '999',
                            'title': 'DS Astana',
                            'company': 'Bank',
                            'url': 'https://hh.kz/vacancy/999',
                            'salary_min': 1000000,
                            'description': 'MUST NOT APPEAR',
                        },
                    ],
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        listed = await tool_saved_searches(
            client, action='list', compact_fn=_compact_vacancy, searches_file=searches_file, seen_file=seen_file,
        )
        assert listed['count'] == 1
        assert listed['searches'][0]['name'] == 'daily-kz'

        checked = await tool_saved_searches(
            client,
            action='check_new',
            name='daily-kz',
            mark_seen=True,
            compact_fn=_compact_vacancy,
            searches_file=searches_file,
            seen_file=seen_file,
        )
        assert checked['total_new'] == 1
        hh_row = checked['reports'][0]['items'][0]
        assert set(hh_row.keys()) == {'title', 'company', 'url', 'source'}

        # Second check after mark_seen=True sees 0 new
        checked2 = await tool_saved_searches(
            client,
            action='check_new',
            name='daily-kz',
            compact_fn=_compact_vacancy,
            searches_file=searches_file,
            seen_file=seen_file,
        )
        assert checked2['total_new'] == 0


async def test_mcp_lifespan_background_warmup() -> None:
    warmed: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        warmed.append(f'{request.url.path}?{request.url.query.decode()}')
        return httpx.Response(200, json={'snapshot': {'open': 10}, 'series': []})

    class LifespanFakeMCP:
        def __init__(self, name: str, instructions: str = '', lifespan: Any = None) -> None:
            self.name = name
            self.lifespan = lifespan
            self.tools: dict[str, Any] = {}

        def tool(self, *, name: str, description: str) -> Any:
            def dec(fn: Any) -> Any:
                self.tools[name] = fn
                return fn
            return dec

    server = create_mcp_server(
        client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
        fastmcp_cls=LifespanFakeMCP,
        warmup=True,
    )
    assert server.lifespan is not None
    async with server.lifespan(server):
        await asyncio.sleep(0.05)
    assert any('/market/history' in w and 'days=1' in w for w in warmed)
    assert _compact_vacancy({'title': 'A', 'company': 'B', 'url': 'https://x', 'source': 'freehire', 'published_at': '2026-12-19T12:00:00Z'})['published_at'] == '2026-12-19'


@pytest.mark.parametrize('bad_action', ['delete', 'unknown'])
async def test_saved_searches_invalid_action(bad_action: str, tmp_path: Path) -> None:
    async with CareerFlowClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={}))) as client:
        with pytest.raises(ValueError, match='Invalid action'):
            await tool_saved_searches(client, action=bad_action, compact_fn=_compact_vacancy, searches_file=tmp_path / 's.json')
