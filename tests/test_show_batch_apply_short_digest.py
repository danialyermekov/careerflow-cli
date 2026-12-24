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
    assert '5 tracked' in joined
    assert 'Waiting >=7d without reply: 1' in ' '.join(joined.split())


def test_rich_markup_escaping_in_show_open_and_apply(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setattr('webbrowser.open', lambda _url: True)

    save_last_vacancies([
        {
            'source': 'freehire',
            'source_id': 'm1',
            'title': 'Backend [remote] developer',
            'company': 'Acme [KZ]',
            'url': 'https://freehire.me/jobs/m1',
            'skills': ['Python', 'C++ [20]'],
        },
        {
            'source': 'freehire',
            'source_id': 'm2',
            'title': 'Dev [/b] lead',
            'company': 'Beta [/bold]',
            'url': 'https://freehire.me/jobs/m2',
            'skills': ['Go'],
        },
    ])

    # show MUST not swallow [remote] or crash with MarkupError on [/b]
    assert main(['--no-color', 'show', '1']) == 0
    out1 = capsys.readouterr().out
    assert 'Backend [remote] developer' in out1
    assert 'Acme [KZ]' in out1

    assert main(['--no-color', 'show', '2']) == 0
    out2 = capsys.readouterr().out
    assert 'Dev [/b] lead' in out2
    assert 'Beta [/bold]' in out2

    # open MUST render literal brackets safely
    assert main(['--no-color', 'open', '1', '2']) == 0
    out_open = capsys.readouterr().out
    assert 'Backend [remote] developer' in out_open
    assert 'Dev [/b] lead' in out_open

    # apply MUST render literal brackets safely
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/applications' and request.method == 'POST':
            body = json.loads(request.content)
            title = 'Backend [remote] developer' if body.get('source_id') == 'm1' else 'Dev [/b] lead'
            return httpx.Response(201, json={'id': 'app-1', 'title': title, 'company': 'Acme [/b]', 'status': 'applied'})
        return httpx.Response(404)

    client = CareerFlowClient(base_url='https://careerflow.live', token='tok', transport=httpx.MockTransport(handler))
    assert main(['--no-color', 'apply', '1', '2'], client=client) == 0
    out_apply = capsys.readouterr().out
    assert 'Backend [remote] developer' in out_apply
    assert 'Dev [/b] lead' in out_apply


def test_batch_apply_partial_failure_continues_and_stops_on_auth_or_rate_limit(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    save_last_vacancies([
        {'source': 'hh', 'source_id': '1', 'title': 'Job 1', 'company': 'Co1', 'url': 'https://hh.kz/vacancy/1'},
        {'source': 'hh', 'source_id': '2', 'title': 'Job 2', 'company': 'Co2', 'url': 'https://hh.kz/vacancy/2'},
        {'source': 'hh', 'source_id': '3', 'title': 'Job 3', 'company': 'Co3', 'url': 'https://hh.kz/vacancy/3'},
    ])

    # Case A: #2 fails with 400 -> #1 and #3 STILL succeed, returns non-zero (1)
    seen_ids_a: list[str] = []

    def handler_partial(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sid = str(body.get('source_id'))
        seen_ids_a.append(sid)
        if sid == '2':
            return httpx.Response(400, json={'detail': 'Invalid vacancy'})
        return httpx.Response(201, json={'id': f'app-{sid}', 'title': f'Job {sid}', 'company': 'Co', 'status': 'applied'})

    client_a = CareerFlowClient(token='tok', transport=httpx.MockTransport(handler_partial), retries=0)
    rc_a = main(['apply', '1-3', '--json'], client=client_a)
    assert rc_a == 1
    assert seen_ids_a == ['1', '2', '3']
    data_a = json.loads(capsys.readouterr().out)
    assert data_a['ok'] is False
    assert data_a['stopped_early'] is False
    assert [r['ok'] for r in data_a['results']] == [True, False, True]
    assert data_a['results'][0]['application']['id'] == 'app-1'
    assert data_a['results'][2]['application']['id'] == 'app-3'

    # Case B: #2 fails with 401 (auth) -> stops immediately (never calls #3), STILL reports #1 as saved!
    seen_ids_b: list[str] = []

    def handler_auth(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sid = str(body.get('source_id'))
        seen_ids_b.append(sid)
        if sid == '2':
            return httpx.Response(401, json={'detail': 'Token expired'})
        return httpx.Response(201, json={'id': f'app-{sid}', 'title': f'Job {sid}', 'company': 'Co', 'status': 'applied'})

    client_b = CareerFlowClient(token='tok', transport=httpx.MockTransport(handler_auth), retries=0)
    rc_b = main(['apply', '1-3', '--json'], client=client_b)
    assert rc_b == 1
    assert seen_ids_b == ['1', '2']  # stopped before #3!
    data_b = json.loads(capsys.readouterr().out)
    assert data_b['stopped_early'] is True
    assert len(data_b['results']) == 2
    assert data_b['results'][0]['ok'] is True
    assert data_b['results'][1]['ok'] is False
    assert data_b['results'][1]['status_code'] == 401

    # Case C: #2 fails with 429 (rate limit) in text output -> shows saved #1 and stopped notice
    seen_ids_c: list[str] = []

    def handler_rl(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sid = str(body.get('source_id'))
        seen_ids_c.append(sid)
        if sid == '2':
            return httpx.Response(429, json={'detail': 'Too many requests'})
        return httpx.Response(201, json={'id': f'app-{sid}', 'title': f'Job {sid}', 'company': 'Co', 'status': 'applied'})

    client_c = CareerFlowClient(token='tok', transport=httpx.MockTransport(handler_rl), retries=0)
    rc_c = main(['--no-color', 'apply', '1-3'], client=client_c)
    assert rc_c == 1
    assert seen_ids_c == ['1', '2']
    out_c = capsys.readouterr().out
    assert 'Job 1' in out_c
    assert '1 saved' in out_c
