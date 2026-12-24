"""Tests for daily vacancy-triage conveniences: `last`, multi-index `open`, and `search run`."""
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.completion import generate_completion
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.searches import load_seen, save_search, update_seen
from careerflow_cli.vacancies_store import load_last_vacancies, save_last_vacancies


def _sample_vacancies(count: int = 5) -> list[dict[str, Any]]:
    return [
        {
            'title': f'Data Scientist #{i}',
            'company': f'Company {i}',
            'url': f'https://hh.kz/vacancy/{1000 + i}',
            'source': 'hh',
            'source_id': f'hh-{1000 + i}',
            'location_country': 'KZ',
            'location_city': 'astana' if i % 2 else 'almaty',
            'work_format': 'hybrid',
            'eligibility': 'kz',
            'seniority': 'junior',
            'salary_min': 400000 + i * 50000,
            'salary_currency': 'KZT',
            'skills': ['python', 'sql'],
        }
        for i in range(1, count + 1)
    ]


def test_last_replays_cache_offline_in_all_formats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache_file = tmp_path / 'last_vacancies.json'
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: cache_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    # Empty cache returns exit code 2.
    assert main(['last']) == 2
    assert 'careerflow vacancies' in capsys.readouterr().err

    # Populate cache and verify `last` makes zero HTTP calls.
    save_last_vacancies(_sample_vacancies(3), path=cache_file)

    def fail_transport(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f'Unexpected network call: {request.url}')

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(fail_transport))

    assert main(['last'], client=client) == 0
    out_table = capsys.readouterr().out
    assert 'Last cached vacancies (3)' in out_table
    assert 'Data Scientist #1' in out_table
    assert 'Company 3' in out_table

    assert main(['last', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['total'] == 3
    assert len(payload['items']) == 3

    assert main(['last', '--csv'], client=client) == 0
    csv_out = capsys.readouterr().out
    assert 'Data Scientist #2' in csv_out
    assert 'https://hh.kz/vacancy/1002' in csv_out

    assert main(['last', '--md'], client=client) == 0
    md_out = capsys.readouterr().out
    assert '| # |' in md_out and 'Company 1' in md_out


def test_open_supports_multiple_indices_ranges_and_guardrails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cache_file = tmp_path / 'last_vacancies.json'
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: cache_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    save_last_vacancies(_sample_vacancies(12), path=cache_file)

    opened_urls: list[str] = []
    monkeypatch.setattr('careerflow_cli.main.webbrowser.open', lambda url: (opened_urls.append(url) or True))

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(lambda _: httpx.Response(404)))

    # Space-separated + range + overlapping dedup preserves order.
    assert main(['open', '1', '3-5', '4'], client=client) == 0
    out = capsys.readouterr().out
    assert opened_urls == [
        'https://hh.kz/vacancy/1001',
        'https://hh.kz/vacancy/1003',
        'https://hh.kz/vacancy/1004',
        'https://hh.kz/vacancy/1005',
    ]
    assert '#1' in out and '#5' in out

    # Comma-separated + --print-url does not open browser.
    opened_urls.clear()
    assert main(['open', '2,6', '--print-url'], client=client) == 0
    urls_out = capsys.readouterr().out.strip().splitlines()
    assert urls_out == ['https://hh.kz/vacancy/1002', 'https://hh.kz/vacancy/1006']
    assert opened_urls == []

    # Guardrail: >10 at once rejected cleanly without opening any tabs.
    assert main(['open', '1-11'], client=client) == 2
    assert 'at most 10' in capsys.readouterr().err
    assert opened_urls == []

    # Invalid range & non-numeric token rejected cleanly.
    assert main(['open', '5-2'], client=client) == 2
    assert 'Invalid vacancy number or range' in capsys.readouterr().err
    assert main(['open', 'abc'], client=client) == 2
    assert 'Invalid vacancy number or range' in capsys.readouterr().err
    assert main(['open', '99'], client=client) == 2
    assert 'out of range' in capsys.readouterr().err


def test_search_run_and_show_do_not_mutate_seen_and_support_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen_vacancies.json'
    cache_file = tmp_path / 'last_vacancies.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_file)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: cache_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python']))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    save_search('ds-astana', {'profession': 'Data Scientist', 'city': 'astana', 'limit': 20})
    update_seen('ds-astana', ['hh:hh-1001'])

    items = _sample_vacancies(3)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            assert request.url.params.get('profession') == 'Data Scientist'
            assert request.url.params.get('city') == 'astana'
            return httpx.Response(200, json={'total': 3, 'offset': 0, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))

    # Unknown search returns exit 2.
    assert main(['search', 'run', 'missing'], client=client) == 2
    assert 'not found' in capsys.readouterr().err

    # `search run` displays all 3 items (including already-seen hh-1001), does NOT modify seen, updates last cache.
    assert main(['search', 'run', 'ds-astana'], client=client) == 0
    out = capsys.readouterr().out
    assert 'Saved search "ds-astana"' in out
    assert 'Data Scientist #1' in out
    assert 'Data Scientist #3' in out
    assert load_seen('ds-astana') == ['hh:hh-1001']
    assert len(load_last_vacancies(path=cache_file)) == 3

    # Alias `search show` + --json works and keeps seen untouched.
    assert main(['search', 'show', 'ds-astana', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['name'] == 'ds-astana'
    assert len(payload['items']) == 3
    assert payload['items'][0]['fit']['matched'] == 1
    assert load_seen('ds-astana') == ['hh:hh-1001']

    # File export via -o works.
    out_csv = tmp_path / 'run.csv'
    assert main(['search', 'run', 'ds-astana', '-o', str(out_csv)], client=client) == 0
    capsys.readouterr()
    assert out_csv.exists() and 'Data Scientist #2' in out_csv.read_text(encoding='utf-8')


def test_completions_include_last_and_search_run() -> None:
    for shell in ('powershell', 'bash', 'zsh'):
        script = generate_completion(shell)
        assert 'last' in script
        assert 'run' in script
        assert 'show' in script


def test_last_cache_keeps_place_level_and_salary(tmp_path):
    from careerflow_cli.vacancies_store import load_last_vacancies, save_last_vacancies

    path = tmp_path / 'last_vacancies.json'
    save_last_vacancies([{
        'title': 'BI analyst', 'company': 'Neocode', 'url': 'https://hh.kz/vacancy/1', 'source': 'hh', 'source_id': '1',
        'seniority': 'Mid-level', 'location_country': 'KZ', 'location_city': 'almaty', 'work_format': 'office',
        'is_remote': False, 'eligibility': 'kz', 'salary_min': 500000, 'salary_currency': 'KZT', 'salary_period': 'month',
    }], path=path)
    cached = load_last_vacancies(path=path)[0]
    assert (cached['location_city'], cached['work_format'], cached['is_remote'], cached['seniority']) == ('almaty', 'office', False, 'Mid-level')
    assert (cached['eligibility'], cached['salary_min'], cached['salary_currency']) == ('kz', 500000, 'KZT')
