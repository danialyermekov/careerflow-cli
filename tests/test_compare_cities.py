"""Tests for side-by-side city comparison (`careerflow compare-cities` & MCP `compare_cities`)."""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.compare_cities import empty_cities, tool_compare_cities
from careerflow_cli.main import main


def _mock_client() -> CareerFlowClient:
    almaty_items = [
        {
            'id': f'alm-{i}',
            'source': 'hh',
            'title': f'Data Scientist {i}',
            'company': f'AlmatyCo {i}',
            'profession': 'Data Scientist',
            'location_city': 'almaty',
            'work_format': 'office' if i < 4 else 'hybrid',
            'salary_min': 700_000 + i * 50_000,
            'salary_max': 900_000 + i * 50_000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'skills': ['python', 'sql', 'pytorch'],
            'url': f'https://hh.kz/vacancy/alm-{i}',
        }
        for i in range(6)
    ]
    astana_items = [
        {
            'id': f'ast-{i}',
            'source': 'freehire',
            'title': f'Data Scientist {i}',
            'company': f'AstanaCo {i}',
            'profession': 'Data Scientist',
            'location_city': 'astana',
            'work_format': 'remote' if i < 2 else 'office',
            'salary_min': 600_000,
            'salary_max': 700_000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'skills': ['python', 'sql', 'docker'],
            'url': f'https://freehire.me/jobs/ast-{i}',
        }
        for i in range(3)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            city = request.url.params.get('city')
            if city == 'almaty':
                return httpx.Response(200, json={'updated': '2026-12-21', 'total': 60, 'items': almaty_items})
            if city == 'astana':
                return httpx.Response(200, json={'updated': '2026-12-21', 'total': 30, 'items': astana_items})
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-21',
                    'total': 100,
                    'cities': [{'city': 'almaty', 'count': 60}, {'city': 'astana', 'count': 30}],
                    'items': almaty_items[:1],
                },
            )
        return httpx.Response(404)

    return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)


async def test_mcp_compare_cities_computes_medians_formats_and_validates() -> None:
    client = _mock_client()
    async with client:
        res = await tool_compare_cities(client, cities=['Алматы', 'Астана'], profession='ds', country='KZ')
        assert res['total_open'] == 100
        assert res['min_sample_per_currency'] == 5
        assert [c['city'] for c in res['cities']] == ['almaty', 'astana']

        alm, ast = res['cities']
        assert alm['open'] == 60 and alm['share_pct'] == 60.0
        assert alm['formats'] == {'office': 4, 'hybrid': 2, 'remote': 0}
        # Almaty has 6 KZT salaries (>= 5) -> median computed; Astana has 3 (< 5) -> omitted!
        assert len(alm['salaries']) == 1 and alm['salaries'][0]['currency'] == 'KZT'
        assert ast['open'] == 30 and ast['share_pct'] == 30.0
        assert ast['salaries'] == []
        assert ast['formats'] == {'office': 1, 'hybrid': 0, 'remote': 2}

        with pytest.raises(ValueError, match='between 2 and 6'):
            await tool_compare_cities(client, cities=['almaty'])


@pytest.mark.parametrize(
    'argv, expected',
    [
        (['compare-cities', 'almaty', 'astana', '--profession', 'ds'], 'Almaty'),
        (['compare-cities', 'almaty', 'astana', '--md'], '# City comparison:'),
        (['compare-cities', 'almaty', 'astana', '--csv'], 'city,label,open'),
    ],
)
def test_cli_compare_cities_rich_md_csv(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    expected: str,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    rc = main(argv, client=_mock_client())
    assert rc == 0
    assert expected in capsys.readouterr().out


def test_cli_compare_cities_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    rc = main(['compare-cities', 'almaty', 'astana', '--profession', 'ds', '--json'], client=_mock_client())
    assert rc == 0
    payload: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert len(payload['cities']) == 2
    assert payload['cities'][0]['city'] == 'almaty'
    assert [c['country'] for c in payload['cities']] == ['KZ', 'KZ']


def _cross_country_client() -> CareerFlowClient:
    moscow_items = [
        {
            'id': f'msk-{i}',
            'source': 'hh',
            'title': f'Data Scientist RU {i}',
            'company': f'Yandex {i}',
            'profession': 'Data Scientist',
            'location_city': 'moscow',
            'work_format': 'hybrid',
            'salary_min': 250_000,
            'salary_max': 350_000,
            'salary_currency': 'RUB',
            'salary_period': 'month',
            'skills': ['python', 'sql', 'clickhouse'],
            'url': f'https://hh.ru/vacancy/msk-{i}',
        }
        for i in range(5)
    ]
    almaty_items = [
        {
            'id': f'alm-{i}',
            'source': 'hh',
            'title': f'Data Scientist KZ {i}',
            'company': f'Kaspi {i}',
            'profession': 'Data Scientist',
            'location_city': 'almaty',
            'work_format': 'office',
            'salary_min': 800_000,
            'salary_max': 1_000_000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'skills': ['python', 'sql'],
            'url': f'https://hh.kz/vacancy/alm-{i}',
        }
        for i in range(5)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            country = (request.url.params.get('country') or 'KZ').upper()
            city = request.url.params.get('city')
            if country == 'RU':
                if city == 'moscow':
                    return httpx.Response(200, json={'updated': '2026-12-21', 'total': 400, 'items': moscow_items})
                return httpx.Response(200, json={'updated': '2026-12-21', 'total': 800, 'items': moscow_items[:1]})
            if city == 'almaty':
                return httpx.Response(200, json={'updated': '2026-12-21', 'total': 60, 'items': almaty_items})
            return httpx.Response(200, json={'updated': '2026-12-21', 'total': 100, 'items': almaty_items[:1]})
        return httpx.Response(404)

    return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)


async def test_compare_cities_cross_country_auto_and_suffix() -> None:
    client = _cross_country_client()
    async with client:
        res = await tool_compare_cities(client, cities=['Алматы', 'Москва'], profession='ds')
        assert res['country'] == 'KZ+RU'
        assert res['total_open'] is None  # a remote job may be in both markets, so there is no sum
        assert res['open_by_country'] == {'KZ': 100, 'RU': 800}
        alm, msk = res['cities']
        assert alm['city'] == 'almaty' and alm['country'] == 'KZ' and alm['share_pct'] == 60.0
        assert alm['salaries'][0]['currency'] == 'KZT'
        assert msk['city'] == 'moscow' and msk['country'] == 'RU' and msk['share_pct'] == 50.0
        assert msk['salaries'][0]['currency'] == 'RUB'
        assert 'hh.ru' in msk['sources']

        res2 = await tool_compare_cities(client, cities=['almaty', 'moscow:ru'], country='KZ', profession='ds')
        assert res2['country'] == 'KZ+RU'
        assert res2['cities'][1]['country'] == 'RU'


def test_cli_compare_cities_cross_country_md(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    rc = main(['compare-cities', 'almaty', 'moscow', '--profession', 'ds', '--md'], client=_cross_country_client())
    assert rc == 0
    out = capsys.readouterr().out
    assert 'KZ + RU' in out
    assert 'Almaty (KZ)' in out
    assert 'Moscow (RU)' in out


async def test_a_city_without_filters_is_counted_whole_not_by_its_newest_vacancies() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/city':
            if request.url.params['city'] == 'astana':
                return httpx.Response(404)
            return httpx.Response(200, json={
                'city': 'almaty', 'open': 600, 'with_salary': 280,
                'formats': [{'format': 'office', 'open': 200}, {'format': 'hybrid', 'open': 100}, {'format': 'remote', 'open': 100}],
                'groups': [{'currency': 'KZT', 'count': 280, 'median': 700000}],
                'skills': [{'skill': 'sql', 'open': 90}], 'professions': [{'profession': 'QA Engineer', 'open': 70}],
            })
        city = request.url.params.get('city')
        items = [{'id': i, 'source': 'hh', 'work_format': 'office', 'skills': ['java'], 'url': f'https://hh.kz/vacancy/{i}'} for i in range(2)]
        return httpx.Response(200, json={
            'updated': '2026-12-21', 'total': {'almaty': 600, 'astana': 300}.get(str(city), 1000), 'items': items, 'sources': {'hh': 600},
        })

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_compare_cities(client, cities=['almaty', 'astana'])
        almaty, astana = res['cities']
        assert almaty['sampled'] == almaty['open'] == 600
        assert almaty['formats'] == {'office': 200, 'hybrid': 100, 'remote': 100}
        assert almaty['salaries'] == [{'currency': 'KZT', 'count': 280, 'median': 700000}]
        assert almaty['top_skills'] == ['SQL'] and almaty['sources'] == {'hh.kz': 600}
        assert astana['sampled'] == 2 and astana['formats']['office'] == 2  # no page: its newest vacancies

        # With a filter the page of the city does not apply.
        filtered = await tool_compare_cities(client, cities=['almaty', 'astana'], level='junior')
        assert filtered['cities'][0]['sampled'] == 2


def test_a_sample_is_called_a_sample(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv('COLUMNS', '160')
    assert main(['compare-cities', 'almaty', 'astana', '--profession', 'ds'], client=_mock_client()) == 0
    out = capsys.readouterr().out
    assert '67% / 33% / 0%' in out and 'from the 6 newest vacancies' in out


def test_cities_of_two_markets_are_told_to_go_without_a_market() -> None:
    def row(city: str, country: str, count: int = 0) -> dict[str, object]:
        return {'city': city, 'country': country, 'open': count}

    assert empty_cities([row('almaty', 'KZ', 9), row('moscow', 'KZ')]) == ['The cities are in both markets: leave out --country to compare them.']
    assert 'add --country ru' in empty_cities([row('samara', 'KZ'), row('moscow', 'KZ')])[0]
    assert empty_cities([row('almaty', 'KZ', 9), row('moscow', 'RU', 9)]) == []
    assert 'Did you mean' in empty_cities([row('almaty', 'KZ', 9), row('moscw', 'KZ')])[0]
