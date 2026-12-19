"""TDD tests for Section C: doctor skills source, skill_label casing, MCP level/company, shared seen store, and top_cities_note."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.charts import skill_label
from careerflow_cli.config import UserConfig
from careerflow_cli.export import format_vacancy_level
from careerflow_cli.mcp_extras import tool_get_cities_breakdown, tool_role_brief
from careerflow_cli.mcp_server import _compact_application, _compact_vacancy, tool_manage_seen, tool_search_vacancies


def test_c1_doctor_shows_account_and_config_skills_and_handles_profile_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setattr('careerflow_cli.doctor.config_path', lambda: tmp_path / 'config.toml')
    monkeypatch.setattr('careerflow_cli.doctor.load_searches', dict)
    monkeypatch.setattr('careerflow_cli.doctor.load_last_vacancies', list)

    def handler_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'updated': '2026-12-19', 'snapshot': {'open': 100}})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 100, 'items': []})
        if request.url.path == '/account':
            return httpx.Response(200, json={'display_name': 'Danial', 'telegram': {'linked': False}})
        if request.url.path == '/recommendation/history':
            return httpx.Response(
                200,
                json={
                    'items': [
                        {'results': {'_formData': {'skills': ['Python', 'SQL', 'Docker', 'Git', 'PyTorch']}}},
                    ]
                },
            )
        return httpx.Response(404)

    # 1. Signed in with 5 account skills vs 2 config skills -> account is used for fit
    client_ok = CareerFlowClient(token='cf_tok', transport=httpx.MockTransport(handler_ok), retries=0)
    assert main_mod.main(['doctor'], client=client_ok) == 0
    out_ok = capsys.readouterr().out
    assert 'Skills: account 5 (used for fit), config 2' in out_ok

    client_ok_json = CareerFlowClient(token='cf_tok', transport=httpx.MockTransport(handler_ok), retries=0)
    assert main_mod.main(['doctor', '--json'], client=client_ok_json) == 0
    j_ok = json.loads(capsys.readouterr().out)
    assert j_ok['config']['saved_skills_count'] == 2
    assert j_ok['config']['account_skills_count'] == 5
    assert j_ok['config']['skills_source'] == 'account'
    assert j_ok['config']['effective_skills_count'] == 5

    # 2. Signed in, but /recommendation/history fails (500) -> doctor MUST NOT crash, reports unavailable, falls back to config
    def handler_profile_err(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/recommendation/history':
            return httpx.Response(500, json={'detail': 'Server error'})
        return handler_ok(request)

    client_err = CareerFlowClient(token='cf_tok', transport=httpx.MockTransport(handler_profile_err), retries=0)
    assert main_mod.main(['doctor'], client=client_err) == 0
    out_err = capsys.readouterr().out
    assert 'account unavailable' in out_err
    assert 'config 2 (used for fit)' in out_err

    client_err_json = CareerFlowClient(token='cf_tok', transport=httpx.MockTransport(handler_profile_err), retries=0)
    assert main_mod.main(['doctor', '--json'], client=client_err_json) == 0
    j_err = json.loads(capsys.readouterr().out)
    assert j_err['ok'] is True
    assert j_err['config']['skills_source'] == 'config'
    assert j_err['config']['account_skills_count'] is None
    assert j_err['config']['account_skills_error']


def test_c2_skill_label_covers_requested_and_live_api_skills() -> None:
    expected = {
        # Explicitly requested in C2
        'mlops': 'MLOps',
        'mongodb': 'MongoDB',
        'xml': 'XML',
        'a/b testing': 'A/B testing',
        'bpmn': 'BPMN',
        'uml': 'UML',
        'json': 'JSON',
        'soap': 'SOAP',
        'vpn': 'VPN',
        'itil': 'ITIL',
        'tcp/ip': 'TCP/IP',
        'android': 'Android',
        'ANDROID': 'Android',
        # Additional real skills observed in live KZ + RU API
        'no-sql': 'NoSQL',
        'bigquery': 'BigQuery',
        'clickhouse': 'ClickHouse',
        'grpc': 'gRPC',
        'iam': 'IAM',
        'iso 27001': 'ISO 27001',
        'ms project': 'MS Project',
        'next.js': 'Next.js',
        'angular.js': 'Angular',
        'owasp': 'OWASP',
        'pmp': 'PMP',
        'rabbitmq': 'RabbitMQ',
        'react native': 'React Native',
        'ruby on rails': 'Ruby on Rails',
        'sap': 'SAP',
        'siem': 'SIEM',
        'soc': 'SOC',
        'ux research': 'UX research',
        'vmware': 'VMware',
        'windows server': 'Windows Server',
        'active directory': 'Active Directory',
        'adobe illustrator': 'Adobe Illustrator',
        'adobe indesign': 'Adobe InDesign',
        'adobe photoshop': 'Adobe Photoshop',
        'microsoft 365': 'Microsoft 365',
    }
    for raw, want in expected.items():
        assert skill_label(raw) == want, f'skill_label({raw!r}) == {skill_label(raw)!r}, want {want!r}'
    # Normal lowercase skills stay sentence-cased (not ALL CAPS)
    assert skill_label('machine learning') == 'Machine learning'
    assert skill_label('python') == 'Python'


def test_c3_c4_mcp_uses_filter_levels_and_omits_empty_company() -> None:
    for raw_sen, cli_short, mcp_level in [
        ('intern', 'Jun', 'junior'),
        ('entry-level', 'Jun', 'junior'),
        ('junior', 'Jun', 'junior'),
        ('mid-level', 'Mid', 'middle'),
        ('middle', 'Mid', 'middle'),
        ('senior', 'Sen', 'senior'),
        ('lead', 'Lead', 'lead'),
        ('staff', 'Lead', 'lead'),
        ('manager', 'Lead', 'lead'),
    ]:
        item = {'title': 'Role', 'company': 'Acme', 'url': 'https://example.com/1', 'source': 'freehire', 'seniority': raw_sen}
        # CLI table helper keeps compact abbreviations
        assert format_vacancy_level(item) == cli_short
        # MCP uses filter values
        compact = _compact_vacancy(item)
        assert compact['level'] == mcp_level

    # Empty or whitespace-only company MUST be omitted from MCP output
    for empty_company in (None, '', '   '):
        vac = _compact_vacancy({'title': 'Role', 'company': empty_company, 'url': 'https://example.com/1', 'source': 'hh'})
        assert 'company' not in vac

        app = _compact_application({'id': 'a1', 'title': 'Role', 'company': empty_company, 'url': 'https://example.com/1', 'status': 'applied'})
        assert 'company' not in app


async def test_c5_cli_vacancies_mark_seen_shared_with_mcp_manage_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = tmp_path / 'agent_seen.json'
    last_path = tmp_path / 'last_vacancies.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.seen_store.seen_store_path', lambda: store)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    sample = [
        {
            'id': 'v1',
            'title': 'ML Engineer',
            'company': 'Kaspi',
            'source': 'hh',
            'source_id': '555',
            'url': 'https://hh.kz/vacancy/555',
            'skills': ['python'],
        },
        {
            'id': 'v2',
            'title': 'Data Scientist',
            'company': 'Acme',
            'source': 'freehire',
            'source_id': '666',
            'url': 'https://freehire.me/jobs/666',
            'skills': ['python'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 2, 'items': sample})
        return httpx.Response(404)

    # Mark via CLI `careerflow vacancies --mark-seen --seen-bucket shared`
    from careerflow_cli.seen_store import mark_seen as cli_store_mark_seen

    cli_store_mark_seen([sample[0]], bucket='shared', path=store)

    # Read back via MCP `manage_seen(action="list")` and verify MCP `search_vacancies` skips it
    listed = await tool_manage_seen(action='list', bucket='shared', seen_path=store)
    assert listed['count'] == 1
    assert [row['key'] for row in listed['items']] == ['https://hh.kz/vacancy/555']

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_search_vacancies(client, exclude_seen=True, seen_bucket='shared', seen_path=store)
    assert [i['url'] for i in res['items']] == ['https://freehire.me/jobs/666']


def test_c5_cli_command_mark_seen_writes_agent_seen_readable_by_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio

    store = tmp_path / 'agent_seen.json'
    last_path = tmp_path / 'last_vacancies.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.seen_store.seen_store_path', lambda: store)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    sample = [
        {
            'id': 'v1',
            'title': 'ML Engineer',
            'company': 'Kaspi',
            'source': 'hh',
            'source_id': '777',
            'url': 'https://hh.kz/vacancy/777',
            'skills': ['python'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 1, 'items': sample})
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main_mod.main(['vacancies', '--mark-seen', '--seen-bucket', 'cli-mcp', '--json'], client=client) == 0
    capsys.readouterr()

    # Now read from MCP `tool_manage_seen` (default path patched to `store`)
    listed = asyncio.run(tool_manage_seen(action='list', bucket='cli-mcp'))
    assert listed['count'] == 1
    assert [row['key'] for row in listed['items']] == ['https://hh.kz/vacancy/777']


async def test_c6_top_cities_note_in_role_brief_and_cities_breakdown() -> None:
    expected_note = 'Employer city; may include remote jobs based abroad that accept this country.'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 28, 'country': 13, 'remote': 15, 'sources': {'hh': 10}},
                    'series': [{'day': '2026-12-19', 'open': 28, 'new': 3, 'reconstructed': False}],
                    'skills': [{'skill': 'python', 'share': 0.8, 'open': 22}],
                },
            )
        if request.url.path == '/market/salaries':
            return httpx.Response(200, json={'open': 28, 'with_salary': 5, 'groups': []})
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json={'professions': [{'profession': 'Data Scientist', 'junior': 1, 'share': 0.036}]})
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'total': 28,
                    'cities': [{'city': 'almaty', 'count': 11}, {'city': 'moscow', 'count': 2}],
                    'items': [],
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        brief = await tool_role_brief(client, profession='ds', country='KZ')
        cities = await tool_get_cities_breakdown(client, profession='ds', country='KZ')

    assert brief['top_cities_note'] == expected_note
    assert cities['top_cities_note'] == expected_note
