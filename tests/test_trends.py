"""TDD tests for trend MCP tools (`profession_trend`, `skill_trend`, `rising_skills`) and CLI (`trend`, `rising`)."""
from __future__ import annotations

import json

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig


def _trend_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    params = dict(request.url.params)
    if path == '/market/history':
        if int(params.get('days', 30)) > 30:
            return httpx.Response(422, json={'detail': 'Invalid request fields.'})
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-20',
                'counted_since': '2026-12-16',
                'compared_from': '2026-12-18',
                'snapshot': {'open': 67, 'country': 40, 'remote': 27, 'sources': {'hh': 40, 'freehire': 27}},
                'series': [
                    {'day': '2026-12-15', 'open': 123, 'new': 123, 'reconstructed': True},
                    {'day': '2026-12-16', 'open': 58, 'new': 5, 'reconstructed': False},
                    {'day': '2026-12-17', 'open': 60, 'new': 4, 'reconstructed': False},
                    {'day': '2026-12-18', 'open': 60, 'new': 6, 'reconstructed': False},
                    {'day': '2026-12-19', 'open': 64, 'new': 7, 'reconstructed': False},
                    {'day': '2026-12-20', 'open': 67, 'new': 5, 'reconstructed': False},
                ],
                'skills': [
                    {'skill': 'sql', 'open': 39, 'share': 0.5821, 'change': -0.025},
                    {'skill': 'airflow', 'open': 28, 'share': 0.4179, 'change': 0.042},
                ],
            },
        )
    if path == '/market/skills/history':
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-20',
                'counted_since': '2026-12-16',
                'compared_from': '2026-12-18',
                'dates': ['2026-12-15', '2026-12-16', '2026-12-17', '2026-12-18', '2026-12-19', '2026-12-20'],
                'totals': [123, 58, 60, 60, 64, 67],
                'reconstructed': [True, False, False, False, False, False],
                'skills': [
                    {
                        'skill': 'airflow',
                        'open': 28,
                        'share': 0.4179,
                        'change': 0.042,
                        'series': [40, 22, 23, 22, 25, 28],
                        'shares': [0.325, 0.379, 0.383, 0.3759, 0.391, 0.4179],
                    },
                    {
                        'skill': 'sql',
                        'open': 39,
                        'share': 0.5821,
                        'change': -0.025,
                        'series': [89, 36, 37, 36, 38, 39],
                        'shares': [0.724, 0.621, 0.617, 0.6071, 0.594, 0.5821],
                    },
                    {
                        'skill': 'tinytool',
                        'open': 2,
                        'share': 0.0299,
                        'change': 0.0299,
                        'series': [0, 0, 0, 0, 1, 2],
                        'shares': [0.0, 0.0, 0.0, 0.0, 0.0156, 0.0299],
                    },
                ],
            },
        )
    return httpx.Response(404)


async def test_mcp_profession_trend_30d_and_90d_without_422() -> None:
    from careerflow_cli.trends import tool_profession_trend

    client = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    async with client:
        res30 = await tool_profession_trend(client, profession='de', days=30, country='KZ')
        res90 = await tool_profession_trend(client, profession='de', days=90, country='KZ')

    assert res30['profession'] == 'Data Engineer'
    assert res30['days_counted'] == 5
    assert res30['comparable_days'] == 3
    assert res30['insufficient_history'] is False
    assert res30['open_now'] == 67
    assert res30['open_base'] == 60
    assert res30['change_abs'] == 7
    assert res30['change_pct'] == 11.7
    assert res30['new_7d'] == 27
    # 90d falls back to /market/skills/history totals + /market/history 30d without hitting 422!
    assert res90['days'] == 90
    assert res90['open_now'] == 67
    assert res90['insufficient_history'] is False


async def test_mcp_skill_trend_and_rising_skills_respect_thresholds_and_insufficient_history() -> None:
    from careerflow_cli.trends import tool_rising_skills, tool_skill_trend

    client = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    async with client:
        st = await tool_skill_trend(client, skills=['airflow', 'sql', 'missing_x'], profession='de', days=90, country='KZ')
        rs = await tool_rising_skills(client, profession='de', days=90, country='KZ', limit=5)

    assert st['days_counted'] == 5
    assert st['insufficient_history'] is False
    by_name = {s['skill']: s for s in st['skills']}
    assert by_name['Airflow']['change_pp'] == 4.2
    assert by_name['SQL']['change_pp'] == -2.5
    assert 'missing_x' in [x.lower() for x in st['not_found']]

    # Rising skips `tinytool` (open=2 < MIN_SAMPLE=5) and matches Telegram digest 1pp rule!
    assert rs['insufficient_history'] is False
    assert [r['skill'] for r in rs['rising']] == ['Airflow']
    assert rs['rising'][0]['change_pp'] == 4.2
    assert [f['skill'] for f in rs['falling']] == ['SQL']
    assert rs['falling'][0]['change_pp'] == -2.5

    # Insufficient history when compared_from == updated (only 1 comparable day)
    def short_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-20',
                    'counted_since': '2026-12-20',
                    'compared_from': '2026-12-20',
                    'snapshot': {'open': 40, 'country': 40, 'remote': 0, 'sources': {'hh': 40}},
                    'series': [{'day': '2026-12-20', 'open': 40, 'new': 40, 'reconstructed': False}],
                    'skills': [],
                },
            )
        if request.url.path == '/market/skills/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-20',
                    'counted_since': '2026-12-20',
                    'compared_from': '2026-12-20',
                    'dates': ['2026-12-20'],
                    'totals': [40],
                    'reconstructed': [False],
                    'skills': [{'skill': 'python', 'open': 30, 'share': 0.75, 'change': 0.0, 'series': [30], 'shares': [0.75]}],
                },
            )
        return httpx.Response(404)

    from careerflow_cli.trends import tool_profession_trend

    short_client = CareerFlowClient(transport=httpx.MockTransport(short_handler), retries=0)
    async with short_client:
        pt_short = await tool_profession_trend(short_client, profession='de', days=30, country='RU')
        rs_short = await tool_rising_skills(short_client, profession='de', days=30, country='RU')
    assert pt_short['insufficient_history'] is True
    assert pt_short['days_counted'] == 1
    assert pt_short['change_pct'] is None
    assert rs_short['insufficient_history'] is True
    assert rs_short['rising'] == []
    assert rs_short['falling'] == []


def test_cli_trend_and_rising_json_and_md(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    c1 = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    assert main_mod.main(['trend', 'de', '--days', '90', '--json'], client=c1) == 0
    t_json = json.loads(capsys.readouterr().out)
    assert t_json['profession'] == 'Data Engineer'
    assert t_json['change_pct'] == 11.7

    c2 = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    assert main_mod.main(['rising', 'de', '--days', '90', '--md'], client=c2) == 0
    r_md = capsys.readouterr().out
    assert 'Airflow' in r_md and '+4.2' in r_md
    assert 'SQL' in r_md and '-2.5' in r_md

    # Rich terminal rendering for both `trend` and `rising`
    c3 = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    assert main_mod.main(['--no-color', 'trend', 'de', '--days', '30'], client=c3) == 0
    assert 'Data Engineer' in capsys.readouterr().out

    c4 = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    assert main_mod.main(['--no-color', 'rising', 'de', '--days', '30'], client=c4) == 0
    assert 'Airflow' in capsys.readouterr().out
