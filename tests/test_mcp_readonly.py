"""TDD tests for shared read-only MCP tool registration used by both stdio and remote HTTP."""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from careerflow_cli.api import CareerFlowClient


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
        warmup=False,
    )
    tools = await srv.list_tools()
    names = {t.name for t in tools}

    assert names == set(READONLY_MARKET_TOOL_NAMES)
    # Zero stateful/auth/local-filesystem tools exposed on the public remote surface:
    for forbidden in ('track_application', 'list_applications', 'manage_seen', 'get_my_profile', 'saved_searches'):
        assert forbidden not in names

    # Invoking through the shared read-only server executes the exact shared tool function.
    res = await srv.call_tool('market_overview', {'country': 'KZ'})
    assert res is not None
    await srv._careerflow_close()  # type: ignore[attr-defined]


def test_mcp_registry_server_json_declares_both_remote_http_and_stdio() -> None:
    manifest = Path(__file__).resolve().parent.parent / 'packaging' / 'mcp-registry' / 'server.json'
    assert manifest.is_file()
    data = json.loads(manifest.read_text(encoding='utf-8'))
    assert data['name'] == 'io.github.danialyermekov/careerflow-cli'
    remotes = data.get('remotes') or []
    assert any(r.get('type') == 'streamable-http' and r.get('url') == 'https://careerflow.live/mcp' for r in remotes)
    packages = data.get('packages') or []
    assert any(p.get('registryType') == 'pypi' and p.get('identifier') == 'careerflow-cli' for p in packages)
