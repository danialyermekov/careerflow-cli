"""Tests for `digest`, `companies`, sources breakdown, `--md` analytics export, and TTY spinner."""
import csv
import io
import json
from argparse import Namespace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from rich.console import Console

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import _should_use_spinner, _SpinnerTracker, main
from careerflow_cli.searches import load_seen, save_search, update_seen

HIST_MARKET = {
    'updated': '2026-12-18',
    'snapshot': {'open': 2992, 'country': 772, 'remote': 2220, 'sources': {'freehire': 1724, 'hh': 753, 'himalayas': 515}},
    'series': [
        {'day': '2026-12-15', 'open': 2900, 'new': 2900, 'reconstructed': True},
        {'day': '2026-12-17', 'open': 2960, 'new': 45, 'reconstructed': False},
        {'day': '2026-12-18', 'open': 2992, 'new': 32, 'reconstructed': False},
    ],
    'skills': [
        {'skill': 'python', 'open': 810, 'share': 0.27},
        {'skill': 'sql', 'open': 750, 'share': 0.25},
    ],
}

HIST_DA = {
    'updated': '2026-12-18',
    'snapshot': {'open': 86, 'country': 37, 'remote': 49, 'sources': {'hh': 28, 'freehire': 50, 'himalayas': 8}},
    'series': [
        {'day': '2026-12-15', 'open': 80, 'new': 80, 'reconstructed': True},
        {'day': '2026-12-18', 'open': 86, 'new': 6, 'reconstructed': False},
    ],
    'skills': [{'skill': 'sql', 'open': 58, 'share': 0.67}, {'skill': 'python', 'open': 40, 'share': 0.47}],
}

HIST_DE = {
    'updated': '2026-12-18',
    'snapshot': {'open': 117, 'country': 45, 'remote': 72, 'sources': {'hh': 45, 'freehire': 72}},
    'series': [{'day': '2026-12-18', 'open': 117, 'new': 4, 'reconstructed': False}],
    'skills': [{'skill': 'python', 'open': 85, 'share': 0.73}, {'skill': 'airflow', 'open': 45, 'share': 0.38}],
}

SALARIES_DA = {
    'profession': 'Data Analyst',
    'open': 86,
    'with_salary': 11,
    'period': 'month',
    'groups': [{'currency': 'KZT', 'count': 7, 'median': 800000, 'p25': 625000, 'p75': 1300000}],
}

SALARIES_DE = {
    'profession': 'Data Engineer',
    'open': 117,
    'with_salary': 18,
    'period': 'month',
    'groups': [{'currency': 'USD', 'count': 10, 'median': 6500, 'p25': 5000, 'p75': 8500}],
}

JUNIORS_SAMPLE = {
    'open': 2992,
    'junior': 153,
    'professions': [
        {'profession': 'Data Analyst', 'junior': 8, 'open': 86, 'share': 0.093},
        {'profession': 'Data Engineer', 'junior': 9, 'open': 117, 'share': 0.077},
    ],
}


def test_digest_read_only_peek_mark_seen_and_stale_apps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    save_search('da-kz', {'profession': 'Data Analyst', 'place': 'country', 'limit': 20}, path=searches_file)
    update_seen('da-kz', ['hh:1'], path=seen_file)

    now = datetime.now(UTC)
    vacancies = [
        {'title': 'Seen DA', 'company': 'Old', 'url': 'https://hh.kz/1', 'source': 'hh', 'source_id': '1', 'skills': ['sql']},
        {'title': 'Ready DA', 'company': 'Kaspi', 'url': 'https://hh.kz/2', 'source': 'hh', 'source_id': '2', 'skills': ['python', 'sql', 'powerbi']},
        {'title': 'Stretch DA', 'company': 'Bank', 'url': 'https://hh.kz/3', 'source': 'hh', 'source_id': '3', 'skills': ['python', 'sql', 'spark', 'kafka', 'dbt']},
    ]
    apps = {
        'items': [
            {
                'id': 'stale-1111',
                'title': 'BI Analyst',
                'company': 'Beeline',
                'status': 'applied',
                'updated_at': (now - timedelta(days=10)).isoformat(),
            },
            {
                'id': 'fresh-2222',
                'title': 'Data Analyst',
                'company': 'Kolesa',
                'status': 'applied',
                'updated_at': (now - timedelta(days=2)).isoformat(),
            },
            {
                'id': 'int-3333',
                'title': 'ML Engineer',
                'company': 'Kaspi',
                'status': 'interview',
                'updated_at': (now - timedelta(days=15)).isoformat(),
            },
        ],
        'summary': {'total': 3, 'reached': {'interview': 1, 'offer': 0}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=HIST_MARKET)
        if p == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'offset': 0, 'items': vacancies})
        if p == '/applications':
            return httpx.Response(200, json=apps)
        if p == '/recommendation/history':
            return httpx.Response(200, json={'items': []})
        return httpx.Response(404)

    def make_client(token: str | None = 'tok') -> CareerFlowClient:
        return CareerFlowClient('https://careerflow.live', token=token, retries=0, transport=httpx.MockTransport(handler))

    # 1. Default digest is read-only: reports +2 new (1 ready <=1 gap) and 1 stale application (>=7d).
    assert main(['digest'], client=make_client()) == 0
    out = ' '.join(capsys.readouterr().out.split())
    assert '2 992 open' in out and '+32 new' in out
    assert 'da-kz' in out and '+2 new' in out and '1 ready (<=1 gap)' in out
    assert 'BI Analyst' in out and 'Beeline' in out and '10d' in out
    assert 'Kolesa' not in out  # only 2d old, below stale_days=7
    assert 'Read-only preview' in out
    # Seen list untouched by read-only peek.
    assert load_seen('da-kz', path=seen_file) == ['hh:1']

    # 2. --mark-seen --json marks results seen and returns structured payload.
    assert main(['digest', '--mark-seen', '--json'], client=make_client()) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['marked_seen'] is True
    assert payload['market']['latest_new'] == 32
    assert payload['searches'] == [{'name': 'da-kz', 'new_count': 2, 'ready_new': 1}]
    assert [a['id'] for a in payload['applications']['stale']] == ['stale-11']
    assert set(load_seen('da-kz', path=seen_file)) == {'hh:1', 'hh:2', 'hh:3'}

    # 3. Subsequent digest now reports 0 new; signed-out shows login hint.
    assert main(['digest'], client=make_client(token=None)) == 0
    out2 = ' '.join(capsys.readouterr().out.split())
    assert '0 new' in out2 and 'careerflow login' in out2


def test_companies_aggregation_table_json_csv_and_md(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    limits: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/companies':
            limits.append(request.url.params['limit'])
            return httpx.Response(200, json={'country': 'KZ', 'total': 4565, 'items': [
                {'company': 'Kaspi.kz', 'open': 3, 'with_salary': 2, 'top_skills': ['sql', 'python'], 'sources': ['freehire', 'hh']},
                {'company': 'Kolesa Group', 'open': 1, 'with_salary': 1, 'top_skills': ['tableau'], 'sources': ['hh']}]})
        return httpx.Response(404)

    def make_client() -> CareerFlowClient:
        return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))

    assert main(['companies', 'da', '--place', 'kz'], client=make_client()) == 0
    out = ' '.join(capsys.readouterr().out.split())
    assert 'Kaspi.kz' in out and 'Kolesa Group' in out and 'Counted over 4 565 open postings' in out

    assert main(['companies', 'da', '--json'], client=make_client()) == 0
    js = json.loads(capsys.readouterr().out)
    assert js['companies'][0]['company'] == 'Kaspi.kz'
    assert js['companies'][0]['open'] == 3
    assert js['companies'][0]['with_salary'] == 2
    assert js['companies'][0]['top_skills'][0] == 'SQL'
    assert js['companies'][0]['sources'] == ['freehire.me', 'hh.kz']

    assert main(['companies', 'da', '--csv'], client=make_client()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0] == ['company', 'open', 'with_salary', 'top_skills', 'sources']
    assert rows[1][0] == 'Kaspi.kz' and rows[1][1] == '3'

    assert main(['companies', 'da', '--md'], client=make_client()) == 0
    md = capsys.readouterr().out
    assert '| Company | Open | With salary | Top skills | Sources |' in md
    assert '| Kaspi.kz | 3 | 2 |' in md

    assert limits == ['15'] * 4
    assert main(['companies', '--limit', '1', '--json'], client=make_client()) == 0
    assert len(json.loads(capsys.readouterr().out)['companies']) == 1 and limits[-1] == '1'
    assert main(['companies', '--limit', '51'], client=make_client()) == 2


def test_sources_breakdown_and_md_export_on_analytics(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            prof = request.url.params.get('profession')
            return httpx.Response(200, json={'Data Analyst': HIST_DA, 'Data Engineer': HIST_DE}.get(prof, HIST_MARKET))
        if p == '/market/salaries':
            prof = request.url.params['profession']
            return httpx.Response(200, json={'Data Analyst': SALARIES_DA, 'Data Engineer': SALARIES_DE}[prof])
        if p == '/market/juniors':
            return httpx.Response(200, json=JUNIORS_SAMPLE)
        return httpx.Response(404)

    def make_client() -> CareerFlowClient:
        return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))

    # `profession` includes sources breakdown.
    assert main(['profession', 'da'], client=make_client()) == 0
    prof_out = capsys.readouterr().out
    assert 'Sources: freehire.me 50 · hh.kz 28 · Himalayas 8' in prof_out

    # `compare --md` includes Sources row and Markdown syntax.
    assert main(['compare', 'da', 'de', '--md'], client=make_client()) == 0
    cmp_md = capsys.readouterr().out
    assert '| Metric | Data Analyst | Data Engineer |' in cmp_md
    assert '| Sources | freehire.me 50 · hh.kz 28 · Himalayas 8 |' in cmp_md

    # `skills --md` and `salaries --md`.
    assert main(['skills', 'da', '--md'], client=make_client()) == 0
    assert '| SQL | 58 | 67.0% |' in capsys.readouterr().out

    assert main(['salaries', 'da', '--md'], client=make_client()) == 0
    assert '| KZT / month | 625 000 | 800 000 KZT | 1 300 000 | 7 |' in capsys.readouterr().out


def test_spinner_tracker_refcounts_and_tty_guards(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    class FakeStatus:
        def start(self) -> None:
            events.append('start')

        def stop(self) -> None:
            events.append('stop')

    class FakeConsole(Console):
        def status(self, *_a: Any, **_kw: Any) -> Any:
            return FakeStatus()

    tracker = _SpinnerTracker(FakeConsole(stderr=True), 'Waiting...')
    with tracker.busy():
        with tracker.busy():
            assert events == ['start']
        assert events == ['start']
    assert events == ['start', 'stop']

    # Non-TTY or machine-readable flags disable spinner.
    monkeypatch.setattr('sys.stderr.isatty', lambda: True)
    assert _should_use_spinner(Namespace(command='market', as_json=False, as_csv=False, as_md=False)) is True
    assert _should_use_spinner(Namespace(command='market', as_json=True, as_csv=False, as_md=False)) is False
    assert _should_use_spinner(Namespace(command='vacancies', as_json=False, as_csv=False, as_md=True)) is False
    assert _should_use_spinner(Namespace(command='login', as_json=False, as_csv=False, as_md=False)) is False
    monkeypatch.setattr('sys.stderr.isatty', lambda: False)
    assert _should_use_spinner(Namespace(command='market', as_json=False, as_csv=False, as_md=False)) is False
