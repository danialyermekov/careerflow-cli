"""Tests for the read-only stdio MCP server (`careerflow mcp`) and all 6 tools."""
import builtins
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.main import main
from careerflow_cli.mcp_server import (
    create_mcp_server,
    run_mcp_stdio,
    tool_compare_professions,
    tool_market_overview,
    tool_match_skills_to_vacancies,
    tool_salary_stats,
    tool_search_vacancies,
    tool_top_skills,
)

MARKET_HISTORY_ALL = {
    'updated': '2026-12-18',
    'snapshot': {'open': 300, 'country': 120, 'remote': 180, 'sources': {'hh': 110, 'freehire': 140, 'himalayas': 50}},
    'series': [
        *({'day': f'2026-12-{day}', 'open': 280, 'new': 0} for day in range(12, 16)),
        {'day': '2026-12-16', 'open': 285, 'new': 12, 'reconstructed': False},
        {'day': '2026-12-17', 'open': 295, 'new': 15, 'reconstructed': False},
        {'day': '2026-12-18', 'open': 300, 'new': 10, 'reconstructed': False},
    ],
    'professions': [
        {'profession': 'Data Analyst', 'open': 85, 'change': 4},
        {'profession': 'Data Scientist', 'open': 42, 'change': 2},
    ],
    'skills': [
        {'skill': 'sql', 'share': 0.65, 'count': 195},
        {'skill': 'python', 'share': 0.52, 'count': 156},
    ],
}

MARKET_HISTORY_PROF = {
    'updated': '2026-12-18',
    'snapshot': {'open': 85, 'country': 35, 'remote': 50, 'sources': {'hh': 30, 'freehire': 55}},
    'series': [{'day': '2026-12-18', 'open': 85, 'new': 8, 'reconstructed': False}],
    'skills': [{'skill': 'sql', 'share': 0.72, 'count': 61}, {'skill': 'python', 'share': 0.50, 'count': 42}],
}

SALARIES_DA = {
    'profession': 'Data Analyst',
    'total': 85,
    'with_salary': 12,
    'groups': [{'currency': 'KZT', 'period': 'month', 'p25': 500000, 'median': 750000, 'p75': 1000000, 'count': 10}],
}

JUNIORS_DATA = {
    'open': 300,
    'junior': 25,
    'professions': [
        {'profession': 'Data Analyst', 'junior': 8, 'open': 85, 'share': 0.094},
        {'profession': 'Data Scientist', 'junior': 3, 'open': 42, 'share': 0.071},
    ],
}

VACANCIES_MIXED = [
    {
        'id': 'hh-1',
        'title': 'Senior Data Analyst',
        'company': 'Kaspi',
        'profession': 'Data Analyst',
        'seniority': 'senior',
        'location_country': 'KZ',
        'location_city': 'almaty',
        'work_format': 'office',
        'eligibility': 'kz',
        'salary_min': 1200000,
        'salary_max': 1500000,
        'salary_currency': 'KZT',
        'description': 'Full HH description that MUST NEVER be sent via MCP',
        'skills': ['sql', 'python'],
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/101',
    },
    {
        'id': 'fh-2',
        'title': 'Remote BI Analyst',
        'company': 'GlobalCo',
        'profession': 'Data Analyst',
        'seniority': 'middle',
        'is_remote': True,
        'worldwide': True,
        'eligibility': 'worldwide',
        'salary_min': 3500,
        'salary_max': 5000,
        'salary_currency': 'USD',
        'description': 'Description must be stripped for compactness too',
        'published_at': '2026-12-18',
        'skills': ['sql', 'python', 'power bi'],
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/202',
    },
]


def _make_mock_client() -> tuple[CareerFlowClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == '/market/history':
            if request.url.params.get('profession'):
                return httpx.Response(200, json=MARKET_HISTORY_PROF)
            return httpx.Response(200, json=MARKET_HISTORY_ALL)
        if request.url.path == '/market/salaries':
            return httpx.Response(200, json=SALARIES_DA)
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json=JUNIORS_DATA)
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(VACANCIES_MIXED), 'items': VACANCIES_MIXED})
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            items = [
                {**VACANCIES_MIXED[0], 'matched_skills': ['sql', 'python'], 'missing_skills': []},
                {**VACANCIES_MIXED[1], 'matched_skills': ['sql', 'python'], 'missing_skills': ['power bi']},
            ]
            return httpx.Response(200, json={
                'total': 2,
                'offset': 0,
                'counts': {'all': 2, 'exact': 1, 'one': 1, 'almost': 0, 'matched': 2},
                'top_missing': [{'skill': 'power bi', 'count': 1, 'only_missing': 1}],
                'cities': [],
                'items': items,
            })
        return httpx.Response(404)

    return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0), seen


async def test_tool_market_overview() -> None:
    client, _ = _make_mock_client()
    async with client:
        data = await tool_market_overview(client)
    assert data['open'] == 300
    assert data['in_country'] == 120
    assert 'kz' not in data
    assert data['remote'] == 180
    assert data['new_7d'] == 37
    assert data['sources']['hh.kz'] == 110
    assert data['top_professions'][0]['profession'] == 'Data Analyst'
    assert data['top_skills'][0] == {'skill': 'SQL', 'share_pct': 65.0}


async def test_tool_search_vacancies_returns_hh_fields_without_descriptions() -> None:
    client, seen = _make_mock_client()
    async with client:
        res = await tool_search_vacancies(
            client,
            profession='da',
            city='алматы',
            work_format='office',
            level='middle',
            query='python',
            salary_only=True,
            limit=10,
        )
    req = seen[0]
    assert req.url.params['profession'] == 'Data Analyst'
    assert req.url.params['city'] == 'almaty'
    assert req.url.params['work_format'] == 'office'
    assert req.url.params['level'] == 'middle'
    assert req.url.params['q'] == 'python'
    assert req.url.params['has_salary'] == 'true'

    assert res['total'] == 2
    assert res['aggregates'] == {}
    assert res['page_aggregates']['with_salary'] == 2
    assert res['page_aggregates']['sources'] == {'hh.kz': 1, 'freehire.me': 1}

    hh_item, fh_item = res['items']
    # hh rows carry the same extracted fields as other sources, never the description
    assert 'description' not in hh_item
    assert hh_item['work_format'] == 'office'
    assert hh_item['place'].startswith('Almaty')
    assert hh_item['level'] == 'senior'
    assert hh_item['salary']
    assert hh_item['skills'] == ['SQL', 'Python']
    assert hh_item['title'] == 'Senior Data Analyst'
    assert hh_item['company'] == 'Kaspi'
    assert hh_item['url'] == 'https://hh.kz/vacancy/101'
    assert hh_item['source'] == 'hh'

    # Non-HH item is compact and strips descriptions too
    assert 'description' not in fh_item
    assert fh_item['eligibility'] == 'worldwide'
    assert fh_item['salary'] == '$3.5–5k'


async def test_tool_top_skills_and_salary_stats() -> None:
    client, _ = _make_mock_client()
    async with client:
        skills_res = await tool_top_skills(client, profession='da', place='kz', level='middle', limit=5)
        sal_res = await tool_salary_stats(client, profession='da', place='kz', level='middle')

    assert skills_res['profession'] == 'Data Analyst'
    assert skills_res['skills'][0] == {'skill': 'SQL', 'share_pct': 72.0, 'open': 61}

    assert sal_res['profession'] == 'Data Analyst'
    assert sal_res['with_salary'] == 12
    assert sal_res['groups'][0]['median'] == 750000


async def test_tool_compare_professions() -> None:
    client, _ = _make_mock_client()
    async with client:
        res = await tool_compare_professions(client, professions=['da', 'ds'], place='kz')
        whole = await tool_compare_professions(client, professions=['da', 'ds'])
    assert res['updated'] == '2026-12-18'
    assert [p['profession'] for p in res['professions']] == ['Data Analyst', 'Data Scientist']
    # The server counts juniors in the whole market only, so they are not shown next to filtered numbers.
    assert whole['professions'][0]['junior_open'] == 8
    assert 'junior_open' not in res['professions'][0]
    assert res['professions'][0]['with_salary'] == 12
    assert res['professions'][0]['salaries'][0] == {
        'currency': 'KZT',
        'period': 'month',
        'p25': 500000,
        'median': 750000,
        'p75': 1000000,
        'count': 10,
    }
    assert res['professions'][0]['top_skills'] == ['SQL', 'Python']


async def test_mcp_salary_period_and_multi_profession_queries() -> None:
    seen_profs: list[str | None] = []
    hourly_item = {
        'source': 'himalayas',
        'source_id': 'him-1',
        'title': 'Backend Engineer',
        'company': 'micro1',
        'url': 'https://himalayas.app/jobs/1',
        'is_remote': True,
        'worldwide': True,
        'eligibility': 'worldwide',
        'salary_min': 60,
        'salary_max': 110,
        'salary_currency': 'USD',
        'salary_period': 'hourly',
        'skills': ['python', 'sql'],
    }
    hh_item = {
        'source': 'hh',
        'source_id': 'hh-9',
        'title': 'ML Engineer',
        'company': 'Bank',
        'url': 'https://hh.kz/vacancy/9',
        'salary_min': 900000,
        'salary_currency': 'KZT',
        'salary_period': 'month',
        'skills': ['python', 'pytorch'],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            prof = request.url.params.get('profession')
            seen_profs.append(prof)
            if prof == 'Data Scientist':
                return httpx.Response(200, json={'total': 1, 'items': [hourly_item]})
            if prof == 'Machine Learning Engineer':
                return httpx.Response(200, json={'total': 2, 'items': [hourly_item, hh_item]})
            return httpx.Response(200, json={'total': 0, 'items': []})
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            import json as _json
            body = _json.loads(request.content)
            prof = body.get('profession')
            seen_profs.append(prof)
            if prof == 'Data Scientist':
                return httpx.Response(200, json={
                    'total': 1, 'offset': 0,
                    'counts': {'all': 1, 'exact': 1, 'one': 0, 'almost': 0, 'matched': 1},
                    'top_missing': [],
                    'items': [{**hourly_item, 'matched_skills': ['python', 'sql'], 'missing_skills': []}],
                })
            if prof == 'Machine Learning Engineer':
                return httpx.Response(200, json={
                    'total': 1, 'offset': 0,
                    'counts': {'all': 1, 'exact': 0, 'one': 1, 'almost': 0, 'matched': 1},
                    'top_missing': [{'skill': 'pytorch', 'count': 1, 'only_missing': 1}],
                    'items': [{**hh_item, 'matched_skills': ['python'], 'missing_skills': ['pytorch']}],
                })
            return httpx.Response(200, json={'total': 0, 'offset': 0, 'counts': {}, 'top_missing': [], 'items': []})
        if request.url.path == '/market/salaries':
            return httpx.Response(200, json={'profession': 'Data Analyst', 'open': 85, 'with_salary': 7, 'groups': []})
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        res = await tool_search_vacancies(client, profession='ds, ml', salary_only=True)
        match_res = await tool_match_skills_to_vacancies(client, skills=['python', 'sql'], profession='ds, ml', missing_max=None)
        sal_res = await tool_salary_stats(client, profession='da')

    assert set(seen_profs) == {'Data Scientist', 'Machine Learning Engineer'}
    assert res['returned'] == 2
    him = next(i for i in res['items'] if i['source'] == 'himalayas')
    hh = next(i for i in res['items'] if i['source'] == 'hh')
    assert him['salary'] == '$60–110/hr'
    assert him['salary_period'] == 'hourly'
    assert hh['salary']
    assert hh['salary_period'] == 'month'
    assert match_res['total_open'] == 2
    assert 'scanned' not in match_res
    assert sal_res['total_open'] == 85


async def test_tool_match_skills_to_vacancies_returns_fit_for_hh() -> None:
    client, _ = _make_mock_client()
    async with client:
        res = await tool_match_skills_to_vacancies(client, skills=['python', 'sql'], profession='da', missing_max=1)
    assert res['total_open'] == 2
    assert 'scanned' not in res
    assert res['ready_count'] == 2
    assert res['missing_max'] == 1
    assert res['aggregates']['top_missing_skills'] == [{'skill': 'Power BI', 'count': 1, 'only_missing': 1}]

    hh_out = next(i for i in res['items'] if i['source'] == 'hh')
    fh_out = next(i for i in res['items'] if i['source'] == 'freehire')
    assert hh_out['fit'] == {'matched': 2, 'total': 2, 'missing': []}
    assert 'description' not in hh_out
    assert fh_out['fit'] == {'matched': 2, 'total': 3, 'missing': ['Power BI']}


async def test_create_mcp_server_registers_all_six_tools_and_invokes_them() -> None:
    class FakeFastMCP:
        def __init__(self, name: str, instructions: str = '') -> None:
            self.name = name
            self.instructions = instructions
            self.tools: dict[str, tuple[str, Any]] = {}
            self.ran_transport: str | None = None

        def tool(self, *, name: str, description: str) -> Any:
            def decorator(fn: Any) -> Any:
                self.tools[name] = (description, fn)
                return fn

            return decorator

        def run(self, *, transport: str = 'stdio') -> None:
            self.ran_transport = transport

    def make_client() -> CareerFlowClient:
        client, _ = _make_mock_client()
        return client

    server = create_mcp_server(client_factory=make_client, fastmcp_cls=FakeFastMCP)
    expected = {
        'market_overview',
        'search_vacancies',
        'top_skills',
        'salary_stats',
        'skill_brief',
        'compare_professions',
        'match_skills_to_vacancies',
        'manage_seen',
        'track_application',
        'list_applications',
        'role_brief',
        'get_cities_breakdown',
        'get_my_profile',
        'saved_searches',
        'profession_trend',
        'skill_trend',
        'rising_skills',
        'what_if_skills',
        'salary_trend',
        'market_breakdown_trend',
        'hiring_velocity',
        'top_companies_weekly',
        'compare_cities',
    }
    assert set(server.tools.keys()) == expected
    for desc, _fn in server.tools.values():
        assert len(desc) > 20

    # Smoke-call registered tools through the server wrapper, including invalid profession error handling
    overview = await server.tools['market_overview'][1]()
    assert overview['open'] == 300
    bad = await server.tools['salary_stats'][1](profession='nonexistent-role-xyz')
    assert 'error' in bad


def test_run_mcp_stdio_prints_install_hint_when_mcp_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == 'mcp' or name.startswith('mcp.'):
            raise ImportError('No module named mcp')
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', fake_import)
    assert run_mcp_stdio() == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert 'careerflow-cli[mcp]' in captured.err

    assert main(['mcp']) == 2
    assert 'careerflow-cli[mcp]' in capsys.readouterr().err
