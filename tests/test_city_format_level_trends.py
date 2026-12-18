"""Tests for --city, --format, full --level, published_after, filtered salaries, skills --trend, and TUI cycles."""
import csv
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import Button

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main


def test_vacancies_city_format_level_and_published_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    recorded: list[dict[str, str]] = []
    now = datetime.now(UTC)
    items = [
        {
            'title': 'Middle Python Developer',
            'company': 'Kaspi.kz',
            'profession': 'Backend Developer',
            'url': 'https://hh.kz/vacancy/501',
            'source': 'hh',
            'source_id': '501',
            'seniority': 'Mid-level',
            'location_country': 'KZ',
            'location_city': 'astana',
            'work_format': 'office',
            'is_remote': False,
            'worldwide': False,
            'salary_min': 800000,
            'salary_max': 1100000,
            'salary_currency': 'KZT',
            'published_at': (now - timedelta(hours=5)).isoformat(),
            'skills': ['python', 'sql'],
        },
        {
            'title': 'Senior ML Engineer',
            'company': 'Kolesa',
            'profession': 'Machine Learning Engineer',
            'url': 'https://hh.kz/vacancy/502',
            'source': 'hh',
            'source_id': '502',
            'seniority': 'Senior',
            'location_country': 'KZ',
            'location_city': 'almaty',
            'work_format': 'hybrid',
            'is_remote': False,
            'worldwide': False,
            'published_at': (now - timedelta(days=1)).isoformat(),
            'skills': ['python', 'pytorch'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            recorded.append(dict(request.url.params))
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    assert main(
        ['vacancies', '--city', 'Астана', '--format', 'office', '--level', 'middle', '--since', '3d'],
        client=client,
    ) == 0
    out = ' '.join(capsys.readouterr().out.split())
    assert recorded[-1]['city'] == 'astana'
    assert recorded[-1]['work_format'] == 'office'
    assert recorded[-1]['level'] == 'middle'
    assert 'published_after' in recorded[-1]
    assert 'Astana · Office' in out and 'Almaty · Hybrid' in out
    assert 'Mid' in out and 'Sen' in out

    # CSV includes seniority, location_city, work_format while keeping title at col 0.
    assert main(['vacancies', '--csv'], client=client) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0][0] == 'title'
    assert 'location_city' in rows[0] and 'work_format' in rows[0] and 'seniority' in rows[0]
    city_idx = rows[0].index('location_city')
    fmt_idx = rows[0].index('work_format')
    assert rows[1][city_idx] == 'astana' and rows[1][fmt_idx] == 'office'
    assert rows[2][city_idx] == 'almaty' and rows[2][fmt_idx] == 'hybrid'


def test_salaries_and_compare_pass_place_and_level_and_skills_trend(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    sal_calls: list[dict[str, str]] = []
    trend_calls: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/salaries':
            sal_calls.append(dict(request.url.params))
            return httpx.Response(200, json={
                'profession': request.url.params['profession'],
                'place': request.url.params.get('place'),
                'level': request.url.params.get('level'),
                'open': 25,
                'with_salary': 8,
                'period': 'month',
                'groups': [{'currency': 'KZT', 'count': 8, 'median': 750000, 'p25': 600000, 'p75': 950000}],
            })
        if p == '/market/skills/history':
            trend_calls.append(dict(request.url.params))
            return httpx.Response(200, json={
                'country': 'KZ',
                'profession': request.url.params.get('profession'),
                'days': int(request.url.params.get('days', 30)),
                'updated': '2026-12-18',
                'compared_from': '2026-12-16',
                'dates': ['2026-12-16', '2026-12-17', '2026-12-18'],
                'totals': [80, 90, 86],
                'reconstructed': [False, False, False],
                'skills': [
                    {'skill': 'sql', 'open': 58, 'share': 0.6744, 'change': 0.031, 'series': [51, 59, 58], 'shares': [0.64, 0.655, 0.674]},
                    {'skill': 'python', 'open': 40, 'share': 0.4651, 'change': -0.015, 'series': [38, 42, 40], 'shares': [0.48, 0.466, 0.465]},
                ],
            })
        if p == '/market/history':
            return httpx.Response(200, json={
                'updated': '2026-12-18',
                'snapshot': {'open': 50, 'country': 30, 'remote': 20, 'sources': {'hh': 30}},
                'series': [{'day': '2026-12-18', 'open': 50, 'new': 4, 'reconstructed': False}],
                'skills': [{'skill': 'sql', 'open': 35, 'share': 0.7}],
            })
        if p == '/market/juniors':
            return httpx.Response(200, json={'open': 100, 'junior': 10, 'professions': []})
        return httpx.Response(404)

    def make_client() -> CareerFlowClient:
        return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))

    # 1. `salaries da --place kz --level middle`
    assert main(['salaries', 'da', '--place', 'kz', '--level', 'middle'], client=make_client()) == 0
    sal_out = capsys.readouterr().out
    assert sal_calls[-1] == {'profession': 'Data Analyst', 'place': 'country', 'level': 'middle'}
    assert 'KZ · middle' in sal_out and '750 000 KZT' in sal_out

    # 2. `compare da ds --place kz --level senior` forwards place & level to /market/salaries
    assert main(['compare', 'da', 'ds', '--place', 'kz', '--level', 'senior', '--json'], client=make_client()) == 0
    _ = json.loads(capsys.readouterr().out)
    assert all(c.get('place') == 'country' and c.get('level') == 'senior' for c in sal_calls[-2:])

    # 3. `skills da --trend --days 14` (table, --md, --csv, --json)
    assert main(['skills', 'da', '--trend', '--days', '14'], client=make_client()) == 0
    tr_out = ' '.join(capsys.readouterr().out.split())
    assert trend_calls[-1]['profession'] == 'Data Analyst' and trend_calls[-1]['days'] == '14'
    assert 'SQL' in tr_out and '+3.1' in tr_out and '-1.5' in tr_out and '16 Dec' in tr_out

    assert main(['skills', 'da', '--trend', '--md'], client=make_client()) == 0
    assert '| SQL | 67.4% | 58 | +3.1 pp |' in capsys.readouterr().out

    assert main(['skills', 'da', '--trend', '--csv'], client=make_client()) == 0
    csv_rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert csv_rows[0] == ['skill', 'open', 'share', 'change_pp', 'trend']
    assert csv_rows[1][0] == 'SQL' and csv_rows[1][3] == '+3.1'


@pytest.mark.parametrize('size', [(120, 32), (100, 32)])
async def test_tui_vacancies_city_format_and_level_cycles(
    monkeypatch: pytest.MonkeyPatch, size: tuple[int, int]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    queries: list[dict[str, str]] = []
    vac_items: list[dict[str, Any]] = [
        {
            'title': 'Office Engineer',
            'company': 'Kaspi',
            'profession': 'Backend Developer',
            'url': 'https://hh.kz/vacancy/1',
            'source': 'hh',
            'source_id': '1',
            'location_country': 'KZ',
            'location_city': 'astana',
            'work_format': 'office',
            'is_remote': False,
            'worldwide': False,
            'skills': ['python'],
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json={
                'updated': '2026-12-18',
                'snapshot': {'open': 10, 'country': 10, 'remote': 0, 'sources': {'hh': 10}},
                'series': [{'day': '2026-12-18', 'open': 10}],
                'professions': [{'profession': 'Backend Developer', 'open': 10, 'change': 0}],
                'skills': [{'skill': 'python', 'share': 0.5}],
            })
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json={
                'open': 10, 'junior': 2, 'in_country': 2, 'remote': 0,
                'experience': {'none': 2, 'one_to_three': 3},
                'professions': [], 'skills': [], 'salary': {'groups': []}, 'companies': [],
            })
        if request.url.path == '/market/vacancies':
            queries.append(dict(request.url.params))
            return httpx.Response(200, json={'total': 1, 'offset': 0, 'items': vac_items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=size) as pilot:
        await pilot.pause(0.2)
        await pilot.press('3')
        await pilot.pause(0.25)

        # Press `c` -> city=astana
        await pilot.press('c')
        await pilot.pause(0.25)
        assert queries[-1].get('city') == 'astana'
        assert 'Astana' in str(app.query_one('#vf-city-btn', Button).label)

        # Press `w` -> work_format=office
        await pilot.press('w')
        await pilot.pause(0.25)
        assert queries[-1].get('work_format') == 'office'
        assert 'Office' in str(app.query_one('#vf-format-btn', Button).label)

        # Click #vf-level-junior three times -> junior -> junior-1-3 -> middle
        await pilot.click('#vf-level-junior')
        await pilot.pause(0.25)
        assert queries[-1].get('level') == 'junior'
        await pilot.click('#vf-level-junior')
        await pilot.pause(0.25)
        assert queries[-1].get('level') == 'junior-1-3'
        await pilot.click('#vf-level-junior')
        await pilot.pause(0.25)
        assert queries[-1].get('level') == 'middle'
    await client.aclose()
