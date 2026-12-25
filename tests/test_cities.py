"""Tests for `careerflow cities` Kazakhstan city and work-format breakdown."""
import csv
import io
import json

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.cities import compute_city_breakdown
from careerflow_cli.config import UserConfig
from careerflow_cli.export import format_vacancy_place
from careerflow_cli.main import main

VACANCIES = [
    {
        'id': '1',
        'location_city': 'almaty',
        'location_country': 'KZ',
        'work_format': 'office',
        'eligibility': 'kz',
        'salary_min': 500000,
        'salary_max': 700000,
        'salary_currency': 'KZT',
        'skills': ['sql', 'python'],
    },
    {
        'id': '2',
        'location_city': 'almaty',
        'location_country': 'KZ',
        'work_format': 'hybrid',
        'eligibility': 'kz',
        'salary_min': 800000,
        'salary_max': 800000,
        'salary_currency': 'KZT',
        'skills': ['sql', 'power bi'],
    },
    {
        'id': '3',
        'location_city': 'astana',
        'location_country': 'KZ',
        'work_format': 'office',
        'eligibility': 'kz',
        'skills': ['python', 'docker'],
    },
    {
        'id': '4',
        'is_remote': True,
        'worldwide': True,
        'work_format': 'remote',
        'eligibility': 'worldwide',
        'salary_min': 48000,
        'salary_max': 72000,
        'salary_currency': 'USD',
        'salary_period': 'year',
        'skills': ['python', 'dbt'],
    },
    {
        'id': '5',
        'is_remote': True,
        'worldwide': False,
        'work_format': 'remote',
        'eligibility': 'kz_listed',
        'skills': ['sql'],
    },
]


def test_compute_city_breakdown_groups_and_formats() -> None:
    rows = compute_city_breakdown(VACANCIES, lang='ru', top=10)
    assert rows[0]['location'] == 'Алматы'
    assert rows[0]['open'] == 2
    assert rows[0]['share_pct'] == 40.0
    assert (rows[0]['office'], rows[0]['hybrid'], rows[0]['remote']) == (1, 1, 0)
    # Below MIN_SALARY_SAMPLE (5), medians are intentionally omitted
    assert rows[0]['medians'] == []
    assert rows[0]['top_skills'][0] == 'SQL'

    by_key = {r['key']: r for r in rows}
    assert by_key['astana']['location'] == 'Астана'
    assert by_key['__worldwide__']['location'] == 'Мир (удалённо)'
    assert by_key['__worldwide__']['with_salary'] == 1
    assert by_key['__worldwide__']['medians'] == []
    assert by_key['__kz_listed__']['location'] == 'КЗ в списке (удал.)'


def test_cli_cities_json_csv_md_and_ru_table(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            if request.url.params.get('eligibility'):
                return httpx.Response(200, json={'total': 1, 'items': []})
            cities = [{'city': 'almaty', 'count': 612}, {'city': 'astana', 'count': 86}]
            return httpx.Response(200, json={'total': 700, 'cities': cities, 'items': VACANCIES})
        return httpx.Response(404)

    # JSON
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['cities', 'da', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['profession'] == 'Data Analyst'
    assert payload['locations'][0]['key'] == 'almaty'

    # CSV
    client_csv = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['cities', '--csv'], client=client_csv) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows[0]['open'] == '612' and rows[0]['sampled'] == '2'  # the market, not the postings that were read
    assert rows[0]['office'] == '1'
    assert rows[0]['hybrid'] == '1'

    # MD
    client_md = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['--lang', 'en', 'cities', '--md'], client=client_md) == 0
    md = capsys.readouterr().out
    assert '| # | Location | Open |' in md
    assert '| 1 | Almaty | 612 | 87.4% | 1 / 1 / 0 |' in md

    # Russian Rich output
    client_ru = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['--lang', 'ru', 'cities', 'da'], client=client_ru) == 0
    out_ru = capsys.readouterr().out
    assert 'Срез по городам и удалёнке' in out_ru
    assert 'Алматы' in out_ru
    assert 'Астана' in out_ru


def test_a_job_open_in_two_cities_counts_in_both() -> None:
    job = {'title': 'DevOps', 'location_city': 'astana', 'other_cities': ['almaty'], 'work_format': 'office', 'skills': ['docker']}
    rows = compute_city_breakdown([job], counts={'astana': 1, 'almaty': 1}, total=1)
    assert [row['share_pct'] for row in rows] == [100.0, 100.0]
    assert {row['key']: (row['open'], row['sampled']) for row in rows} == {'astana': (1, 1), 'almaty': (1, 1)}


def test_every_vacancy_is_somewhere_though_some_are_in_two_cities(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    def handler(request: httpx.Request) -> httpx.Response:
        answer = {'total': 100, 'cities': [{'city': 'almaty', 'count': 60}, {'city': 'astana', 'count': 30}], 'items': [], 'no_city': 30}
        asked = request.url.params.get('eligibility')
        return httpx.Response(200, json=answer | {'worldwide': {'total': 10}, 'kz_listed': {'total': 0}, 'kz': {'total': 90, 'no_city': 20}}.get(asked, {}))

    assert main(['cities', '--json'], client=CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)) == 0
    rows = json.loads(capsys.readouterr().out)['locations']
    assert [(row['key'], row['open'], row['share_pct']) for row in rows] == [
        ('almaty', 60, 60.0), ('astana', 30, 30.0), ('__kz_other__', 20, 20.0), ('__worldwide__', 10, 10.0)]


@pytest.mark.parametrize('answer', [httpx.Response(503), httpx.Response(404), httpx.ReadTimeout('slow')])
def test_the_cities_are_shown_when_the_facts_do_not_come(
    answer: httpx.Response | Exception, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/cities':
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(answer.status_code)
        if request.url.params.get('eligibility'):
            return httpx.Response(200, json={'total': 0, 'items': [], 'no_city': 0})
        return httpx.Response(200, json={'total': 90, 'cities': [{'city': 'almaty', 'count': 60}], 'items': VACANCIES})

    assert main(['cities', '--md'], client=CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)) == 0
    assert '| 1 | Almaty | 60 |' in (out := capsys.readouterr().out) and 'Top skills' in out


def test_the_whole_market_shows_what_is_counted_over_every_vacancy_of_a_city(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '160')
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if request.url.path == '/market/cities':
            salary = {'currency': 'KZT', 'count': 273, 'median': 700000, 'p25': 500000, 'p75': 900000}
            return httpx.Response(200, json={'items': [{'city': 'almaty', 'open': 60, 'junior': 28, 'profession': 'Data Analyst', 'salary': salary},
                                                       {'city': 'astana', 'open': 30, 'junior': 9, 'profession': 'QA Engineer', 'salary': None}]})
        if request.url.params.get('eligibility'):
            return httpx.Response(200, json={'total': 0, 'items': [], 'no_city': 0})
        cities = [{'city': 'almaty', 'count': 60}, {'city': 'astana', 'count': 30}]
        return httpx.Response(200, json={'total': 90, 'cities': cities, 'items': VACANCIES})

    def run(*argv: str) -> str:
        assert main(['cities', *argv], client=CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)) == 0
        return capsys.readouterr().out

    assert '| 1 | Almaty | 60 | 66.7% | 28 | 700 000 KZT (n=273) | Data Analyst |' in (shown := run('--md'))
    assert '| 2 | Astana | 30 | 33.3% | 9 | — | QA Engineer |' in shown and 'every posting' in shown
    first = next(csv.DictReader(io.StringIO(run('--csv'))))
    assert (first['top_profession'], first['median_basis']) == ('Data Analyst', 'all')
    assert json.loads(run('--json'))['locations'][0]['salary']['median'] == 700000
    asked.clear()
    assert 'Top skills' in run('--md', '--level', 'middle') and '/market/cities' not in asked  # it knows no filters

@pytest.mark.parametrize(('others', 'short', 'full'), [
    (['astana'], 'Almaty +1 · Office', 'Almaty, Astana · Office'), (None, 'Almaty · Office', 'Almaty · Office'),
    (1, 'Almaty · Office', 'Almaty · Office'), ('astana', 'Almaty · Office', 'Almaty · Office'),
])
def test_the_cities_of_a_vacancy_are_named(others: object, short: str, full: str) -> None:
    item = {'location_city': 'almaty', 'work_format': 'office', 'other_cities': others}
    assert (format_vacancy_place(item), format_vacancy_place(item, every_city=True)) == (short, full)
