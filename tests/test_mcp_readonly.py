"""TDD tests for shared read-only MCP tool registration used by both stdio and remote HTTP."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

from careerflow_cli.api import CareerFlowClient


class _FakeFastMCP:
    def __init__(self, name: str, instructions: str = '') -> None:
        self.tools: dict[str, Any] = {}

    def tool(self, *, name: str, description: str) -> Any:
        def dec(fn: Any) -> Any:
            self.tools[name] = fn
            return fn
        return dec


async def test_create_readonly_mcp_server_registers_only_public_market_tools() -> None:
    from careerflow_cli.mcp_readonly import READONLY_MARKET_TOOL_NAMES, create_readonly_mcp_server

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-20',
                    'snapshot': {'open': 100, 'country': 60, 'remote': 40, 'sources': {'hh': 60}},
                    'series': [{'day': '2026-12-20', 'open': 100, 'new': 10, 'reconstructed': False}],
                    'skills': [{'skill': 'python', 'share': 0.7, 'open': 70}],
                },
            )
        return httpx.Response(404)

    srv = create_readonly_mcp_server(
        client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
        fastmcp_cls=_FakeFastMCP,
        warmup=False,
    )
    names = set(srv.tools.keys())

    assert names == set(READONLY_MARKET_TOOL_NAMES)
    # Zero stateful/auth/local-filesystem tools exposed on the public remote surface:
    for forbidden in ('track_application', 'list_applications', 'manage_seen', 'get_my_profile', 'saved_searches'):
        assert forbidden not in names

    # Invoking through the shared read-only server executes the exact shared tool function.
    res = await srv.tools['market_overview'](country='KZ')
    assert res['open'] == 100
    await srv._careerflow_close()


async def test_the_tools_do_not_call_the_unknown_zero_and_say_why_a_city_is_empty() -> None:
    from careerflow_cli.mcp_readonly import create_readonly_mcp_server

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json={'professions': [{'profession': 'Data Analyst', 'junior': 5, 'share': 0.25}]})
        if request.url.path == '/market/salaries':
            java = params.get('profession') == 'Java Developer'
            return httpx.Response(200, json={'open': 40, 'groups': [], 'levels': [{'level': 'junior', 'open': 10}] if java else []})
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'snapshot': {'open': 40, 'country': 40}, 'series': [], 'skills': []})
        return httpx.Response(200, json={'total': 0, 'items': [], 'cities': {}})

    server = create_readonly_mcp_server(client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
                                        fastmcp_cls=_FakeFastMCP)

    async def call(name: str, **asked: object) -> dict[str, Any]:
        return await server.tools[name](**asked)

    rows = (await call('compare_professions', professions=['da', 'java', 'python']))['professions']
    assert [(row['junior_open'], row['junior_share_pct']) for row in rows] == [(5, 25.0), (10, 25.0), (None, None)]
    brief = await call('role_brief', profession='java')
    assert (brief['junior_open'], brief['junior_share_pct']) == (10, 25.0)
    assert 'Did you mean Almaty?' in (await call('compare_cities', cities=['astana', 'almatu']))['note']
    for tool, asked in (('what_if_skills', {'add_skills': ['docker'], 'skills': ['python']}), ('search_vacancies', {})):
        assert 'pass country="RU"' in (await call(tool, city='moscow', **asked))['note']
        assert 'pass country="KZ"' in (await call(tool, place='kz', country='RU', **asked))['error']
    await server._careerflow_close()


def test_mcp_registry_server_json_declares_both_remote_http_and_stdio() -> None:
    manifest = Path(__file__).resolve().parent.parent / 'packaging' / 'mcp-registry' / 'server.json'
    assert manifest.is_file()
    data = json.loads(manifest.read_text(encoding='utf-8'))
    assert data['name'] == 'io.github.danialyermekov/careerflow-cli'
    remotes = data.get('remotes') or []
    assert any(r.get('type') == 'streamable-http' and r.get('url') == 'https://careerflow.live/mcp' for r in remotes)
    packages = data.get('packages') or []
    assert any(p.get('registryType') == 'pypi' and p.get('identifier') == 'careerflow-cli' for p in packages)
