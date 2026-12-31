"""Tests for market analytics commands: compare, skills, salaries (table, --json, --csv)."""
import csv
import io
import json

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main

HIST_BY_PROF = {
    'Data Analyst': {
        'updated': '2026-12-18',
        'snapshot': {'open': 86, 'country': 37, 'remote': 49, 'sources': {'hh': 28, 'freehire': 50}},
        'series': [
            {'day': '2026-12-11', 'open': 84, 'new': 84, 'reconstructed': True},
            *({'day': f'2026-12-{day}', 'open': 80, 'new': 0} for day in range(12, 16)),
            {'day': '2026-12-16', 'open': 82, 'new': 2, 'reconstructed': False},
            {'day': '2026-12-17', 'open': 97, 'new': 30, 'reconstructed': False},
            {'day': '2026-12-18', 'open': 86, 'new': 1, 'reconstructed': False},
        ],
        'skills': [
            {'skill': 'sql', 'open': 58, 'share': 0.67},
            {'skill': 'python', 'open': 40, 'share': 0.47},
            {'skill': 'powerbi', 'open': 28, 'share': 0.33},
            {'skill': 'excel', 'open': 24, 'share': 0.28},
            {'skill': 'tableau', 'open': 20, 'share': 0.23},
        ],
    },
    'Data Scientist': {
        'updated': '2026-12-18',
        'snapshot': {'open': 40, 'country': 10, 'remote': 30, 'sources': {'freehire': 30}},
        'series': [
            {'day': '2026-12-15', 'open': 38, 'new': 38, 'reconstructed': True},
            {'day': '2026-12-18', 'open': 40, 'new': 5, 'reconstructed': False},
        ],
        'skills': [
            {'skill': 'python', 'open': 35, 'share': 0.88},
            {'skill': 'sql', 'open': 22, 'share': 0.55},
        ],
    },
    'Data Engineer': {
        'updated': '2026-12-18',
        'snapshot': {'open': 117, 'country': 45, 'remote': 72, 'sources': {'hh': 45, 'freehire': 72}},
        'series': [
            {'day': '2026-12-15', 'open': 110, 'new': 110, 'reconstructed': True},
            {'day': '2026-12-17', 'open': 115, 'new': 12, 'reconstructed': False},
            {'day': '2026-12-18', 'open': 117, 'new': 4, 'reconstructed': False},
        ],
        'skills': [
            {'skill': 'python', 'open': 85, 'share': 0.73},
            {'skill': 'sql', 'open': 82, 'share': 0.70},
            {'skill': 'airflow', 'open': 45, 'share': 0.38},
        ],
    },
    None: {
        'updated': '2026-12-18',
        'snapshot': {'open': 2992, 'country': 772, 'remote': 2220, 'sources': {'hh': 753, 'freehire': 1724}},
        'series': [],
        'skills': [
            {'skill': 'python', 'open': 810, 'share': 0.27},
            {'skill': 'sql', 'open': 750, 'share': 0.25},
            {'skill': 'git', 'open': 630, 'share': 0.21},
        ],
    },
}

SALARIES_BY_PROF = {
    'Data Analyst': {
        'profession': 'Data Analyst',
        'open': 86,
        'with_salary': 11,
        'period': 'month',
        'groups': [{'currency': 'KZT', 'count': 7, 'median': 800000, 'p25': 625000, 'p75': 1300000}],
    },
    'Data Scientist': {
        'profession': 'Data Scientist',
        'open': 40,
        'with_salary': 2,
        'period': 'month',
        'groups': [],
    },
    'Data Engineer': {
        'profession': 'Data Engineer',
        'open': 117,
        'with_salary': 18,
        'period': 'month',
        'groups': [
            {'currency': 'USD', 'count': 10, 'median': 6500, 'p25': 5000, 'p75': 8500},
            {'currency': 'KZT', 'count': 8, 'median': 1200000, 'p25': 900000, 'p75': 1500000},
        ],
    },
}

JUNIORS_SAMPLE = {
    'open': 2992,
    'junior': 153,
    'professions': [
        {'profession': 'Data Analyst', 'junior': 8, 'open': 86, 'share': 0.093},
        {'profession': 'Data Scientist', 'junior': 2, 'open': 40, 'share': 0.05},
        {'profession': 'Data Engineer', 'junior': 9, 'open': 117, 'share': 0.077},
    ],
}


def _analytics_client() -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            prof = request.url.params.get('profession')
            return httpx.Response(200, json=HIST_BY_PROF[prof])
        if p == '/market/salaries':
            prof = request.url.params['profession']
            return httpx.Response(200, json=SALARIES_BY_PROF[prof])
        if p == '/market/juniors':
            return httpx.Response(200, json=JUNIORS_SAMPLE)
        return httpx.Response(404)

    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))


def test_compare_table_json_csv_and_validation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    assert main(['compare', 'da', 'ds', 'de'], client=_analytics_client()) == 0
    out = capsys.readouterr().out
    assert 'Data Analyst' in out and 'Data Scientist' in out and 'Data Engineer' in out
    assert '+33' in out  # 2 + 30 + 1 (excludes reconstructed 84)
    assert '800 000 KZT' in out and '6 500 USD' in out
    assert 'Power BI' in out

    # --json
    assert main(['compare', 'da', 'ds', '--json'], client=_analytics_client()) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [p['profession'] for p in payload['professions']] == ['Data Analyst', 'Data Scientist']
    assert payload['professions'][0]['new_7d'] == 33
    assert payload['professions'][1]['new_7d'] is None  # one counted day is not a week

    # --csv
    assert main(['compare', 'da', 'de', '--csv'], client=_analytics_client()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0][0] == 'profession' and len(rows) == 3
    assert rows[1][0] == 'Data Analyst' and rows[1][4] == '33'

    # Fewer than two distinct professions -> exit 2.
    assert main(['compare', 'da', 'data analyst'], client=_analytics_client()) == 2
    assert 'at least two' in capsys.readouterr().err


def test_skills_market_and_profession_bars_json_csv(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    # Overall market skills
    assert main(['skills'], client=_analytics_client()) == 0
    out = capsys.readouterr().out
    assert 'Весь IT-рынок' in out and 'Python' in out and '27%' in out

    # Profession-specific skills (--json & --csv)
    assert main(['skills', 'da', '--json'], client=_analytics_client()) == 0
    js = json.loads(capsys.readouterr().out)
    assert js['profession'] == 'Data Analyst' and js['skills'][0]['skill'] == 'sql'

    assert main(['skills', 'da', '--csv'], client=_analytics_client()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0] == ['skill', 'open', 'share'] and rows[1][0] == 'SQL'


def test_salaries_multi_currency_empty_json_csv(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    # Multi-currency table
    assert main(['salaries', 'de'], client=_analytics_client()) == 0
    out = capsys.readouterr().out
    assert '18 of 117' in out and '6 500 USD' in out and '1 200 000 KZT' in out

    # Empty salary groups
    assert main(['salaries', 'ds'], client=_analytics_client()) == 0
    assert 'Too few postings' in capsys.readouterr().out

    # --json & --csv
    assert main(['salaries', 'de', '--json'], client=_analytics_client()) == 0
    assert len(json.loads(capsys.readouterr().out)['groups']) == 2

    assert main(['salaries', 'de', '--csv'], client=_analytics_client()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0][1] == 'currency' and len(rows) == 3
    assert rows[1][1] == 'USD' and rows[2][1] == 'KZT'


@pytest.mark.parametrize('command', ['salaries', 'profession'])
def test_every_level_has_its_vacancies_and_its_salary_in_the_currency_of_the_market(
    command: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '120')
    usd = {'currency': 'USD', 'count': 9, 'p25': 1, 'median': 3000, 'p75': 2}
    rub = {'currency': 'RUB', 'count': 5, 'p25': 1, 'median': 210000, 'p75': 2}
    levels = [{'level': 'junior', 'open': 12, 'groups': []}, {'level': 'middle', 'open': 40, 'groups': [usd, rub]},
              {'level': 'senior', 'open': 7, 'groups': [usd]}, {'level': 'lead', 'open': 0, 'groups': []}]

    def handler(request: httpx.Request) -> httpx.Response:
        answer = {'/market/history': HIST_BY_PROF['Data Analyst'], '/market/juniors': JUNIORS_SAMPLE, '/market/professions': {'items': []},
                  '/market/salaries': {'open': 59, 'with_salary': 14, 'period': 'month', 'groups': [], 'levels': levels}}
        return httpx.Response(200, json=answer[request.url.path])

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    assert main([command, 'da', '--country', 'ru'], client=client) == 0
    rows = [[cell.strip() for cell in line.split('│')[1:-1]] for line in capsys.readouterr().out.splitlines() if '│' in line]
    assert ['Junior (без опыта)', '12', '—', '—'] in rows
    assert ['Middle', '40', '210 000 ₽', '5'] in rows and ['Senior', '7', '3 000 USD', '9'] in rows
    assert not [row for row in rows if row[0] == 'Lead']


def test_a_skill_shows_who_asks_for_it_and_names_an_unknown_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '120')
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({'path': request.url.path, **dict(request.url.params)})
        if request.url.params.get('skill') in {'zzz', None}:  # None: the question about a misspelling
            return httpx.Response(404, json={'detail': 'Unknown skill: zzz'})
        return httpx.Response(200, json={
            'skill': 'powerbi', 'open': 1200, 'total': 10000, 'share': .12, 'new_7d': 80, 'junior': 40, 'with_salary': 9, 'period': 'month',
            'groups': [{'currency': 'RUB', 'count': 9, 'p25': 100000, 'median': 150000, 'p75': 200000}], 'levels': [],
            'professions': [{'profession': 'Data Analyst', 'slug': 'data-analyst', 'open': 700, 'share': .6}],
            'with': [{'skill': 'sql', 'open': 900, 'share': .75}]})

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    assert main(['skill', 'power', 'bi', '--country', 'ru'], client=client) == 0
    assert seen == [{'path': '/market/skill', 'skill': 'power bi', 'country': 'RU'}]
    out = capsys.readouterr().out
    rows = [[cell.strip() for cell in line.split('│')[1:-1]] for line in out.splitlines() if '│' in line]
    assert ['Аналитик данных', '700', '60%'] in rows and ['SQL', '900', '75%'] in rows
    assert '1 200' in out and '150 000 ₽' in out and 'https://careerflow.live/market?skill=powerbi&country=ru' in out
    assert 'Где выучить: careerflow courses powerbi' in out
    assert main(['skill', 'zzz'], client=client) == 2
    assert 'Неизвестный навык: zzz' in capsys.readouterr().err


def _market(monkeypatch: pytest.MonkeyPatch, answers: dict[str, dict]) -> tuple[CareerFlowClient, list[dict[str, str]]]:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '120')
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append({'path': request.url.path, **dict(request.url.params)})
        if request.url.params.get('city') == 'atlantis':
            return httpx.Response(404, json={'detail': 'Unknown city: atlantis'})
        return httpx.Response(200, json=answers[request.url.path])

    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler)), seen


def test_a_city_shows_who_is_wanted_and_its_pay_next_to_the_country(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client, seen = _market(monkeypatch, {'/market/city': {
        'country': 'RU', 'city': 'kazan', 'open': 1200, 'share': .12, 'new_7d': 80, 'junior': 40, 'with_salary': 9, 'period': 'month',
        'formats': [{'format': 'office', 'open': 700, 'share': .6}, {'format': 'remote', 'open': 0, 'share': 0}],
        'groups': [{'currency': 'RUB', 'count': 9, 'p25': 100000, 'median': 150000, 'p75': 200000}], 'levels': [],
        'country_salary': {'currency': 'RUB', 'count': 3000, 'p25': 1, 'median': 180000, 'p75': 2},
        'professions': [{'profession': 'QA Engineer', 'slug': 'qa-engineer', 'open': 240, 'share': .2}],
        'skills': [{'skill': 'sql', 'open': 600, 'share': .5}]}})
    assert main(['city', 'Казань', '--lang', 'ru'], client=client) == 0
    assert seen == [{'path': '/market/city', 'city': 'kazan'}]
    out = capsys.readouterr().out
    assert 'Казань' in out and '1 200 (12% по стране)' in out and 'Офис: 700' in out and 'Удалённо' not in out
    assert 'Медиана по всей стране: 180 000 ₽ (n=3 000)' in out and '/cities/kazan' in out
    rows = [[cell.strip() for cell in line.split('│')[1:-1]] for line in out.splitlines() if '│' in line]
    assert ['QA-инженер', '240', '20%'] in rows and ['SQL', '600', '50%'] in rows
    assert main(['city', 'atlantis'], client=client) == 2
    assert 'atlantis' in capsys.readouterr().err


def test_compare_leaves_out_a_row_without_any_number(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    assert main(['compare', 'da', 'ds'], client=_analytics_client()) == 0
    whole = capsys.readouterr().out
    assert 'New (7d)' in whole and 'Junior share' in whole
    assert main(['compare', 'da', 'ds', '--level', 'middle'], client=_analytics_client()) == 0  # juniors do not follow the level
    assert 'Junior share' not in capsys.readouterr().out
    assert main(['compare', 'da', 'ds', '--level', 'middle', '--json'], client=_analytics_client()) == 0
    assert json.loads(capsys.readouterr().out)['professions'][0]['junior_open'] is None


def test_salaries_without_a_profession_compare_all_of_them(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def pay(median: int) -> dict[str, int]:
        return {'count': 7, 'p25': median - 1000, 'median': median, 'p75': median + 1000}

    client, seen = _market(monkeypatch, {'/market/salaries/overview': {
        'country': 'RU', 'currency': 'RUB', 'open': 100, 'with_salary': 25, 'salary': pay(150000), 'levels': {'senior': pay(300000)},
        'professions': [{'profession': 'Backend Developer', 'salary': pay(200000), 'levels': {'senior': pay(250000), 'lead': None}},
                        {'profession': 'QA Engineer', 'salary': pay(150000), 'levels': {'senior': None, 'lead': None}},
                        {'profession': 'Data Analyst', 'salary': pay(140000), 'levels': {'senior': pay(300000), 'lead': None}}]}})
    assert main(['salaries', '--country', 'ru', '--csv'], client=client) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[1] == ['Backend Developer', 'all', 'RUB', '7', '199000', '200000', '201000'] and len(rows) == 4
    assert seen == [{'path': '/market/salaries/overview', 'country': 'RU'}]
    assert main(['salaries', '--level', 'senior', '--md'], client=client) == 0
    assert [line.split('|')[1].strip() for line in capsys.readouterr().out.splitlines()[2:]] == ['Аналитик данных', 'Бэкенд-разработчик']
    assert main(['salaries'], client=client) == 0
    assert '25 из 100 открытых вакансий (25%)' in capsys.readouterr().out
    assert main(['salaries', '--level', 'lead'], client=client) == 0
    assert 'не набралось достаточно' in capsys.readouterr().out
    assert main(['salaries', '--place', 'remote'], client=client) == 2


def test_every_name_of_a_city_the_cli_prints_is_a_name_it_takes() -> None:
    from careerflow_cli.api import CITY_LABELS, normalize_city

    wrong = {label: normalize_city(label) for labels in CITY_LABELS.values() for slug, label in labels.items() if normalize_city(label) != slug}
    assert wrong == {}


def test_salaries_of_one_level_name_it_everywhere(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    pay = {'count': 7, 'p25': 1, 'median': 2, 'p75': 3}
    client, _ = _market(monkeypatch, {'/market/salaries/overview': {
        'country': 'KZ', 'updated': '2026-12-24', 'currency': 'KZT', 'open': 100, 'with_salary': 25, 'salary': pay, 'levels': {},
        'professions': [{'profession': 'Backend Developer', 'salary': pay, 'levels': {'senior': {**pay, 'median': 9}}},
                        {'profession': 'QA Engineer', 'salary': pay, 'levels': None}]}})
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru', default_place='remote'))
    assert main(['salaries', '--level', 'senior', '--json'], client=client) == 0
    body = json.loads(capsys.readouterr().out)
    assert (body['level'], [row['profession'] for row in body['professions']], body['professions'][0]['salary']['median']) == ('senior', ['Backend Developer'], 9)
    assert main(['salaries', '--json'], client=client) == 0
    assert len(json.loads(capsys.readouterr().out)['professions']) == 2
    assert main(['salaries', '--level', 'lead'], client=client) == 0
    out = ' '.join(capsys.readouterr().out.split())
    assert 'уровне (Lead)' in out and 'Место из настроек (remote)' in out


def test_names_no_server_could_know_and_a_server_without_these_pages(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    client, seen = _market(monkeypatch, {})
    for command in (['skill', ''], ['skill', 'python,', 'sql'], ['skill', 'x' * 61], ['city', ''], ['city', 'x' * 61]):
        assert main(command, client=client) == 2, command
    assert seen == []
    capsys.readouterr()

    old = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(lambda request: httpx.Response(404, json={'detail': 'Not Found'})))
    for command in (['skill', 'python'], ['city', 'almaty'], ['salaries']):
        assert main(command, client=old) == 1, command
        assert 'этого пока не умеет' in ' '.join(capsys.readouterr().err.split())


def test_a_second_skill_is_not_dropped_silently(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    client, _ = _market(monkeypatch, {'/market/skill': {'skill': 'docker', 'open': 0}})
    assert main(['skill', 'k8s', 'docker'], client=client) == 0
    assert 'по одному навыку' in capsys.readouterr().out
    client, _ = _market(monkeypatch, {'/market/skill': {'skill': 'powerbi', 'open': 0}})
    assert main(['skill', 'power', 'bi'], client=client) == 0
    assert 'по одному навыку' not in capsys.readouterr().out


def test_an_offer_is_placed_among_the_quartiles(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    pay = {'count': 7, 'p25': 400000, 'median': 500000, 'p75': 700000}
    client, _ = _market(monkeypatch, {
        '/market/salaries/overview': {'country': 'KZ', 'currency': 'KZT', 'open': 100, 'with_salary': 25, 'salary': pay, 'levels': {'senior': None},
                                      'professions': [{'profession': 'Data Analyst', 'salary': pay, 'levels': {}}]},
        '/market/salaries': {'open': 100, 'with_salary': 9, 'period': 'month', 'groups': [{**pay, 'currency': 'USD'}, {**pay, 'currency': 'KZT'}], 'levels': []}})

    def said(*command: str) -> str:
        assert main(['salaries', *command], client=client) == 0
        return ' '.join(capsys.readouterr().out.split())

    assert '450 000 KZT в месяц: ниже медианы на 10%, но в средней половине. Медиана 500 000 KZT, половина платит 400 000 – 700 000 KZT (вакансий: 7). Их мало' in said('--offer', '450k')
    assert 'выше, чем в трёх четвертях' in said('da', '--offer', '$1.5k')
    assert 'ниже, чем в трёх четвертях' in said('da', '--offer', '450') and 'Это вся сумма?' in said('da', '--offer', '450')
    assert 'сравнить не с чем' in said('--level', 'senior', '--offer', '450k')
    assert json.loads(said('da', '--offer', '500 000', '--json'))['offer'] == {'amount': 500000, 'currency': 'KZT', 'position': 'middle_half', 'median_diff_pct': 0}
    assert 'offer' not in json.loads(said('da', '--json'))
    for wrong in (['--offer', 'много'], ['--offer', '450k', '--csv'], ['da', '--offer', '0'], ['da', '--offer', '']):
        assert main(['salaries', *wrong], client=client) == 2, wrong
    assert '--offer' in capsys.readouterr().err


@pytest.mark.parametrize(('answer', 'said'), [
    (httpx.Response(200, json={'skill_suggestions': {'dockr': 'docker'}}), 'Unknown skill: dockr. Did you mean: Docker?'),
    (httpx.Response(200, json={'skill_suggestions': {}}), 'Unknown skill: dockr.'),
    (httpx.Response(500), 'Unknown skill: dockr.'),
])
def test_a_misspelt_skill_gets_the_suggestion_of_the_server(
    answer: httpx.Response, said: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    server = httpx.MockTransport(lambda request: answer if request.method == 'POST' else httpx.Response(404, json={'detail': 'Unknown skill'}))
    assert main(['skill', 'dockr'], client=CareerFlowClient(transport=server, retries=0)) == 2
    assert capsys.readouterr().err.strip() == f'Error: {said}'
