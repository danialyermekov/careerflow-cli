"""Tests for `--eligibility kz|worldwide|kz_listed` filtering across CLI, saved searches, me, companies, and MCP."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.export import filter_by_eligibility
from careerflow_cli.main import main
from careerflow_cli.mcp_server import tool_search_vacancies

SAMPLE_ITEMS = [
    {
        'id': 'v-kz',
        'title': 'Almaty Analyst',
        'company': 'Kaspi',
        'profession': 'Data Analyst',
        'location_country': 'KZ',
        'is_remote': False,
        'worldwide': False,
        'eligibility': 'kz',
        'skills': ['python', 'sql'],
        'published_at': (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/1',
    },
    {
        'id': 'v-world',
        'title': 'Worldwide Engineer',
        'company': 'GlobalCo',
        'profession': 'Data Analyst',
        'location_country': None,
        'is_remote': True,
        'worldwide': True,
        'eligibility': 'worldwide',
        'skills': ['python', 'sql'],
        'published_at': (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        'source': 'himalayas',
        'url': 'https://himalayas.app/jobs/2',
    },
    {
        'id': 'v-listed',
        'title': 'EMEA+KZ Remote Role',
        'company': 'EuroTech',
        'profession': 'Data Analyst',
        'location_country': None,
        'is_remote': True,
        'worldwide': False,
        'eligibility': 'kz_listed',
        'skills': ['python', 'sql'],
        'published_at': (datetime.now(UTC) - timedelta(days=1)).isoformat(),
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/3',
    },
]


def test_filter_by_eligibility_exact_and_old_server_fallback() -> None:
    assert [i['id'] for i in filter_by_eligibility(SAMPLE_ITEMS, 'kz')] == ['v-kz']
    assert [i['id'] for i in filter_by_eligibility(SAMPLE_ITEMS, 'worldwide')] == ['v-world']
    assert [i['id'] for i in filter_by_eligibility(SAMPLE_ITEMS, 'kz_listed')] == ['v-listed']
    assert len(filter_by_eligibility(SAMPLE_ITEMS, None)) == 3

    # Old server without `eligibility` key falls back to location_country / is_remote / worldwide
    old_items = [{k: v for k, v in item.items() if k != 'eligibility'} for item in SAMPLE_ITEMS]
    assert [i['id'] for i in filter_by_eligibility(old_items, 'kz')] == ['v-kz']
    assert [i['id'] for i in filter_by_eligibility(old_items, 'worldwide')] == ['v-world']
    assert [i['id'] for i in filter_by_eligibility(old_items, 'kz_listed')] == ['v-listed']


def test_vacancies_me_companies_and_search_save_eligibility(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setattr('careerflow_cli.main.save_last_vacancies', lambda _items: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.me.save_last_vacancies', lambda _items: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.searches.config_path', lambda: tmp_path / 'config.toml')

    requests_seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        if request.url.path == '/market/companies':
            return httpx.Response(200, json={'country': 'KZ', 'total': 1, 'items': [
                {'company': 'GlobalCo', 'open': 1, 'with_salary': 0, 'top_skills': [], 'sources': ['himalayas']}]})
        if request.url.path == '/market/vacancies':
            # Simulate server returning all items (tests client-side guarantee + query param forwarding)
            return httpx.Response(200, json={'total': len(SAMPLE_ITEMS), 'items': SAMPLE_ITEMS})
        return httpx.Response(404)

    # vacancies --eligibility kz_listed
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['vacancies', '--eligibility', 'kz_listed', '--json'], client=client) == 0
    vac_out = json.loads(capsys.readouterr().out)
    assert [i['id'] for i in vac_out['items']] == ['v-listed']
    assert requests_seen[-1].url.params.get('eligibility') == 'kz_listed'

    # companies --eligibility worldwide
    client_c = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['companies', '--eligibility', 'worldwide', '--json'], client=client_c) == 0
    comp_out = json.loads(capsys.readouterr().out)
    assert [c['company'] for c in comp_out['companies']] == ['GlobalCo']
    assert requests_seen[-1].url.params.get('eligibility') == 'worldwide'

    # me --eligibility kz
    client_m = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['me', '--eligibility', 'kz', '--json'], client=client_m) == 0
    me_out = json.loads(capsys.readouterr().out)
    assert me_out['scope']['eligibility'] == 'kz'
    assert me_out['matching_now'] == 1
    assert [i['id'] for i in me_out['top_new']] == ['v-kz']

    # search save + new preserves eligibility
    client_s = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['search', 'save', 'kz-remote', '--eligibility', 'kz_listed'], client=client_s) == 0
    assert 'KZ listed' in capsys.readouterr().out
    assert main(['new', 'kz-remote', '--json'], client=client_s) == 0
    new_out = json.loads(capsys.readouterr().out)
    assert [i['id'] for i in new_out['items']] == ['v-listed']


async def test_mcp_search_vacancies_eligibility() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(SAMPLE_ITEMS), 'items': SAMPLE_ITEMS})
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_search_vacancies(client, eligibility='kz_listed')
    assert [i['title'] for i in res['items']] == ['EMEA+KZ Remote Role']
