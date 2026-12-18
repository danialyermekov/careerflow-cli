"""Tests for optional vacancy `eligibility` (`kz`, `worldwide`, `kz_listed`) across CLI, exports, and TUI."""
import csv
import io
import json
from pathlib import Path

import httpx
import pytest
from textual.widgets import DataTable, Static

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.export import (
    export_vacancies_to_file,
    format_vacancies_csv,
    format_vacancies_markdown,
    format_vacancy_eligibility,
)
from careerflow_cli.main import main

VACANCIES_WITH_ELIGIBILITY = [
    {
        'id': 'v1',
        'title': 'Data Analyst',
        'company': 'Kaspi',
        'profession': 'Data Analyst',
        'location_country': 'KZ',
        'location_city': 'almaty',
        'work_format': 'office',
        'is_remote': False,
        'worldwide': False,
        'eligibility': 'kz',
        'source': 'hh',
        'skills': ['sql', 'python'],
        'url': 'https://hh.kz/vacancy/1',
    },
    {
        'id': 'v2',
        'title': 'Remote ML Engineer',
        'company': 'GlobalAI',
        'profession': 'Machine Learning Engineer',
        'location_country': None,
        'is_remote': True,
        'worldwide': True,
        'eligibility': 'worldwide',
        'source': 'himalayas',
        'skills': ['python'],
        'url': 'https://himalayas.app/jobs/2',
    },
    {
        'id': 'v3',
        'title': 'Backend Engineer',
        'company': 'EuroTech',
        'profession': 'Backend Developer',
        'location_country': None,
        'is_remote': True,
        'worldwide': False,
        'eligibility': 'kz_listed',
        'source': 'freehire',
        'skills': ['go'],
        'url': 'https://freehire.me/jobs/3',
    },
]

VACANCIES_OLD_SERVER = [
    {
        'id': 'old1',
        'title': 'Legacy Role',
        'company': 'OldCorp',
        'profession': 'Data Analyst',
        'location_country': 'KZ',
        'is_remote': False,
        'worldwide': False,
        'source': 'hh',
        'skills': ['sql'],
        'url': 'https://hh.kz/vacancy/99',
    },
    {
        'id': 'old2',
        'title': 'Null Eligibility Role',
        'company': 'OldCorp2',
        'profession': 'Data Analyst',
        'location_country': None,
        'is_remote': True,
        'worldwide': False,
        'eligibility': None,
        'source': 'freehire',
        'skills': ['python'],
        'url': 'https://freehire.me/jobs/100',
    },
]

MARKET_HISTORY = {
    'updated': '2026-12-18',
    'snapshot': {'open': 100, 'country': 40, 'remote': 60, 'sources': {'hh': 40}},
    'series': [{'day': '2026-12-18', 'open': 100}],
    'professions': [{'profession': 'Data Analyst', 'open': 20, 'change': 1}],
    'skills': [{'skill': 'python', 'share': 0.3}],
}

JUNIORS_DATA = {
    'open': 100,
    'junior': 10,
    'in_country': 5,
    'remote': 5,
    'experience': {'none': 4, 'one_to_three': 12},
    'professions': [{'profession': 'Data Analyst', 'junior': 2, 'open': 20, 'share': 0.1}],
    'skills': [{'skill': 'sql', 'share': 0.4}],
    'salary': {'groups': []},
    'companies': [],
}


def test_format_vacancy_eligibility_en_ru_kk_and_missing() -> None:
    assert format_vacancy_eligibility({'eligibility': 'kz'}, 'en') == 'KZ'
    assert format_vacancy_eligibility({'eligibility': 'worldwide'}, 'en') == 'World'
    assert format_vacancy_eligibility({'eligibility': 'kz_listed'}, 'en') == 'KZ listed'

    assert format_vacancy_eligibility({'eligibility': 'kz'}, 'ru') == 'КЗ'
    assert format_vacancy_eligibility({'eligibility': 'worldwide'}, 'ru') == 'Мир'
    assert format_vacancy_eligibility({'eligibility': 'kz_listed'}, 'ru') == 'КЗ в списке'

    assert format_vacancy_eligibility({'eligibility': 'kz'}, 'kk') == 'ҚЗ'
    assert format_vacancy_eligibility({'eligibility': 'worldwide'}, 'kk') == 'Әлем'
    assert format_vacancy_eligibility({'eligibility': 'kz_listed'}, 'kk') == 'ҚЗ тізімде'

    assert format_vacancy_eligibility({}, 'en') == ''
    assert format_vacancy_eligibility({'eligibility': None}, 'ru') == ''
    assert format_vacancy_eligibility({'eligibility': ''}, 'kk') == ''


def test_cli_table_and_exports_with_eligibility(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.save_last_vacancies', lambda _items: tmp_path / 'last.json')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 3, 'items': VACANCIES_WITH_ELIGIBILITY})
        return httpx.Response(404)

    # EN table
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['vacancies'], client=client) == 0
    out_en = capsys.readouterr().out
    assert 'Access' in out_en
    assert 'KZ listed' in out_en
    assert 'World' in out_en

    # RU table
    client_ru = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['--lang', 'ru', 'vacancies'], client=client_ru) == 0
    out_ru = capsys.readouterr().out
    assert 'Доступ' in out_ru
    assert 'КЗ в списке' in out_ru
    assert 'Мир' in out_ru

    # JSON preserves eligibility
    client_json = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['vacancies', '--json'], client=client_json) == 0
    data = json.loads(capsys.readouterr().out)
    assert [i['eligibility'] for i in data['items']] == ['kz', 'worldwide', 'kz_listed']

    # CSV includes eligibility column
    csv_text = format_vacancies_csv(VACANCIES_WITH_ELIGIBILITY)
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert [r['eligibility'] for r in rows] == ['kz', 'worldwide', 'kz_listed']

    # Markdown includes localized column
    md_kk = format_vacancies_markdown(VACANCIES_WITH_ELIGIBILITY, lang='kk')
    assert 'Қолжетім.' in md_kk
    assert 'ҚЗ тізімде' in md_kk
    assert 'Әлем' in md_kk

    # File export + append preserves eligibility column in CSV and MD
    csv_file = tmp_path / 'jobs.csv'
    export_vacancies_to_file(csv_file, VACANCIES_WITH_ELIGIBILITY[:2])
    export_vacancies_to_file(csv_file, VACANCIES_WITH_ELIGIBILITY[2:], append=True)
    exported_rows = list(csv.DictReader(csv_file.open(encoding='utf8')))
    assert [r['eligibility'] for r in exported_rows] == ['kz', 'worldwide', 'kz_listed']

    md_file = tmp_path / 'jobs.md'
    export_vacancies_to_file(md_file, VACANCIES_WITH_ELIGIBILITY[:2], lang='en')
    export_vacancies_to_file(md_file, VACANCIES_WITH_ELIGIBILITY[2:], append=True, lang='en')
    md_content = md_file.read_text(encoding='utf8')
    assert 'KZ listed' in md_content


def test_cli_table_and_exports_without_eligibility_old_server(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.save_last_vacancies', lambda _items: tmp_path / 'last.json')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 2, 'items': VACANCIES_OLD_SERVER})
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['vacancies'], client=client) == 0
    out = capsys.readouterr().out
    assert 'Legacy Role' in out
    assert 'Access' not in out
    assert 'KZ listed' not in out

    csv_text = format_vacancies_csv(VACANCIES_OLD_SERVER)
    reader = csv.DictReader(io.StringIO(csv_text))
    assert 'eligibility' not in (reader.fieldnames or [])

    md_text = format_vacancies_markdown(VACANCIES_OLD_SERVER, lang='en')
    assert 'Access' not in md_text


async def test_tui_vacancies_shows_eligibility_and_handles_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    def make_handler(items: list[dict]) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == '/market/history':
                return httpx.Response(200, json=MARKET_HISTORY)
            if request.url.path == '/market/juniors':
                return httpx.Response(200, json=JUNIORS_DATA)
            if request.url.path == '/market/vacancies':
                return httpx.Response(200, json={'total': len(items), 'items': items})
            return httpx.Response(404)

        return httpx.MockTransport(handler)

    # With eligibility (RU)
    client = CareerFlowClient(transport=make_handler(VACANCIES_WITH_ELIGIBILITY), retries=0)
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='ru'))
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.15)
        await pilot.press('3')
        await pilot.pause(0.25)
        table = app.query_one('#vac-table', DataTable)
        rows = [table.get_row_at(i) for i in range(table.row_count)]
        places = [str(r[3]) for r in rows]
        assert 'Мир' in places
        assert 'КЗ в списке' in places
        detail = str(app.query_one('#vac-detail-body', Static).render())
        assert 'Доступность:' in detail
        assert 'КЗ' in detail
    await client.aclose()

    # Old server without eligibility
    client_old = CareerFlowClient(transport=make_handler(VACANCIES_OLD_SERVER), retries=0)
    app_old = CareerFlowApp(client=client_old, show_splash=False, config=UserConfig(lang='en'))
    async with app_old.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.15)
        await pilot.press('3')
        await pilot.pause(0.25)
        detail_old = str(app_old.query_one('#vac-detail-body', Static).render())
        assert 'Legacy Role' in detail_old
        assert 'Eligibility:' not in detail_old
    await client_old.aclose()
