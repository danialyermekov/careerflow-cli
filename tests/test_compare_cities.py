"""Tests for side-by-side city comparison (`careerflow compare-cities` & MCP `compare_cities`)."""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.compare_cities import tool_compare_cities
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
