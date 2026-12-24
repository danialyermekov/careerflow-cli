"""Tests for `careerflow me` weekly personal market summary without requiring login."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.me import compute_salary_medians


def _make_vacancies(now: datetime) -> list[dict]:
    recent = (now - timedelta(days=2)).isoformat()
    older = (now - timedelta(days=14)).isoformat()
    return [
        # New & 100% fit (0 missing)
        {
            'id': 'v1',
            'title': 'Junior Data Analyst',
            'company': 'Kaspi',
            'profession': 'Data Analyst',
            'location_country': 'KZ',
            'location_city': 'almaty',
            'work_format': 'office',
            'eligibility': 'kz',
            'salary_min': 500000,
            'salary_max': 700000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': recent,
            'skills': ['python', 'sql'],
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/1',
        },
        # New & 1 missing (Power BI) -> still matching with default missing_max=1
        {
            'id': 'v2',
            'title': 'BI Analyst',
            'company': 'Freedom',
            'profession': 'Data Analyst',
            'location_country': 'KZ',
            'location_city': 'astana',
            'work_format': 'hybrid',
            'eligibility': 'kz',
            'salary_min': 800000,
            'salary_max': 800000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': recent,
            'skills': ['python', 'sql', 'power bi'],
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/2',
        },
        # New & 2 missing (Power BI, dbt) -> not ready, counts toward top missing
        {
            'id': 'v3',
            'title': 'Senior Analytics Engineer',
            'company': 'GlobalCo',
            'profession': 'Data Analyst',
            'is_remote': True,
            'worldwide': True,
            'eligibility': 'worldwide',
            'salary_min': 48000,
            'salary_max': 72000,
            'salary_currency': 'USD',
            'salary_period': 'year',
            'published_at': recent,
            'skills': ['sql', 'power bi', 'dbt'],
            'source': 'himalayas',
            'url': 'https://himalayas.app/jobs/3',
        },
        # Older (>7d ago) & 0 missing -> counts in "week ago" baseline & median salary
        {
            'id': 'v4',
            'title': 'SQL Analyst',
            'company': 'Halyk',
            'profession': 'Data Analyst',
            'location_country': 'KZ',
            'salary_min': 400000,
            'salary_max': 400000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': older,
            'skills': ['sql'],
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/4',
        },
        # Older & matching in USD annual (60000/yr = 5000/mo)
        {
            'id': 'v5',
            'title': 'Remote Python Analyst',
            'company': 'RemoteOrg',
            'profession': 'Data Analyst',
            'is_remote': True,
            'eligibility': 'kz_listed',
            'salary_min': 60000,
            'salary_max': 60000,
            'salary_currency': 'USD',
            'salary_period': 'year',
            'published_at': older,
            'skills': ['python', 'sql'],
            'source': 'freehire',
            'url': 'https://freehire.me/jobs/5',
        },
    ]


def test_compute_salary_medians_separates_currencies_and_annual() -> None:
    items = [
        {'salary_min': 400000, 'salary_max': 600000, 'salary_currency': 'KZT', 'salary_period': 'month'},
        {'salary_min': 800000, 'salary_max': 800000, 'salary_currency': 'KZT', 'salary_period': 'month'},
        {'salary_min': 60000, 'salary_max': 60000, 'salary_currency': 'USD', 'salary_period': 'year'},
    ]
    meds = compute_salary_medians(items)
    assert meds == [
        {'currency': 'KZT', 'median': 650000, 'count': 2},
        {'currency': 'USD', 'median': 5000, 'count': 1},
    ]


def test_careerflow_me_without_login_uses_config_skills_and_published_after(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru', skills=['python', 'sql']))

    saved_cache: list[list[dict]] = []
    monkeypatch.setattr('careerflow_cli.me.save_last_vacancies', lambda items: (saved_cache.append(items), tmp_path / 'last.json')[1])

    now = datetime.now(UTC)
    vacancies = _make_vacancies(now)
    requests_seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(request)
        if request.url.path == '/market/vacancies':
            if request.url.params.get('published_after'):
                recent_only = [v for v in vacancies if v['id'] in {'v1', 'v2', 'v3'}]
                return httpx.Response(200, json={'total': len(recent_only), 'items': recent_only})
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies})
        return httpx.Response(404)

    # JSON output (fallback path on 404 for /market/vacancies/match)
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['me', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['matching_now'] == 4  # v1, v2, v4, v5
    assert payload['matching_before'] == 2  # v4, v5
    assert payload['new_matching'] == 2  # v1, v2
    assert payload['top_missing'][0]['skill'] == 'Power BI'
    assert payload['top_missing'][0]['count'] == 2
    assert [v['id'] for v in payload['top_new']] == ['v1', 'v2', 'v3']
    assert payload['medians'] == [
        {'currency': 'KZT', 'median': 600000, 'count': 3},
        {'currency': 'USD', 'median': 5000, 'count': 1},
    ]
    # Rate-limit safety: only 2 GET calls after 1 fallback probe when <50 items
    get_reqs = [r for r in requests_seen if r.method == 'GET']
    assert len(get_reqs) == 2
    assert any(r.url.params.get('published_after') for r in get_reqs)
    # Top new vacancies cached for `careerflow open 1` / `careerflow apply 1`
    assert [v['id'] for v in saved_cache[-1]] == ['v1', 'v2', 'v3']

    # Rich Russian output + Markdown
    client_ru = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['--lang', 'ru', 'me'], client=client_ru) == 0
    out_ru = capsys.readouterr().out
    assert 'Твой рынок' in out_ru
    assert 'Power BI (2)' in out_ru
    assert 'Junior Data Analyst' in out_ru
    assert '600 000 KZT/мес (n=3)' in out_ru

    client_md = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['me', '--md'], client=client_md) == 0
    out_md = capsys.readouterr().out
    assert '| # | Вакансия |' in out_md
    assert '[Junior Data Analyst](https://hh.kz/vacancy/1)' in out_md


def test_careerflow_me_missing_skills_returns_exit_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=[]))
    client = CareerFlowClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={})), retries=0)
    assert main(['me'], client=client) == 2
    assert 'careerflow config --skills' in capsys.readouterr().err


def test_careerflow_me_uses_account_skills_when_signed_in(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=[]))
    monkeypatch.setattr('careerflow_cli.me.save_last_vacancies', lambda _items: tmp_path / 'last.json')

    now = datetime.now(UTC)
    vacancies = _make_vacancies(now)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/recommendation/history':
            return httpx.Response(200, json={'items': [{'results': {'_formData': {'skills': ['python', 'sql']}}}]})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies})
        return httpx.Response(404)

    client = CareerFlowClient(token='cf_cli_test_token', transport=httpx.MockTransport(handler), retries=0)
    assert main(['me', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['skills'] == ['python', 'sql']
    assert payload['matching_now'] == 4
