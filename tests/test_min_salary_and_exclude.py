"""Tests for `--min-salary` and `-x/--exclude` filters across vacancies, saved searches, new, and me."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.export import (
    filter_exclude,
    filter_min_salary,
    parse_exclude_terms,
    parse_min_salary,
)
from careerflow_cli.main import main

NOW_RECENT = (datetime.now(UTC) - timedelta(days=1)).isoformat()

VACANCIES = [
    {
        'id': 'low-kzt',
        'title': 'Intern Data Analyst',
        'company': 'SmallShop',
        'salary_min': 200000,
        'salary_max': 250000,
        'salary_currency': 'KZT',
        'salary_period': 'month',
        'skills': ['excel', 'sql'],
        'published_at': NOW_RECENT,
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/1',
    },
    {
        'id': 'mid-kzt',
        'title': 'Middle Data Analyst',
        'company': 'Kaspi',
        'salary_min': 600000,
        'salary_max': 800000,
        'salary_currency': 'KZT',
        'salary_period': 'month',
        'skills': ['python', 'sql'],
        'published_at': NOW_RECENT,
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/2',
    },
    {
        'id': 'senior-kzt',
        'title': 'Senior 1C Analyst',
        'company': 'AgencyX',
        'salary_min': 900000,
        'salary_max': 1100000,
        'salary_currency': 'KZT',
        'salary_period': 'month',
        'skills': ['1c', 'sql'],
        'published_at': NOW_RECENT,
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/3',
    },
    {
        'id': 'usd-annual',
        'title': 'Remote Analytics Engineer',
        'company': 'GlobalCo',
        'salary_min': 48000,
        'salary_max': 60000,
        'salary_currency': 'USD',
        'salary_period': 'year',  # 5000 USD/mo = 2.5M KZT/mo
        'skills': ['python', 'sql'],
        'published_at': NOW_RECENT,
        'source': 'himalayas',
        'url': 'https://himalayas.app/jobs/4',
    },
    {
        'id': 'no-salary',
        'title': 'Data Analyst',
        'company': 'MysteryCorp',
        'skills': ['python', 'sql'],
        'published_at': NOW_RECENT,
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/5',
    },
]


def test_parse_min_salary_and_filter() -> None:
    assert parse_min_salary('500k') == 500_000.0
    assert parse_min_salary('1.2m') == 1_200_000.0
    assert parse_min_salary('600 000 kzt') == 600_000.0
    assert parse_min_salary('$3k') == 1_500_000.0
    assert parse_min_salary('3000usd') == 1_500_000.0
    assert parse_min_salary('€2.5k') == 1_350_000.0

    with pytest.raises(ValueError, match='Invalid --min-salary'):
        parse_min_salary('abc')
    with pytest.raises(ValueError, match='above zero'):
        parse_min_salary('0')

    kept_600k = filter_min_salary(VACANCIES, parse_min_salary('600k'))
    assert [v['id'] for v in kept_600k] == ['mid-kzt', 'senior-kzt', 'usd-annual']

    kept_4k_usd = filter_min_salary(VACANCIES, parse_min_salary('$4k'))
    assert [v['id'] for v in kept_4k_usd] == ['usd-annual']


def test_parse_exclude_and_filter() -> None:
    terms = parse_exclude_terms('Senior, 1c; agencyx, senior')
    assert terms == ['senior', '1c', 'agencyx']
    kept = filter_exclude(VACANCIES, terms)
    assert 'senior-kzt' not in [v['id'] for v in kept]
    assert 'mid-kzt' in [v['id'] for v in kept]


def test_cli_vacancies_search_save_and_me_min_salary_and_exclude(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setattr('careerflow_cli.main.save_last_vacancies', lambda _items: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.me.save_last_vacancies', lambda _items: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.searches.config_path', lambda: tmp_path / 'config.toml')

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(VACANCIES), 'items': VACANCIES})
        return httpx.Response(404)

    # vacancies --min-salary 500k -x "senior, 1c" auto-sends has_salary=true
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['vacancies', '--min-salary', '500k', '-x', 'senior, 1c', '--json'], client=client) == 0
    out = json.loads(capsys.readouterr().out)
    assert [i['id'] for i in out['items']] == ['mid-kzt', 'usd-annual']
    assert seen[-1].url.params.get('has_salary') == 'true'

    # Invalid --min-salary returns exit code 2
    assert main(['vacancies', '--min-salary', 'not-a-number'], client=client) == 2
    capsys.readouterr()

    # search save + new preserves min_salary and exclude
    client_s = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['search', 'save', 'good-pay', '--min-salary', '500k', '--exclude', 'agencyx'], client=client_s) == 0
    saved_text = capsys.readouterr().out
    assert 'min>=500k' in saved_text
    assert 'exclude="agencyx"' in saved_text
    assert main(['new', 'good-pay', '--json'], client=client_s) == 0
    new_out = json.loads(capsys.readouterr().out)
    assert [i['id'] for i in new_out['items']] == ['mid-kzt', 'usd-annual']

    # me --min-salary $3k
    client_m = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['me', '--min-salary', '$3k', '--json'], client=client_m) == 0
    me_out = json.loads(capsys.readouterr().out)
    assert me_out['matching_now'] == 1
    assert [i['id'] for i in me_out['top_new']] == ['usd-annual']


@pytest.mark.parametrize(('raw', 'country', 'expected'), [
    ('200,000', 'kz', 200_000.0),
    ('500,000', 'kz', 500_000.0),
    ('1,200,000', 'kz', 1_200_000.0),
    ('500 000', 'kz', 500_000.0),
    ('500\u00a0000', 'kz', 500_000.0),
    ('500.000', 'kz', 500_000.0),
    ('3,000 USD', 'kz', 1_500_000.0),
    ('$3,000', 'kz', 1_500_000.0),
    ('200к', 'ru', 1_000_000.0),
    ('1,5м', 'kz', 1_500_000.0),
    ('1,500k', 'kz', 1_500_000.0),
    ('200k₽', 'ru', 1_000_000.0),
])
def test_parse_min_salary_matches_backend_rule(raw: str, country: str, expected: float) -> None:
    assert parse_min_salary(raw, default_country=country) == expected


@pytest.mark.parametrize('raw', ['от 500к', '1,23', '500.5', '1,200.000', '$500 RUB', '0k', '-100k'])
def test_parse_min_salary_rejects_invalid_formats(raw: str) -> None:
    with pytest.raises(ValueError, match='Invalid --min-salary'):
        parse_min_salary(raw)

