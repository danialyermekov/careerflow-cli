"""Tests for persistent session CareerFlowClient in MCP: shared cache, live login/logout sync, uncached applications."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.mcp_server import create_mcp_server

MARKET_HISTORY = {
    'updated': '2026-12-19',
    'snapshot': {'open': 300, 'country': 120, 'remote': 180, 'sources': {'hh': 110, 'freehire': 190}},
    'series': [{'day': '2026-12-19', 'open': 300, 'new': 12}],
    'professions': [{'profession': 'Data Analyst', 'open': 85, 'change': 4}],
    'skills': [{'skill': 'sql', 'share': 0.65, 'count': 195}],
}


class _StubMCP:
    def __init__(self, name: str, *, instructions: str = '', lifespan: Any = None) -> None:
        self.name = name
        self.instructions = instructions
        self.lifespan = lifespan
        self.tools: dict[str, Any] = {}

    def tool(self, *, name: str, description: str = '') -> Any:
        def dec(fn: Any) -> Any:
            self.tools[name] = fn
            return fn
        return dec


async def test_mcp_reuses_single_client_caches_market_syncs_login_logout_and_never_caches_apps(
    tmp_path: Path,
) -> None:
    http_calls: list[tuple[str, str, str | None]] = []
    apps_state: list[dict[str, Any]] = []
    active_token: dict[str, str | None] = {'value': None}
    factory_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get('authorization')
        http_calls.append((request.method, request.url.path, auth))
        if request.url.path == '/market/history':
            return httpx.Response(200, json=MARKET_HISTORY)
        if request.url.path == '/applications':
            if not auth:
                return httpx.Response(401, json={'detail': 'Unauthorized'})
            return httpx.Response(200, json={
                'items': list(apps_state),
                'summary': {'total': len(apps_state), 'reached': {}, 'answer_rate': None},
            })
        return httpx.Response(404)

    def make_client() -> CareerFlowClient:
        nonlocal factory_calls
        factory_calls += 1
        return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)

    server = create_mcp_server(
        client_factory=make_client,
        token_provider=lambda _url: active_token['value'],
        fastmcp_cls=_StubMCP,
        seen_path=tmp_path / 'seen.json',
    )
    assert server.lifespan is not None

    async with server.lifespan(server):
        # 1. Repeated market calls share the 5-minute cache on one client
        r1 = await server.tools['market_overview']()
        r2 = await server.tools['market_overview']()
        r3 = await server.tools['top_skills']()
        assert r1['open'] == 300 and r2['open'] == 300 and r3['open_vacancies'] == 300
        assert factory_calls == 1
        assert sum(1 for _, path, _ in http_calls if path == '/market/history') == 1

        # 2. Signed out -> list_applications fails cleanly
        err_before = await server.tools['list_applications']()
        assert 'error' in err_before and 'careerflow login' in err_before['error']

        # 3. User runs `careerflow login` in another terminal -> token is picked up immediately
        active_token['value'] = 'cf_cli_new_token'
        apps_state.append({
            'id': 'app-1',
            'title': 'ML Engineer',
            'company': 'Kaspi',
            'url': 'https://hh.kz/vacancy/1',
            'status': 'applied',
        })
        listed1 = await server.tools['list_applications']()
        assert listed1['total'] == 1
        assert http_calls[-1] == ('GET', '/applications', 'Bearer cf_cli_new_token')

        # Public /market/* cache is still warm after login!
        r4 = await server.tools['market_overview']()
        assert r4['open'] == 300
        assert sum(1 for _, path, _ in http_calls if path == '/market/history') == 1

        # 4. Applications are NEVER cached: adding a second app is visible on the very next call
        apps_state.append({
            'id': 'app-2',
            'title': 'Data Scientist',
            'company': 'Kolesa',
            'url': 'https://hh.kz/vacancy/2',
            'status': 'interview',
        })
        listed2 = await server.tools['list_applications']()
        assert listed2['total'] == 2
        assert sum(1 for _, path, _ in http_calls if path == '/applications') == 2

        # 5. User runs `careerflow logout` -> token is cleared immediately
        active_token['value'] = None
        err_after = await server.tools['list_applications']()
        assert 'error' in err_after and 'careerflow login' in err_after['error']
        assert factory_calls == 1
