"""Tests for historical analytics MCP tools and CLI commands (salary-trend, breakdown, velocity, companies --weekly)."""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from careerflow_cli.analytics_history import (
    _fmt_money,
    segment_label,
    tool_hiring_velocity,
    tool_market_breakdown_trend,
    tool_salary_trend,
    tool_top_companies_weekly,
)
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.main import main


def _mock_client(
    calls: list[tuple[str, dict[str, str]]] | None = None,
    *,
    comparable_days: int | None = None,
    weeks_counted: int | None = None,
) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append((request.url.path, dict(request.url.params)))
        path = request.url.path
        req_days = int(request.url.params.get('days', 30))
        comp = req_days if comparable_days is None else comparable_days
        insufficient = comp < req_days

        if path == '/market/salaries/history':
            return httpx.Response(
                200,
                json={
                    'country': request.url.params.get('country') or 'KZ',
                    'profession': request.url.params.get('profession'),
                    'level': request.url.params.get('level'),
                    'currency': request.url.params.get('currency'),
                    'days': req_days,
                    'updated': '2026-12-20',
                    'counted_since': '2026-11-21',
                    'compared_from': '2026-11-21',
                    'days_counted': comp,
                    'comparable_days': comp,
                    'insufficient_history': insufficient,
                    'min_sample': 5,
                    'period': 'month',
                    'transparency': [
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
                                {'day': '2026-12-20', 'sample': 8, 'p25': 500000, 'median': 700000, 'p75': 950000, 'reconstructed': False},
                            ],
                        },
                        {
                            'currency': 'USD',
                            'latest_sample': 6,
                            'latest_p25': 3200,
                            'latest_median': 4500,
                            'latest_p75': 6000,
                            'base_median': 4600,
                            'change': -100,
                            'change_pct': -2.2,
                            'series': [],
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
                    'days': req_days,
                    'updated': '2026-12-20',
                    'counted_since': '2026-11-21',
                    'compared_from': '2026-11-21',
                    'days_counted': comp,
                    'comparable_days': comp,
                    'insufficient_history': insufficient,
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
                    'days': req_days,
                    'updated': '2026-12-20',
                    'counted_since': '2026-11-21',
                    'compared_from': '2026-11-21',
                    'days_counted': comp,
                    'comparable_days': comp,
                    'insufficient_history': insufficient,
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
            req_weeks = int(request.url.params.get('weeks', 8))
            wc = max(2, req_weeks) if weeks_counted is None else weeks_counted
            return httpx.Response(
                200,
                json={
                    'country': request.url.params.get('country') or 'KZ',
                    'weeks': req_weeks,
                    'updated_week': '2026-12-14',
                    'weeks_counted': wc,
                    'insufficient_history': wc < max(2, req_weeks),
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


def test_fmt_money_preserves_tenths_under_10k() -> None:
    assert _fmt_money(4500, 'USD') == '$4.5k'
    assert _fmt_money(3200, 'USD') == '$3.2k'
    assert _fmt_money(6000, 'USD') == '$6k'
    assert _fmt_money(700_000, 'KZT') == '700k KZT'
    assert _fmt_money(1_350_000, 'KZT') == '1.35M KZT'


async def test_analytics_mcp_tools_resolve_aliases_validate_and_enforce_days() -> None:
    calls: list[tuple[str, dict[str, str]]] = []
    client = _mock_client(calls)
    async with client:
        sal = await tool_salary_trend(client, profession='ds', level='junior', currency='kzt', days=60, country='RU')
        assert sal['profession'] == 'Data Scientist'
        assert sal['country'] == 'RU'
        assert sal['currency'] == 'KZT'
        assert sal['min_sample'] == 5
        assert sal['insufficient_history'] is False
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
        assert comp['weeks_counted'] == 6
        assert comp['companies'][0]['change'] == 6

        with pytest.raises(ValueError, match='Valid professions'):
            await tool_salary_trend(client, profession='not-a-role')
        with pytest.raises(ValueError, match='Invalid currency'):
            await tool_salary_trend(client, currency='BITCOIN')
        with pytest.raises(ValueError, match='Invalid dimension'):
            await tool_market_breakdown_trend(client, dimension='bad_dim')

    # Defensive guard: 7 comparable days MUST NOT satisfy a 30-day trend!
    short_client = _mock_client(comparable_days=7, weeks_counted=1)
    async with short_client:
        sal_short = await tool_salary_trend(short_client, profession='ds', days=30, country='KZ')
        brk_short = await tool_market_breakdown_trend(short_client, dimension='work_format', days=30, country='KZ')
        vel_short = await tool_hiring_velocity(short_client, profession='ds', days=30, country='KZ')
        comp_short = await tool_top_companies_weekly(short_client, weeks=4, country='KZ')

    assert sal_short['insufficient_history'] is True
    assert sal_short['currencies'][0]['change'] is None
    assert sal_short['currencies'][0]['change_pct'] is None
    assert brk_short['insufficient_history'] is True
    assert brk_short['segments'][0]['change_open'] is None
    assert brk_short['segments'][0]['change_share'] is None
    assert vel_short['insufficient_history'] is True
    assert vel_short['summary']['change_open'] is None
    assert vel_short['summary']['change_companies'] is None
    assert comp_short['insufficient_history'] is True
    assert comp_short['companies'][0]['change'] is None


@pytest.mark.parametrize(
    'argv, expected_substrs',
    [
        (['salary-trend', 'ds', '--days', '60'], ('700k KZT', '$4.5k', 'Kazakhstan (KZ)')),
        (['salary-trend', 'ds', '--md'], ('# Salary trend:', 'Kazakhstan (KZ)')),
        (['breakdown', 'work_format', 'ds'], ('Remote', 'Kazakhstan (KZ)')),
        (['breakdown', 'work_format', '--md'], ('# Market breakdown (work_format)', 'Kazakhstan (KZ)')),
        (['velocity', 'ds'], ('11.5', 'Kazakhstan (KZ)')),
        (['velocity', 'ds', '--country', 'ru'], ('11.5', 'Russia (RU)')),
        (['--lang', 'ru', 'velocity', 'ds'], ('Казахстан (KZ)',)),
        (['--lang', 'ru', 'velocity', 'ds', '--country', 'ru'], ('Россия (RU)',)),
        (['velocity', '--md', '--country', 'ru'], ('# Hiring velocity:', 'Russia (RU)')),
        (['companies', '--weekly', '--weeks', '4'], ('Kaspi.kz [tech]',)),
        (['companies', '--weekly', '--md'], ('# Weekly top hiring companies:',)),
    ],
)
def test_analytics_cli_commands_rich_and_markdown(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    expected_substrs: tuple[str, ...],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    rc = main(argv, client=_mock_client())
    assert rc == 0
    out = capsys.readouterr().out
    for substr in expected_substrs:
        assert substr in out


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


def test_the_parts_of_a_breakdown_have_names_not_codes() -> None:
    def named(dimension: str, *values: str) -> list[str]:
        return [segment_label(dimension, value, 'ru', 'ru') for value in values]

    assert named('work_format', 'office', 'unspecified') == ['Офис', 'не указано']
    assert named('experience', 'none', '1-3', '3-6', '6+') == ['без опыта', '1–3 года', '3–6 лет', '6+ лет']
    assert named('city', 'moscow', 'unspecified', 'other') == ['Москва', 'без города', 'другие города']
    assert named('eligibility', 'worldwide', 'other') == ['Мир', 'другое'] and named('source', 'hh') == ['hh.ru']
    assert named('level', 'junior') == ['Junior']
