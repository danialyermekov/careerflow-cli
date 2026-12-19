"""TDD tests for Section A: MCP aggregates/filters separation, match counts, city salary rules, and `updated`."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.cities import compute_city_breakdown
from careerflow_cli.config import UserConfig
from careerflow_cli.mcp_extras import tool_get_cities_breakdown, tool_role_brief
from careerflow_cli.mcp_server import (
    tool_compare_professions,
    tool_match_skills_to_vacancies,
    tool_salary_stats,
    tool_search_vacancies,
)
from careerflow_cli.seen_store import mark_seen


def _vac(
    idx: int,
    *,
    source: str = 'hh',
    city: str = 'almaty',
    salary_min: int | None = None,
    salary_max: int | None = None,
    currency: str | None = None,
    period: str | None = 'month',
    skills: list[str] | None = None,
) -> dict[str, Any]:
    url = f'https://hh.kz/vacancy/{idx}' if source == 'hh' else f'https://freehire.me/jobs/{idx}'
    return {
        'id': f'v-{idx}',
        'source': source,
        'source_id': str(idx),
        'title': f'Role #{idx}',
        'company': f'Co {idx}',
        'url': url,
        'location_country': 'KZ' if source == 'hh' else None,
        'location_city': city,
        'work_format': 'office',
        'eligibility': 'kz',
        'salary_min': salary_min,
        'salary_max': salary_max,
        'salary_currency': currency,
        'salary_period': period if salary_min or salary_max else None,
        'skills': skills if skills is not None else ['python', 'sql'],
    }


async def test_a1_search_vacancies_separates_aggregates_page_aggregates_and_filters(tmp_path: Path) -> None:
    store = tmp_path / 'seen.json'
    all_items = [
        _vac(1, source='hh', salary_min=900000, currency='KZT'),
        _vac(2, source='freehire', salary_min=4000, currency='USD'),
        _vac(3, source='hh'),
        _vac(4, source='freehire'),
        _vac(5, source='hh', salary_min=1100000, currency='KZT'),
    ]
    calls = 0

    def handler_no_server_agg(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        limit = int(request.url.params.get('limit', 20))
        return httpx.Response(200, json={'total': 42, 'offset': 0, 'items': all_items[:limit]})

    async with CareerFlowClient(transport=httpx.MockTransport(handler_no_server_agg), retries=0) as client:
        res_2 = await tool_search_vacancies(client, limit=2, exclude_seen=False, seen_path=store)
        res_5 = await tool_search_vacancies(client, limit=5, exclude_seen=False, seen_path=store)

    # No extra HTTP calls beyond the 2 searches
    assert calls == 2
    # Server did not return sources/with_salary -> aggregates must NOT fall back to page stats
    assert res_2['aggregates'] == {}
    assert res_5['aggregates'] == {}
    # Page-scoped metrics live under page_aggregates
    assert res_2['page_aggregates'] == {'sources': {'hh.kz': 1, 'freehire.me': 1}, 'with_salary': 2}
    assert res_5['page_aggregates'] == {'sources': {'hh.kz': 3, 'freehire.me': 2}, 'with_salary': 3}
    # Filter stats live under filters, NOT aggregates
    assert res_2['filters'] == {'seen_skipped': 0, 'seen_bucket': 'default'}
    assert 'seen_skipped' not in res_2['aggregates']
    assert 'seen_bucket' not in res_2['aggregates']

    # Now mark all 5 items seen and verify exclude_seen clears page_aggregates while keeping server aggregates
    mark_seen([i['url'] for i in all_items], bucket='default', path=store)

    def handler_with_server_agg(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'total': 42,
                'offset': 0,
                'sources': {'hh': 25, 'freehire': 17},
                'with_salary': 11,
                'items': all_items,
            },
        )

    async with CareerFlowClient(transport=httpx.MockTransport(handler_with_server_agg), retries=0) as client:
        res_filtered = await tool_search_vacancies(client, limit=5, exclude_seen=True, seen_path=store)

    assert res_filtered['updated'] == '2026-12-19'
    assert res_filtered['returned'] == 0
    assert res_filtered['items'] == []
    assert res_filtered['page_aggregates'] == {'sources': {}, 'with_salary': 0}
    assert res_filtered['filters'] == {'seen_skipped': 5, 'seen_bucket': 'default'}
    assert res_filtered['aggregates'] == {
        'sources': {'hh.kz': 25, 'freehire.me': 17},
        'with_salary': 11,
    }


async def test_a1_a2_match_skills_counts_page_aggregates_filters_and_updated(tmp_path: Path) -> None:
    store = tmp_path / 'seen.json'
    item1 = {**_vac(10, source='hh', salary_min=800000, currency='KZT'), 'matched_skills': ['python'], 'missing_skills': []}
    item2 = {**_vac(11, source='freehire'), 'matched_skills': ['python'], 'missing_skills': ['docker']}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 31,
                    'offset': 0,
                    'sources': {'hh': 20, 'freehire': 11},
                    'with_salary': 9,
                    'counts': {'all': 71, 'exact': 7, 'one': 16, 'almost': 12, 'matched': 35},
                    'top_missing': [{'skill': 'tableau', 'count': 5, 'only_missing': 4}],
                    'items': [item1, item2],
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_match_skills_to_vacancies(
            client, skills=['python'], missing_max=2, limit=2, exclude_seen=False, seen_path=store
        )

    assert res['updated'] == '2026-12-19'
    assert 'scanned' not in res
    assert res['total_open'] == 71
    assert res['counts'] == {'all': 71, 'missing_0': 7, 'missing_1': 16, 'missing_2_3': 12}
    assert 'exact' not in res['counts']
    assert 'one' not in res['counts']
    assert 'almost' not in res['counts']
    assert 'matched' not in res['counts']
    assert res['ready_count'] == 23
    assert res['matched_count'] == 31
    assert res['missing_max'] == 2
    assert res['aggregates'] == {
        'top_missing_skills': [{'skill': 'Tableau', 'count': 5, 'only_missing': 4}],
        'sources': {'hh.kz': 20, 'freehire.me': 11},
        'with_salary': 9,
    }
    assert res['page_aggregates'] == {'sources': {'hh.kz': 1, 'freehire.me': 1}, 'with_salary': 1}
    assert res['filters'] == {'seen_skipped': 0, 'seen_bucket': 'default'}

    # Without server sources/with_salary/updated: updated=None, aggregates has ONLY top_missing_skills
    def handler_minimal(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                'total': 31,
                'offset': 0,
                'counts': {'all': 71, 'exact': 7, 'one': 16, 'almost': 12, 'matched': 35},
                'top_missing': [{'skill': 'tableau', 'count': 5, 'only_missing': 4}],
                'items': [item1, item2],
            },
        )

    mark_seen([item1['url'], item2['url']], bucket='default', path=store)
    async with CareerFlowClient(transport=httpx.MockTransport(handler_minimal), retries=0) as client:
        res_min = await tool_match_skills_to_vacancies(
            client, skills=['python'], missing_max=2, limit=2, exclude_seen=True, seen_path=store
        )

    assert res_min['updated'] is None
    assert res_min['items'] == []
    assert res_min['page_aggregates'] == {'sources': {}, 'with_salary': 0}
    assert res_min['filters'] == {'seen_skipped': 2, 'seen_bucket': 'default'}
    assert res_min['aggregates'] == {
        'top_missing_skills': [{'skill': 'Tableau', 'count': 5, 'only_missing': 4}],
    }


async def test_a3_cities_salary_rules_min_sample_5_and_hourly_split() -> None:
    # 5 KZT monthly postings in Almaty (meets MIN_SAMPLE=5), 1 USD annual ($292/mo, <5 -> omitted!),
    # 3 USD hourly postings (-> counted in hourly/sample_hourly, excluded from with_salary/medians),
    # 1 posting with missing currency (-> excluded).
    items = [
        _vac(1, city='almaty', salary_min=600000, salary_max=800000, currency='KZT', period='month'),
        _vac(2, city='almaty', salary_min=700000, salary_max=900000, currency='KZT', period='month'),
        _vac(3, city='almaty', salary_min=800000, salary_max=1000000, currency='KZT', period='month'),
        _vac(4, city='almaty', salary_min=900000, salary_max=1100000, currency='KZT', period='month'),
        _vac(5, city='almaty', salary_min=1000000, salary_max=1200000, currency='KZT', period='month'),
        _vac(6, city='almaty', salary_min=3000, salary_max=4000, currency='USD', period='annual'),
        _vac(7, city='almaty', salary_min=60, salary_max=120, currency='USD', period='hourly'),
        _vac(8, city='almaty', salary_min=240, salary_max=280, currency='USD', period='hour'),
        _vac(9, city='almaty', salary_min=500000, salary_max=700000, currency=None, period='month'),
    ]

    rows = compute_city_breakdown(items, lang='en', top=10)
    almaty = rows[0]
    assert almaty['with_salary'] == 6  # 5 KZT month + 1 USD annual
    assert almaty['hourly'] == 2  # 2 hourly postings separated
    # Only KZT has n >= 5; USD (n=1, $292) MUST be excluded!
    assert almaty['medians'] == [{'currency': 'KZT', 'median': 900000, 'count': 5}]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 9,
                    'cities': [{'city': 'almaty', 'count': 9}],
                    'items': items,
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_get_cities_breakdown(client, profession='ds', country='KZ')

    assert res['updated'] == '2026-12-19'
    assert res['min_sample_per_currency'] == 5
    loc = res['locations'][0]
    assert loc['sample_with_salary'] == 6
    assert loc['sample_hourly'] == 2
    assert loc['sample_salaries'] == [{'currency': 'KZT', 'median': 900000, 'count': 5}]


async def test_a3_a4_min_sample_and_updated_in_salary_role_compare() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/salaries':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'open': 28,
                    'with_salary': 5,
                    'groups': [],
                },
            )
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
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json={'professions': [{'profession': 'Data Scientist', 'junior': 1, 'share': 0.036}]})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'updated': '2026-12-19', 'total': 1, 'cities': [], 'items': [_vac(1)]})
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        sal = await tool_salary_stats(client, profession='ds', country='KZ')
        brief = await tool_role_brief(client, profession='ds', country='KZ')
        comp = await tool_compare_professions(client, professions=['ds', 'da'], country='KZ')

    assert sal['min_sample_per_currency'] == 5
    assert sal['updated'] == '2026-12-19'
    assert brief['min_sample_per_currency'] == 5
    assert comp['min_sample_per_currency'] == 5


def test_a4_cli_vacancies_json_propagates_updated_or_null(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')

    def handler_with(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'updated': '2026-12-19', 'total': 1, 'items': [_vac(1)]})
        return httpx.Response(404)

    client_with = CareerFlowClient(transport=httpx.MockTransport(handler_with), retries=0)
    assert main_mod.main(['vacancies', '--json'], client=client_with) == 0
    out_with = json.loads(capsys.readouterr().out)
    assert out_with['updated'] == '2026-12-19'

    def handler_without(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 1, 'items': [_vac(1)]})
        return httpx.Response(404)

    client_without = CareerFlowClient(transport=httpx.MockTransport(handler_without), retries=0)
    assert main_mod.main(['vacancies', '--json'], client=client_without) == 0
    out_without = json.loads(capsys.readouterr().out)
    assert 'updated' in out_without
    assert out_without['updated'] is None


async def test_a1_a3_server_sources_translate_for_ru_and_tool_descriptions_explain_hourly_with_salary() -> None:
    from careerflow_cli.mcp_server import create_mcp_server

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'total': 15,
                'sources': {'hh': 9, 'freehire': 4, 'himalayas': 1, 'remoteok': 1},
                'with_salary': 8,
                'items': [_vac(1, source='hh')],
            },
        )

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res_ru = await tool_search_vacancies(client, country='RU', exclude_seen=False)
    assert res_ru['aggregates']['sources'] == {
        'hh.ru': 9,
        'freehire.me': 4,
        'Himalayas': 1,
        'Remote OK': 1,
    }
    assert res_ru['aggregates']['with_salary'] == 8

    class _StubMCP:
        def __init__(self, name: str, instructions: str = '') -> None:
            self.descs: dict[str, str] = {}

        def tool(self, *, name: str, description: str = '') -> Any:
            self.descs[name] = description
            return lambda fn: fn

    srv = create_mcp_server(
        client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
        fastmcp_cls=_StubMCP,
        warmup=False,
    )
    assert 'hourly' in srv.descs['search_vacancies'].lower()
    assert 'hourly' in srv.descs['match_skills_to_vacancies'].lower()
    assert 'hourly' in srv.descs['salary_stats'].lower()


async def test_a1_match_omits_server_aggregates_when_missing_max_is_applied_by_the_client(tmp_path: Path) -> None:
    """The server filters up to 3 missing skills; above that its sources and salaries describe a wider selection."""
    near = {**_vac(20, source='hh'), 'matched_skills': ['python'], 'missing_skills': ['a', 'b', 'c', 'd']}
    far = {**_vac(21, source='freehire'), 'matched_skills': [], 'missing_skills': ['a', 'b', 'c', 'd', 'e', 'f']}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19', 'total': 2, 'offset': 0, 'sources': {'hh': 1, 'freehire': 1}, 'with_salary': 1,
                'counts': {'all': 2, 'exact': 0, 'one': 0, 'almost': 0, 'matched': 0}, 'top_missing': [],
                'items': [near, far],
            },
        )

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        capped = await tool_match_skills_to_vacancies(
            client, skills=['python'], missing_max=5, exclude_seen=False, seen_path=tmp_path / 'seen.json'
        )
        everything = await tool_match_skills_to_vacancies(
            client, skills=['python'], missing_max=None, exclude_seen=False, seen_path=tmp_path / 'seen.json'
        )

    assert capped['matched_count'] == 1
    assert capped['aggregates'] == {'top_missing_skills': []}
    assert capped['page_aggregates']['sources'] == {'hh.kz': 1}
    assert everything['matched_count'] == 2
    assert everything['aggregates']['sources'] == {'hh.kz': 1, 'freehire.me': 1}
