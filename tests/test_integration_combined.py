"""Integration tests verifying PRs #58-#67 work together cleanly."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.main import main
from careerflow_cli.mcp_server import create_mcp_server


def test_dedupe_works_with_server_side_match(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    matched_items = [
        {
            'id': '1',
            'title': 'ML Engineer',
            'company': 'ТОО Kaspi Bank',
            'location_city': 'astana',
            'work_format': 'office',
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/1',
            'matched_skills': ['Python', 'SQL'],
            'missing_skills': ['Docker'],
        },
        {
            'id': '2',
            'title': 'ML Engineer',
            'company': 'Kaspi Bank',
            'location_city': 'astana',
            'work_format': 'office',
            'source': 'freehire',
            'url': 'https://freehire.me/jobs/2',
            'salary_min': 1100000,
            'salary_currency': 'KZT',
            'matched_skills': ['Python', 'SQL'],
            'missing_skills': ['Docker'],
        },
        {
            'id': '3',
            'title': 'ML Engineer',
            'company': 'Kaspi Bank',
            'location_city': 'almaty',
            'work_format': 'hybrid',
            'source': 'freehire',
            'url': 'https://freehire.me/jobs/3',
            'matched_skills': ['Python', 'SQL'],
            'missing_skills': ['Docker'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            return httpx.Response(
                200,
                json={
                    'total': 3,
                    'offset': 0,
                    'counts': {'all': 30, 'exact': 0, 'one': 3, 'almost': 5, 'matched': 8},
                    'top_missing': [{'skill': 'Docker', 'count': 3, 'only_missing': 3}],
                    'items': matched_items,
                },
            )
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    rc = main(['vacancies', '--fit', '--dedupe', '--skills', 'py, sql', '--json'], client=client)
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload['items']) == 2
    astana = next(i for i in payload['items'] if i['location_city'] == 'astana')
    assert astana['source'] == 'freehire'
    assert astana['also_on'] == ['hh.kz']
    assert astana['fit'] == {'matched': 2, 'total': 3, 'missing': ['Docker']}


async def test_mcp_combined_session_client_compact_schemas_and_skill_routing() -> None:
    pytest.importorskip('mcp')  # the real SDK builds the schemas; CI runs this file with the `mcp` extra
    created_clients = 0
    history_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal history_calls
        if request.url.path == '/market/history':
            history_calls += 1
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 100, 'country': 60, 'remote': 40, 'sources': {'hh': 60}},
                    'series': [{'day': '2026-12-18', 'open': 100, 'new': 5, 'reconstructed': False}],
                    'skills': [{'skill': 'python', 'share': 0.7, 'open': 70}],
                },
            )
        if request.url.path == '/market/salaries':
            return httpx.Response(200, json={'with_salary': 5, 'groups': []})
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json={'professions': []})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 100, 'cities': [{'city': 'almaty', 'count': 50}], 'items': []})
        return httpx.Response(404)

    def factory() -> CareerFlowClient:
        nonlocal created_clients
        created_clients += 1
        return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)

    server = create_mcp_server(client_factory=factory, warmup=True)

    # All 22 tools present, compact descriptions, ZERO empty outputSchema stubs
    tools = await server.list_tools()
    serialized = [t.model_dump(exclude_none=True) for t in tools]
    assert len(serialized) == 22
    assert all('outputSchema' not in t for t in serialized)
    assert sum(len(t.get('description') or '') for t in serialized) < 3800

    # Warm-up + role_brief + get_cities_breakdown all share ONE session client!
    await server.call_tool('role_brief', {'profession': 'ds'})
    await server.call_tool('get_cities_breakdown', {'profession': 'ds'})
    await server.call_tool('get_my_profile', {})
    await server._careerflow_close()  # type: ignore[attr-defined]
    assert created_clients == 1

    # Also verify lifespan warmup reuses the exact same session client (1 total client for warmup + tool call)
    warm_clients = 0
    warm_days: list[int] = []

    def warm_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            warm_days.append(int(request.url.params.get('days', 0)))
            return httpx.Response(200, json={'updated': '2026-12-19', 'snapshot': {'open': 10}, 'series': [], 'skills': []})
        return httpx.Response(404)

    def warm_factory() -> CareerFlowClient:
        nonlocal warm_clients
        warm_clients += 1
        return CareerFlowClient(transport=httpx.MockTransport(warm_handler), retries=0)

    class _LifespanSpy:
        def __init__(self, name: str, instructions: str = '', lifespan: object = None) -> None:
            self.lifespan = lifespan
            self.tools: dict[str, object] = {}

        def tool(self, *, name: str, description: str) -> object:
            def dec(fn: object) -> object:
                self.tools[name] = fn
                return fn
            return dec

    spy = create_mcp_server(client_factory=warm_factory, fastmcp_cls=_LifespanSpy, warmup=True)
    async with spy.lifespan(spy):
        await asyncio.sleep(0.05)
        await spy.tools['market_overview']()
    assert warm_clients == 1
    assert 7 in warm_days

    # Unified compact SKILL.md keeps the routing table and all 17 tools
    skill_text = (Path(__file__).resolve().parent.parent / 'skills' / 'careerflow' / 'SKILL.md').read_text(encoding='utf-8')
    assert len(skill_text) < 4000
    assert 'Question -> tool routing' in skill_text
    for t in serialized:
        assert f"`{t['name']}`" in skill_text
