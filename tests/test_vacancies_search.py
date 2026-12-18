"""Tests for server-side vacancy search/filters, pagination, `careerflow open`, and TUI source/search."""
import json
from pathlib import Path

import httpx
import pytest
from textual.widgets import Button, Input

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.vacancies_store import load_last_vacancies

SAMPLE_HISTORY = {
    'updated': '2026-12-18',
    'snapshot': {'open': 100, 'country': 40, 'remote': 60, 'sources': {'hh': 40, 'freehire': 60}},
    'series': [{'day': '2026-12-18', 'open': 100}],
    'professions': [{'profession': 'Backend Developer', 'open': 30, 'change': 2}],
    'skills': [{'skill': 'go', 'share': 0.2}],
}

SAMPLE_JUNIORS = {
    'open': 100,
    'junior': 15,
    'in_country': 10,
    'remote': 5,
    'experience': {'none': 5, 'one_to_three': 20},
    'professions': [{'profession': 'Backend Developer', 'junior': 5, 'open': 30, 'share': 0.16}],
    'skills': [{'skill': 'go', 'share': 0.2}],
    'salary': {'groups': []},
    'companies': [],
}


def test_vacancies_server_search_source_salary_and_open_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache_file = tmp_path / 'last_vacancies.json'
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: cache_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    recorded: list[dict[str, str]] = []
    server_items = [
        {
            'title': 'Senior Golang Engineer',
            'company': 'Kaspi.kz',
            'url': 'https://hh.kz/vacancy/101',
            'source': 'hh',
            'source_id': 'hh-101',
            'location_country': 'KZ',
            'salary_min': 1200000,
            'salary_currency': 'KZT',
            'skills': ['go', 'postgresql'],
        },
        {
            'title': 'Go Backend Developer',
            'company': 'Kolesa',
            'url': 'https://hh.kz/vacancy/102',
            'source': 'hh',
            'source_id': 'hh-102',
            'location_country': 'KZ',
            'skills': ['go', 'docker'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            recorded.append(dict(request.url.params))
            # Return both items untouched to prove --salary-only delegates to server (no client filtering).
            return httpx.Response(200, json={'total': 2, 'offset': 0, 'items': server_items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    rc = main(['vacancies', '-q', 'golang', '--source', 'hh', '--salary-only'], client=client)
    out = capsys.readouterr().out
    assert rc == 0
    assert recorded[-1]['q'] == 'golang'
    assert recorded[-1]['source'] == 'hh'
    assert recorded[-1]['has_salary'] == 'true'
    # Both items returned by server remain visible (no client-side salary filtering).
    assert 'Senior Golang' in out and 'Go Backend' in out
    assert 'careerflow open <N>' in out
    assert len(load_last_vacancies(path=cache_file)) == 2

    # `careerflow open 2` opens the 2nd cached vacancy in the browser.
    opened_urls: list[str] = []
    monkeypatch.setattr('careerflow_cli.main.webbrowser.open', lambda url: (opened_urls.append(url) or True))
    rc_open = main(['open', '2'], client=client)
    open_out = capsys.readouterr().out
    assert rc_open == 0
    assert opened_urls == ['https://hh.kz/vacancy/102']
    assert '#2' in open_out and 'Kolesa' in open_out

    # `--print-url` prints URL directly without opening browser.
    assert main(['open', '1', '--print-url'], client=client) == 0
    assert capsys.readouterr().out.strip() == 'https://hh.kz/vacancy/101'

    # Out-of-range index returns exit 2.
    assert main(['open', '5'], client=client) == 2
    assert 'out of range' in capsys.readouterr().out


def test_vacancies_pagination_over_50_and_limit_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    pages: list[tuple[int, int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            offset = int(request.url.params['offset'])
            limit = int(request.url.params['limit'])
            pages.append((offset, limit))
            total = 135
            count = max(0, min(limit, total - offset))
            items = [
                {
                    'title': f'Job #{offset + i + 1}',
                    'company': 'Acme',
                    'url': f'https://hh.kz/vacancy/{offset + i + 1}',
                    'source': 'hh',
                    'source_id': f'hh-{offset + i + 1}',
                    'location_country': 'KZ',
                }
                for i in range(count)
            ]
            return httpx.Response(200, json={'total': total, 'offset': offset, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    assert main(['vacancies', '--limit', '120', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['total'] == 135
    assert len(payload['items']) == 120
    assert pages == [(0, 50), (50, 50), (100, 20)]

    # Limits outside 1..200 are rejected cleanly with exit code 2.
    assert main(['vacancies', '--limit', '201'], client=client) == 2
    assert '200' in capsys.readouterr().out
    assert main(['vacancies', '--limit', '0'], client=client) == 2


async def test_tui_vacancies_server_search_source_and_salary_filters() -> None:
    queries: list[dict[str, str]] = []
    vac_items = [
        {
            'title': 'Go Engineer',
            'company': 'Kaspi',
            'url': 'https://hh.kz/vacancy/1',
            'source': 'hh',
            'location_country': 'KZ',
            'salary_min': 900000,
            'salary_currency': 'KZT',
            'skills': ['go'],
        },
        {
            'title': 'Python Remote',
            'company': 'Global',
            'url': 'https://himalayas.app/jobs/2',
            'source': 'himalayas',
            'location_country': None,
            'skills': ['python'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=SAMPLE_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/market/vacancies':
            params = dict(request.url.params)
            queries.append(params)
            items = list(vac_items)
            if params.get('source'):
                items = [i for i in items if i['source'] == params['source']]
            if params.get('has_salary') == 'true':
                items = [i for i in items if i.get('salary_min')]
            if params.get('q'):
                needle = params['q'].lower()
                items = [i for i in items if needle in i['title'].lower()]
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.2)
        await pilot.press('3')
        await pilot.pause(0.25)

        # Press `/` -> focus #vac-search, type "golang", press Enter -> server receives q=golang.
        await pilot.press('slash')
        assert isinstance(app.focused, Input) and app.focused.id == 'vac-search'
        app.query_one('#vac-search', Input).value = 'go'
        await pilot.press('enter')
        await pilot.pause(0.25)
        assert queries[-1].get('q') == 'go'
        assert len(app.query_one('#vac-table').rows) == 1

        # Clear query and cycle source with `s` -> server receives source=hh.
        await pilot.press('slash')
        app.query_one('#vac-search', Input).value = ''
        await pilot.press('enter')
        await pilot.pause(0.25)
        await pilot.press('s')
        await pilot.pause(0.25)
        assert queries[-1].get('source') == 'hh'
        assert 'hh.kz' in str(app.query_one('#vf-source-btn', Button).label)

        # Click salary-only -> server receives has_salary=true.
        await pilot.click('#vf-salary-only')
        await pilot.pause(0.25)
        assert queries[-1].get('has_salary') == 'true'
    await client.aclose()
