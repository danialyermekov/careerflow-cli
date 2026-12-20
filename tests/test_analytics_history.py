"""Tests for historical analytics MCP tools and CLI commands (salary-trend, breakdown, velocity, companies --weekly)."""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from careerflow_cli.analytics_history import (
    tool_hiring_velocity,
    tool_market_breakdown_trend,
    tool_salary_trend,
    tool_top_companies_weekly,
)
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.main import main


def _mock_client(calls: list[tuple[str, dict[str, str]]] | None = None) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append((request.url.path, dict(request.url.params)))
        path = request.url.path
        if path == '/market/salaries/history':
            return httpx.Response(
                200,
                json={
                    'country': request.url.params.get('country') or 'KZ',
                    'profession': request.url.params.get('profession'),
                    'level': request.url.params.get('level'),
                    'currency': request.url.params.get('currency'),
                    'days': int(request.url.params.get('days', 30)),
                    'updated': '2026-12-20',
                    'counted_since': '2026-12-19',
                    'compared_from': '2026-12-19',
                    'days_counted': 2,
                    'comparable_days': 2,
                    'insufficient_history': False,
                    'min_sample': 5,
                    'period': 'month',
                    'transparency': [
                        {'day': '2026-12-19', 'open': 40, 'with_salary': 10, 'monthly_sample': 8, 'hourly': 2, 'with_salary_pct': 25.0, 'reconstructed': False},
                        {'day': '2026-12-20', 'open': 44, 'with_salary': 12, 'monthly_sample': 10, 'hourly': 2, 'with_salary_pct': 27.3, 'reconstructed': False},
                    ],
                    'currencies': [
                        {
                            'currency': 'KZT',
                            'latest_sample': 8,
                            'latest_p25': 500000,
                            'latest_median': 700000,
                            'latest_p75': 950000,
                            'base_median': 650000,
                            'change': 50000,
                            'change_pct': 7.7,
                            'series': [
                                {'day': '2026-12-19', 'sample': 7, 'p25': 480000, 'median': 650000, 'p75': 900000, 'reconstructed': False},
                                {'day': '2026-12-20', 'sample': 8, 'p25': 500000, 'median': 700000, 'p75': 950000, 'reconstructed': False},
                            ],
                        },
                    ],
                },
            )
        if path == '/market/breakdown/history':
            return httpx.Response(
                200,
                json={
                    'country': request.url.params.get('country') or 'KZ',
                    'dimension': request.url.params.get('dimension'),
                    'profession': request.url.params.get('profession'),
                    'days': int(request.url.params.get('days', 30)),
                    'updated': '2026-12-20',
                    'counted_since': '2026-12-19',
                    'compared_from': '2026-12-19',
                    'days_counted': 2,
                    'comparable_days': 2,
                    'insufficient_history': False,
                    'min_sample': 5,
                    'dates': ['2026-12-19', '2026-12-20'],
                    'totals': [100, 110],
                    'reconstructed': [False, False],
                    'segments': [
                        {
                            'value': 'remote',
                            'latest_open': 55,
                            'latest_share': 0.5,
                            'latest_new': 6,
                            'base_open': 45,
                            'base_share': 0.45,
                            'change_open': 10,
                            'change_share': 0.05,
                            'series': [45, 55],
                            'shares': [0.45, 0.5],
                        },
                    ],
                },
            )
        if path == '/market/metrics/history':
            return httpx.Response(
                200,
                json={
                    'country': request.url.params.get('country') or 'KZ',
                    'profession': request.url.params.get('profession'),
                    'days': int(request.url.params.get('days', 30)),
                    'updated': '2026-12-20',
                    'counted_since': '2026-12-19',
                    'compared_from': '2026-12-19',
                    'days_counted': 2,
                    'comparable_days': 2,
                    'insufficient_history': False,
                    'min_sample': 5,
                    'summary': {
                        'latest_open': 110,
                        'latest_unique_companies': 48,
                        'total_new': 18,
                        'total_closed': 8,
                        'net_flow': 10,
                        'latest_median_days_open': 11.5,
                        'change_open': 10,
                        'change_companies': 4,
                    },
                    'series': [
                        {'day': '2026-12-19', 'open': 100, 'new': 8, 'closed': 4, 'net': 4, 'median_days_open': 12.0, 'unique_companies': 44, 'reconstructed': False},
                        {'day': '2026-12-20', 'open': 110, 'new': 10, 'closed': 4, 'net': 6, 'median_days_open': 11.5, 'unique_companies': 48, 'reconstructed': False},
                    ],
                },
            )
        if path == '/market/companies/weekly':
            return httpx.Response(
                200,
                json={
                    'country': request.url.params.get('country') or 'KZ',
                    'weeks': int(request.url.params.get('weeks', 8)),
                    'updated_week': '2026-12-14',
                    'weeks_counted': 2,
                    'insufficient_history': False,
                    'min_sample': 5,
                    'week_starts': ['2026-12-07', '2026-12-14'],
                    'reconstructed': [False, False],
                    'companies': [
                        {
                            'company': 'Kaspi.kz [tech]',
                            'latest_open': 28,
                            'latest_with_salary': 7,
                            'top_professions': ['Backend Developer', 'QA Engineer'],
                            'previous_open': 22,
                            'change': 6,
                            'series': [22, 28],
                        },
                    ],
                },
            )
        return httpx.Response(404)

    return CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)


async def test_analytics_mcp_tools_resolve_aliases_and_validate() -> None:
    calls: list[tuple[str, dict[str, str]]] = []
    client = _mock_client(calls)
    async with client:
        sal = await tool_salary_trend(client, profession='ds', level='junior', currency='kzt', days=60, country='RU')
        assert sal['profession'] == 'Data Scientist'
        assert sal['country'] == 'RU'
        assert sal['currency'] == 'KZT'
        assert sal['min_sample'] == 5
        assert sal['latest_transparency']['with_salary_pct'] == 27.3
        assert calls[-1] == ('/market/salaries/history', {
            'profession': 'Data Scientist', 'level': 'junior', 'currency': 'KZT', 'days': '60', 'country': 'RU',
        })

        brk = await tool_market_breakdown_trend(client, dimension='work_format', profession='ml', days=45, country='KZ')
        assert brk['dimension'] == 'work_format'
        assert brk['profession'] == 'Machine Learning Engineer'
        assert brk['segments'][0]['value'] == 'remote'

        vel = await tool_hiring_velocity(client, profession='de', days=30, country='KZ')
        assert vel['profession'] == 'Data Engineer'
        assert vel['summary']['net_flow'] == 10

        comp = await tool_top_companies_weekly(client, weeks=6, limit=10, country='KZ')
        assert comp['weeks_counted'] == 2
        assert comp['companies'][0]['change'] == 6

        with pytest.raises(ValueError, match='Valid professions'):
            await tool_salary_trend(client, profession='not-a-role')
        with pytest.raises(ValueError, match='Invalid currency'):
            await tool_salary_trend(client, currency='BITCOIN')
        with pytest.raises(ValueError, match='Invalid dimension'):
            await tool_market_breakdown_trend(client, dimension='bad_dim')


@pytest.mark.parametrize(
    'argv, expected_substr',
    [
        (['salary-trend', 'ds', '--days', '60'], '700k KZT'),
        (['salary-trend', 'ds', '--md'], '# Salary trend:'),
        (['breakdown', 'work_format', 'ds'], 'remote'),
        (['breakdown', 'work_format', '--md'], '# Market breakdown (work_format)'),
        (['velocity', 'ds'], '11.5d'),
        (['velocity', '--md'], '# Hiring velocity:'),
        (['companies', '--weekly', '--weeks', '4'], 'Kaspi.kz [tech]'),
        (['companies', '--weekly', '--md'], '# Weekly top hiring companies:'),
    ],
)
def test_analytics_cli_commands_rich_and_markdown(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    expected_substr: str,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    rc = main(argv, client=_mock_client())
    assert rc == 0
    out = capsys.readouterr().out
    assert expected_substr in out


@pytest.mark.parametrize(
    'argv, key',
    [
        (['salary-trend', 'ds', '--json'], 'currencies'),
        (['breakdown', 'level', '--json'], 'segments'),
        (['velocity', '--json'], 'summary'),
        (['companies', '--weekly', '--json'], 'companies'),
    ],
)
def test_analytics_cli_commands_json(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    key: str,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    rc = main(argv, client=_mock_client())
    assert rc == 0
    payload: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert key in payload
    assert payload['min_sample'] == 5
