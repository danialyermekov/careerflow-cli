"""Tests for optional local JSON vacancy feeds (`local_vacancies.json` / `local_sources/*.json`)."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.local_sources import filter_local_vacancies, load_local_vacancies
from careerflow_cli.main import main


def _write_feed(path: Path, items: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'items': items}, ensure_ascii=False), encoding='utf-8')


def test_local_sources_load_filter_and_cli_merge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    feed_path = tmp_path / 'local_vacancies.json'
    _write_feed(feed_path, [
        {
            'id': 'custom:1',
            'source': 'custom_board',
            'title': 'ML Engineer',
            'company': 'LocalAI',
            'url': 'https://example.local/j/1',
            'profession': 'Machine Learning Engineer',
            'skills': ['Python', 'PyTorch', 'SQL'],
            'location_country': 'KZ',
            'location_city': 'almaty',
            'work_format': 'office',
            'is_remote': False,
            'worldwide': False,
            'eligibility': 'kz',
            'seniority': 'middle',
            'salary_min': 1_200_000,
            'salary_max': 1_500_000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': '2026-12-20T10:00:00+00:00',
        },
        {
            'id': 'custom:2',
            'source': 'custom_board',
            'title': 'Backend Developer',
            'company': 'OtherCo',
            'url': 'https://example.local/j/2',
            'profession': 'Backend Developer',
            'skills': ['Go', 'PostgreSQL'],
            'location_country': 'KZ',
            'location_city': 'astana',
            'work_format': 'remote',
            'is_remote': True,
            'worldwide': False,
            'eligibility': 'kz',
            'seniority': 'senior',
            'published_at': '2026-12-19T10:00:00+00:00',
        },
    ])
    monkeypatch.setenv('CAREERFLOW_LOCAL_VACANCIES', str(feed_path))

    loaded = load_local_vacancies()
    assert len(loaded) == 2
    ml_only = filter_local_vacancies(loaded, professions=['Machine Learning Engineer'], city='almaty', has_salary=True)
    assert len(ml_only) == 1 and ml_only[0]['company'] == 'LocalAI'

    remote_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal remote_calls
        remote_calls += 1
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={
                'updated': '2026-12-20',
                'total': 1,
                'items': [{
                    'id': 'hh:99',
                    'source': 'hh',
                    'title': 'ML Engineer (Remote)',
                    'company': 'RemoteCo',
                    'url': 'https://hh.kz/vacancy/99',
                    'profession': 'Machine Learning Engineer',
                    'skills': ['Python', 'SQL'],
                    'location_country': 'KZ',
                    'location_city': 'almaty',
                    'work_format': 'remote',
                    'published_at': '2026-12-18T10:00:00+00:00',
                }],
            })
        return httpx.Response(404)

    # 1. Local-only --source skips remote API completely (0 network calls)
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    rc = main(['vacancies', '--source', 'custom_board', '--profession', 'ml', '--json'], client=client)
    assert rc == 0
    assert remote_calls == 0
    p1 = json.loads(capsys.readouterr().out)
    assert p1['total'] == 1 and p1['items'][0]['company'] == 'LocalAI'

    # 2. Default merged search combines remote + local items
    rc = main(['vacancies', '--profession', 'ml', '--json'], client=client)
    assert rc == 0
    assert remote_calls == 1
    p2 = json.loads(capsys.readouterr().out)
    assert p2['total'] == 2
    assert {it['company'] for it in p2['items']} == {'LocalAI', 'RemoteCo'}

    # 3. --no-local ignores local feed
    rc = main(['vacancies', '--profession', 'ml', '--no-local', '--json'], client=client)
    assert rc == 0
    p3 = json.loads(capsys.readouterr().out)
    assert p3['total'] == 1 and p3['items'][0]['company'] == 'RemoteCo'


def test_local_vacancies_take_their_place_in_the_order_by_fit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    feed = tmp_path / 'local_vacancies.json'
    _write_feed(feed, [
        {'id': 'a', 'source': 'custom_board', 'title': 'Half', 'company': 'A', 'url': 'https://example.local/a',
         'skills': ['Python', 'Go'], 'published_at': '2026-12-20T10:00:00+00:00'},
        {'id': 'b', 'source': 'custom_board', 'title': 'Full', 'company': 'B', 'url': 'https://example.local/b',
         'skills': ['Python', 'SQL'], 'published_at': '2026-12-01T10:00:00+00:00'},
    ])
    monkeypatch.setenv('CAREERFLOW_LOCAL_VACANCIES', str(feed))
    remote = {'title': 'None', 'company': 'C', 'url': 'https://hh.kz/vacancy/9', 'source': 'hh', 'skills': ['Java'],
              'published_at': '2026-12-21T10:00:00+00:00'}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 1, 'offset': 0, 'items': [remote]})
        return httpx.Response(404)

    def titles(*extra: str) -> list[str]:
        client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
        assert main(['vacancies', '--skills', 'python,sql', '--json', *extra], client=client) == 0
        return [item['title'] for item in json.loads(capsys.readouterr().out)['items']]

    assert titles('--sort', 'fit') == ['Full', 'Half', 'None']
    assert titles('--sort', 'date', '--limit', '2') == ['None', 'Half']
