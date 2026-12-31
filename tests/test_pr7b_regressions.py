"""Regression tests for PR 7b CLI bug fixes (C10, C09, C04, C08, C05, C11, minor crashes)."""
import json
import os
import stat
from pathlib import Path
from typing import Any

import httpx
import pytest
from rich.console import Console

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.auth_store import save_token
from careerflow_cli.config import UserConfig
from careerflow_cli.fit import apply_fit_and_filter, compute_fit
from careerflow_cli.main import main
from careerflow_cli.me import compute_salary_medians
from careerflow_cli.report import _fetch_single_report
from careerflow_cli.seen_store import mark_seen
from careerflow_cli.setup_wizard import run_init_wizard


def _mock_client(handler: Any, *, token: str | None = 'tok') -> CareerFlowClient:
    transport = httpx.MockTransport(handler)
    return CareerFlowClient(
        base_url='https://api.example.test',
        token=token,
        transport=transport,
        retries=0,
        use_disk_cache=False,
    )


def test_c10_skill_aliases_and_server_match_fields() -> None:
    fit = compute_fit(['angular.js', 'ms sql server', 'c#'], ['angular', 'mssql', '.net'])
    assert fit.matched == 3
    assert fit.total == 3
    assert fit.missing == ()

    # apply_fit_and_filter should respect server-provided matched_skills / missing_skills
    items = [
        {
            'title': 'Role',
            'skills': ['weird_raw_skill'],
            'matched_skills': ['python', 'sql'],
            'missing_skills': ['docker'],
        }
    ]
    paired = apply_fit_and_filter(items, ['python'])
    assert paired[0][1].matched == 2
    assert paired[0][1].total == 3
    assert paired[0][1].missing == ('docker',)


@pytest.mark.asyncio
async def test_c09_report_caps_market_history_days_to_30() -> None:
    seen_days: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            days = request.url.params.get('days')
            seen_days.append(days)
            if days and int(days) > 30:
                return httpx.Response(422, json={'detail': 'days must be <= 30'})
            return httpx.Response(200, json={'snapshot': {'open': 10, 'country': 8, 'remote': 2}, 'series': []})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 10, 'items': [], 'sources': []})
        return httpx.Response(404)

    async with _mock_client(handler, token=None) as client:
        out = await _fetch_single_report(
            client,
            canonical=None,
            eff_country='KZ',
            place=None,
            level=None,
            days=90,
            lang='en',
            juniors_raw=None,
        )
    assert seen_days == ['30']
    assert out['open'] == 10


def test_c04_hide_applied_warns_on_applications_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda *a, **kw: 'tok')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/applications':
            return httpx.Response(500, json={'detail': 'boom'})
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={
                    'total': 1,
                    'items': [{'title': 'Backend Dev', 'company': 'Acme', 'url': 'https://hh.kz/vacancy/1', 'skills': []}],
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(
        'careerflow_cli.main.CareerFlowClient',
        lambda **kw: _mock_client(handler, token='tok'),
    )
    rc = main(['vacancies', '--hide-applied', '--json'])
    captured = capsys.readouterr()
    assert rc == 0
    assert json.loads(captured.out)['items'][0]['title'] == 'Backend Dev'
    assert captured.err.strip() != ''


def test_c08_new_watch_survives_transient_503(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda *a, **kw: None)
    monkeypatch.setattr('careerflow_cli.main.load_searches', lambda: {'be': {'country': 'KZ', 'profession': 'Backend Developer'}})
    monkeypatch.setattr('careerflow_cli.seen_store.seen_store_path', lambda: tmp_path / 'seen.json')

    calls = {'vac': 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            calls['vac'] += 1
            if calls['vac'] == 2:
                return httpx.Response(503, json={'detail': 'Service Unavailable'})
            return httpx.Response(200, json={'total': 0, 'items': []})
        return httpx.Response(404)

    async def no_sleep(_sec: float) -> None:
        return None

    from careerflow_cli.main import run_new_searches
    import argparse
    import asyncio

    args = argparse.Namespace(
        name='be',
        limit=20,
        mark_seen=False,
        dry_run=False,
        watch=60,
        as_json=False,
        as_csv=False,
        as_md=False,
        output=None,
        notify=False,
        skills=None,
    )

    async def run() -> int:
        async with _mock_client(handler, token=None) as client:
            return await run_new_searches(
                args,
                Console(no_color=True),
                client,
                UserConfig(lang='en'),
                'en',
                poll_sleep=no_sleep,
                max_watch_cycles=2,
            )

    rc = asyncio.run(run())
    captured = capsys.readouterr()
    assert rc == 0
    assert calls['vac'] == 3
    assert captured.err.strip() != ''


def test_c05_apply_updates_existing_when_status_or_note_given(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda *a, **kw: 'tok')

    patch_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/applications/import':
            return httpx.Response(
                200,
                json={
                    'source': 'hh',
                    'source_id': '123',
                    'title': 'Python Dev',
                    'company': 'Acme',
                    'url': 'https://hh.kz/vacancy/123',
                },
            )
        if request.method == 'POST' and request.url.path == '/applications':
            return httpx.Response(
                200,
                json={
                    'id': 'app-1',
                    'title': 'Python Dev',
                    'company': 'Acme',
                    'url': 'https://hh.kz/vacancy/123',
                    'status': 'applied',
                    'note': '',
                },
            )
        if request.method == 'PATCH' and request.url.path == '/applications/app-1':
            body = json.loads(request.content.decode())
            patch_payloads.append(body)
            return httpx.Response(
                200,
                json={
                    'id': 'app-1',
                    'title': 'Python Dev',
                    'company': 'Acme',
                    'url': 'https://hh.kz/vacancy/123',
                    'status': body.get('status', 'applied'),
                    'note': body.get('note', ''),
                },
            )
        return httpx.Response(404)

    monkeypatch.setattr(
        'careerflow_cli.main.CareerFlowClient',
        lambda **kw: _mock_client(handler, token='tok'),
    )
    rc = main(['apply', 'https://hh.kz/vacancy/123', '--status', 'interview', '--note', 'HR call', '--json'])
    captured = capsys.readouterr()
    assert rc == 0
    assert patch_payloads == [{'status': 'interview', 'note': 'HR call'}]
    data = json.loads(captured.out)
    assert data['application']['status'] == 'interview'
    assert data['application']['note'] == 'HR call'


def test_c11_compute_salary_medians_excludes_hourly_by_default() -> None:
    items = [
        {'salary_min': 500000, 'salary_max': 500000, 'salary_currency': 'KZT', 'salary_period': 'month'},
        {'salary_min': 10000, 'salary_max': 10000, 'salary_currency': 'KZT', 'salary_period': 'hour'},
    ]
    meds = compute_salary_medians(items)
    assert meds == [{'currency': 'KZT', 'median': 500000, 'count': 1}]


def test_minor_seen_list_escapes_rich_markup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.seen_store.seen_store_path', lambda: tmp_path / 'seen.json')
    mark_seen(['https://example.com/[/b]'], bucket='demo')
    rc = main(['seen', 'list', '--bucket', 'demo'])
    captured = capsys.readouterr()
    assert rc == 0
    assert '[/b]' in captured.out


def test_minor_init_keyboard_interrupt_exits_130() -> None:
    def boom(_prompt: str) -> str:
        raise KeyboardInterrupt

    rc = run_init_wizard(
        console=Console(no_color=True, record=True),
        cfg=UserConfig(lang='en'),
        input_fn=boom,
    )
    assert rc == 130


def test_minor_roadmap_and_config_sync_json_errors_stay_valid_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda *a, **kw: 'tok')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/recommendation/history':
            return httpx.Response(200, json={'items': []})
        return httpx.Response(404)

    monkeypatch.setattr(
        'careerflow_cli.main.CareerFlowClient',
        lambda **kw: _mock_client(handler, token='tok'),
    )

    rc_roadmap = main(['roadmap', '--json'])
    out_roadmap = capsys.readouterr().out
    assert rc_roadmap == 1
    assert json.loads(out_roadmap)['error']

    rc_sync = main(['config', '--sync-skills', '--json'])
    out_sync = capsys.readouterr().out
    assert rc_sync == 1
    assert json.loads(out_sync)['error']


def test_minor_auth_store_backs_up_corrupt_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import sys

    creds = tmp_path / 'credentials.json'
    corrupt_text = '{"https://other.example": "tok_other"'
    creds.write_text(corrupt_text, encoding='utf8')
    os.chmod(creds, 0o600)

    class FailingKeyring:
        @staticmethod
        def set_password(*_a: Any, **_kw: Any) -> None:
            raise RuntimeError('no keyring')

    monkeypatch.setitem(sys.modules, 'keyring', FailingKeyring)
    storage = save_token('tok_new', 'https://api.example.test', fallback_path=creds)
    assert storage == 'file'
    backups = list(tmp_path.glob('credentials.json.corrupt*'))
    assert len(backups) == 1
    assert backups[0].read_text(encoding='utf8') == corrupt_text
    if sys.platform != 'win32':
        assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600
    saved = json.loads(creds.read_text(encoding='utf8'))
    assert saved == {'https://api.example.test': 'tok_new'}
