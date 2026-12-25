"""TDD tests for trend MCP tools (`profession_trend`, `skill_trend`, `rising_skills`) and CLI (`trend`, `rising`)."""
from __future__ import annotations

import json
from datetime import date, timedelta

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig


def _trend_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    params = dict(request.url.params)
    req_days = int(params.get('days', 30))
    end = date(2026, 12, 20)
    real_dates = [(end - timedelta(days=i)).isoformat() for i in range(req_days - 1, -1, -1)]
    rec_day = (end - timedelta(days=req_days)).isoformat()
    all_dates = [rec_day, *real_dates]
    totals = [123, *[60 if idx == 0 else (67 if idx == len(real_dates) - 1 else 63) for idx in range(len(real_dates))]]
    reconstructed = [True, *([False] * len(real_dates))]

    if path == '/market/history':
        if req_days > 30:
            return httpx.Response(422, json={'detail': 'Invalid request fields.'})
        return httpx.Response(
            200,
            json={
                'updated': end.isoformat(),
                'counted_since': real_dates[0],
                'compared_from': real_dates[0],
                'snapshot': {'open': 67, 'country': 40, 'remote': 27, 'sources': {'hh': 40, 'freehire': 27}},
                'series': [
                    {'day': d, 'open': t, 'new': 5, 'reconstructed': r}
                    for d, t, r in zip(all_dates, totals, reconstructed, strict=True)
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
                'updated': end.isoformat(),
                'counted_since': real_dates[0],
                'compared_from': real_dates[0],
                'dates': all_dates,
                'totals': totals,
                'reconstructed': reconstructed,
                'skills': [
                    {
                        'skill': 'airflow',
                        'open': 28,
                        'share': 0.4179,
                        'change': 0.042,
                        'series': [28] * len(all_dates),
                        'shares': [0.4179] * len(all_dates),
                    },
                    {
                        'skill': 'sql',
                        'open': 39,
                        'share': 0.5821,
                        'change': -0.025,
                        'series': [39] * len(all_dates),
                        'shares': [0.5821] * len(all_dates),
                    },
                    {
                        'skill': 'tinytool',
                        'open': 2,
                        'share': 0.0299,
                        'change': 0.0299,
                        'series': [2] * len(all_dates),
                        'shares': [0.0299] * len(all_dates),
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
        assert (await tool_profession_trend(client, profession='de', place='kz', country='Kazakhstan'))['country'] == 'KZ'

    assert res30['profession'] == 'Data Engineer'
    assert res30['days_counted'] == 30
    assert res30['comparable_days'] == 30
    assert res30['insufficient_history'] is False
    assert res30['open_now'] == 67
    assert res30['open_base'] == 60
    assert res30['change_abs'] == 7
    assert res30['change_pct'] == 11.7
    assert res30['new_7d'] == 35
    # 90d falls back to /market/skills/history totals + /market/history 30d without hitting 422!
    assert res90['days'] == 90
    assert res90['comparable_days'] == 90
    assert res90['open_now'] == 67
    assert res90['insufficient_history'] is False


async def test_mcp_skill_trend_and_rising_skills_enforce_requested_days_window() -> None:
    from careerflow_cli.trends import tool_profession_trend, tool_rising_skills, tool_skill_trend

    client = CareerFlowClient(transport=httpx.MockTransport(_trend_handler), retries=0)
    async with client:
        st = await tool_skill_trend(client, skills=['airflow', 'sql', 'missing_x'], profession='de', days=90, country='KZ')
        rs = await tool_rising_skills(client, profession='de', days=90, country='KZ', limit=5)

    assert st['days_counted'] == 90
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

    # Only 7 comparable days available: days=7 succeeds, while days=30 MUST report insufficient_history=True!
    def seven_day_handler(request: httpx.Request) -> httpx.Response:
        end = date(2026, 12, 20)
        dates7 = [(end - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': end.isoformat(),
                    'counted_since': dates7[0],
                    'compared_from': dates7[0],
                    'snapshot': {'open': 50, 'country': 40, 'remote': 10, 'sources': {'hh': 40}},
                    'series': [{'day': d, 'open': 40 + idx, 'new': 3, 'reconstructed': False} for idx, d in enumerate(dates7)],
                    'skills': [],
                },
            )
        if request.url.path == '/market/skills/history':
            return httpx.Response(
                200,
                json={
                    'updated': end.isoformat(),
                    'counted_since': dates7[0],
                    'compared_from': dates7[0],
                    'dates': dates7,
                    'totals': [40 + idx for idx in range(7)],
                    'reconstructed': [False] * 7,
                    'skills': [{'skill': 'python', 'open': 30, 'share': 0.75, 'change': 0.05, 'series': [30] * 7, 'shares': [0.75] * 7}],
                },
            )
        return httpx.Response(404)

    short_client = CareerFlowClient(transport=httpx.MockTransport(seven_day_handler), retries=0)
    async with short_client:
        pt7 = await tool_profession_trend(short_client, profession='de', days=7, country='RU')
        pt30 = await tool_profession_trend(short_client, profession='de', days=30, country='RU')
        st30 = await tool_skill_trend(short_client, skills=['python'], profession='de', days=30, country='RU')
        rs30 = await tool_rising_skills(short_client, profession='de', days=30, country='RU')
    assert pt7['insufficient_history'] is False
    assert pt7['comparable_days'] == 7
    assert pt30['insufficient_history'] is True
    assert pt30['comparable_days'] == 7
    assert pt30['change_pct'] is None
    assert st30['insufficient_history'] is True
    assert st30['skills'][0]['change_pp'] is None
    assert rs30['insufficient_history'] is True
    assert rs30['rising'] == []
    assert rs30['falling'] == []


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


def test_every_change_of_the_rules_is_marked_in_the_chart(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(main_mod, 'load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    notes: list[dict[str, object]] = [{'day': '2026-12-05', 'kind': 'rules', 'source': None}, {'day': '2026-12-11', 'kind': 'rules', 'source': None}]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(_trend_handler(request).content)
        return httpx.Response(200, json={**body, 'compared_from': '2026-12-11', **({'notes': notes} if request.url.path == '/market/history' else {})})

    def run() -> str:
        assert main_mod.main(['trend', 'de', '--days', '30'], client=CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)) == 0
        return capsys.readouterr().out

    both = run()
    assert '5 Dec, 11 Dec' in both or 'Dec 5, Dec 11' in both, both
    notes.clear()  # a server that does not name them
    assert '11' in (last := run()) and '┊' in last
