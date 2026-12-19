"""Tests for `careerflow show <N>`, batch `careerflow apply 1 3 / 1-3`, and `careerflow digest --short`."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.main import main
from careerflow_cli.searches import save_search
from careerflow_cli.vacancies_store import save_last_vacancies


def test_show_vacancy_offline_text_json_and_errors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    # Empty cache -> exit 2
    assert main(['--no-color', 'show', '1']) == 2
    capsys.readouterr()

    save_last_vacancies([
        {
            'id': 'v1',
            'title': 'ML Engineer',
            'company': 'Kaspi',
            'profession': 'Machine Learning Engineer',
            'location_city': 'astana',
            'work_format': 'hybrid',
            'eligibility': 'kz',
            'seniority': 'middle',
            'salary_min': 900000,
            'salary_max': 1200000,
            'salary_currency': 'KZT',
            'published_at': '2026-12-18T10:00:00+00:00',
            'source': 'freehire',
            'url': 'https://freehire.me/jobs/1',
            'skills': ['Python', 'SQL', 'PyTorch', 'Docker'],
        },
    ])

    # Out of range -> exit 2
    assert main(['--no-color', 'show', '5']) == 2
    capsys.readouterr()

    # Card output with skills fit highlight
    assert main(['--no-color', 'show', '1', '--skills', 'python, sql, docker']) == 0
    out = capsys.readouterr().out
    assert 'ML Engineer' in out
    assert 'Kaspi' in out
    assert '3/4' in out
    assert 'PyTorch' in out
    assert 'https://freehire.me/jobs/1' in out

    # JSON output
    assert main(['show', '1', '--skills', 'python, sql', '--json']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['index'] == 1
    assert payload['vacancy']['title'] == 'ML Engineer'
    assert payload['fit']['matched'] == 2
    assert payload['fit']['total'] == 4
    assert 'PyTorch' in payload['fit']['missing']


def test_batch_apply_range_and_single_json_compatibility(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    save_last_vacancies([
        {'source': 'hh', 'source_id': '101', 'title': 'DS #1', 'company': 'Co1', 'url': 'https://hh.kz/vacancy/101'},
        {'source': 'freehire', 'source_id': '202', 'title': 'ML #2', 'company': 'Co2', 'url': 'https://freehire.me/202'},
        {'source': 'hh', 'source_id': '303', 'title': 'DE #3', 'company': 'Co3', 'url': 'https://hh.kz/vacancy/303'},
    ])

    submitted: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/applications' and request.method == 'POST':
            body = json.loads(request.content.decode('utf-8'))
            submitted.append(body)
            sid = body.get('source_id', 'x')
            return httpx.Response(
                201,
                json={
                    'id': f'app-{sid}',
                    'title': f'Job {sid}',
                    'company': 'Acme',
                    'status': body.get('status', 'applied'),
                },
            )
        return httpx.Response(404)

    client = CareerFlowClient(
        base_url='https://careerflow.live',
        token='cf_cli_tok',
        transport=httpx.MockTransport(handler),
    )

    # Single target preserves legacy JSON shape
    assert main(['apply', '1', '--json'], client=client) == 0
    single = json.loads(capsys.readouterr().out)
    assert single['created'] is True
    assert single['application']['id'] == 'app-101'

    # Batch range `1-3`
    submitted.clear()
    assert main(['apply', '1-3', '--note', 'batch', '--json'], client=client) == 0
    batch = json.loads(capsys.readouterr().out)
    assert len(batch['results']) == 3
    assert [s['source_id'] for s in submitted] == ['101', '202', '303']
    assert all(s.get('note') == 'batch' for s in submitted)


def test_digest_short_mode(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    save_search('ds-kz', {'country': 'kz', 'profession': 'Data Scientist', 'skills': 'python, sql'})

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 1850, 'country': 1100, 'remote': 750, 'sources': {'hh': 1000}},
                    'series': [{'day': '2026-12-18', 'open': 1850, 'new': 42, 'reconstructed': False}],
                },
            )
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'total': 1,
                    'offset': 0,
                    'items': [
                        {
                            'id': 'v1',
                            'title': 'DS',
                            'company': 'Kaspi',
                            'source': 'hh',
                            'url': 'https://hh.kz/vacancy/1',
                            'skills': ['Python', 'SQL', 'Docker'],
                        },
                    ],
                },
            )
        if request.url.path == '/applications':
            return httpx.Response(
                200,
                json={
                    'summary': {'total': 5, 'reached': {'interview': 2, 'offer': 0}},
                    'items': [
                        {
                            'id': 'app-1',
                            'title': 'Old DS',
                            'company': 'Bank',
                            'status': 'applied',
                            'updated_at': '2026-12-01T10:00:00+00:00',
                        },
                    ],
                },
            )
        return httpx.Response(404)

    client = CareerFlowClient(
        base_url='https://careerflow.live',
        token='cf_cli_tok',
        transport=httpx.MockTransport(handler),
    )
    assert main(['--no-color', 'digest', '--short'], client=client) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert 2 <= len(out) <= 4
    joined = '\n'.join(out)
    assert '1 850' in joined
    assert 'ds-kz +1 (1 ready)' in joined
    assert '5 total' in joined
    assert '1 stale >=7d' in joined
