"""Tests for saved searches (`search save/list/rm`), `careerflow new`, `--watch`, and `--notify`."""
import json
import subprocess
from argparse import Namespace
from pathlib import Path
from typing import Any

import httpx
import pytest
from rich.console import Console

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main, run_new_searches
from careerflow_cli.notify import send_notification
from careerflow_cli.searches import load_seen, update_seen


def test_seen_ids_are_capped_at_2000(tmp_path: Path) -> None:
    seen_file = tmp_path / 'seen_vacancies.json'
    ids = [f'hh:{i}' for i in range(2500)]
    stored = update_seen('da-kz', ids, path=seen_file)
    assert len(stored) == 2000
    assert stored[0] == 'hh:500'
    assert stored[-1] == 'hh:2499'
    assert load_seen('da-kz', path=seen_file) == stored


def test_search_save_list_rm_and_new_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    last_file = tmp_path / 'last.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_file)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    vac_batch = [
        {
            'title': 'Go Developer',
            'company': 'Kaspi',
            'url': 'https://hh.kz/vacancy/1',
            'source': 'hh',
            'source_id': '1',
            'location_country': 'KZ',
            'skills': ['go', 'sql'],
        },
        {
            'title': 'Senior Go Backend',
            'company': 'Kolesa',
            'url': 'https://hh.kz/vacancy/2',
            'source': 'hh',
            'source_id': '2',
            'location_country': 'KZ',
            'skills': ['go', 'docker'],
        },
    ]
    recorded_params: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            recorded_params.append(dict(request.url.params))
            return httpx.Response(200, json={'total': len(vac_batch), 'offset': 0, 'items': list(vac_batch)})
        return httpx.Response(404)

    def make_client() -> CareerFlowClient:
        return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))

    # Save a search with server filters + fit options.
    assert main(
        ['search', 'save', 'go-kz', '-q', 'golang', '--place', 'kz', '--source', 'hh', '--salary-only', '--limit', '40'],
        client=make_client(),
    ) == 0
    assert 'Saved search go-kz' in capsys.readouterr().out

    # List saved searches (table and JSON).
    assert main(['search', 'list'], client=make_client()) == 0
    list_out = capsys.readouterr().out
    assert 'go-kz' in list_out and 'golang' in list_out
    assert main(['search', 'list', '--json'], client=make_client()) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed['go-kz']['source'] == 'hh' and listed['go-kz']['salary_only'] is True

    # First `careerflow new go-kz`: returns both items as new and records their IDs.
    assert main(['new', 'go-kz'], client=make_client()) == 0
    first_out = capsys.readouterr().out
    assert 'Go Developer' in first_out and 'Senior Go Backend' in first_out
    assert recorded_params[-1]['q'] == 'golang' and recorded_params[-1]['source'] == 'hh'
    assert recorded_params[-1]['has_salary'] == 'true'
    assert set(load_seen('go-kz', path=seen_file)) == {'hh:1', 'hh:2'}

    # Second run with unchanged results -> no new vacancies.
    assert main(['new'], client=make_client()) == 0
    assert 'No new vacancies for "go-kz"' in capsys.readouterr().out

    # Third run after a 3rd vacancy appears -> only the new one is shown and cached for `open 1`.
    vac_batch.append({
        'title': 'Staff Go Engineer',
        'company': 'Freedom',
        'url': 'https://hh.kz/vacancy/3',
        'source': 'hh',
        'source_id': '3',
        'location_country': 'KZ',
        'skills': ['go'],
    })
    assert main(['new', 'go-kz', '--json'], client=make_client()) == 0
    third_json = json.loads(capsys.readouterr().out)
    assert third_json['new_count'] == 1
    assert third_json['items'][0]['title'] == 'Staff Go Engineer'

    # Remove saved search cleans up search and seen history.
    assert main(['search', 'rm', 'go-kz'], client=make_client()) == 0
    assert 'Removed search go-kz' in capsys.readouterr().out
    assert main(['search', 'rm', 'go-kz'], client=make_client()) == 2


async def test_new_watch_enforces_min_60s_and_notifies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    last_file = tmp_path / 'last.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_file)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_file)

    from careerflow_cli.searches import save_search

    save_search('da', {'profession': 'Data Analyst', 'place': 'country', 'limit': 20}, path=searches_file)
    update_seen('da', ['hh:10'], path=seen_file)

    poll_num = 0
    slept: list[float] = []
    notifications: list[tuple[str, str]] = []

    monkeypatch.setattr(
        'careerflow_cli.main.send_notification',
        lambda title, body: (notifications.append((title, body)) or True),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal poll_num
        poll_num += 1
        items = [
            {'title': 'Old DA', 'company': 'A', 'url': 'https://hh.kz/10', 'source': 'hh', 'source_id': '10', 'location_country': 'KZ'}
        ]
        if poll_num >= 2:
            items.append(
                {'title': 'Fresh DA', 'company': 'B', 'url': 'https://hh.kz/11', 'source': 'hh', 'source_id': '11', 'location_country': 'KZ'}
            )
        return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    try:
        args = Namespace(name='da', urls=False, as_csv=False, as_json=False, watch=15, notify=True)
        console = Console(no_color=True, record=True)
        rc = await run_new_searches(
            args,
            console,
            client,
            UserConfig(lang='en'),
            'en',
            poll_sleep=fake_sleep,
            max_watch_cycles=1,
        )
    finally:
        await client.aclose()

    assert rc == 0
    assert slept == [60]  # clamped from 15s to minimum 60s
    assert len(notifications) == 1
    assert '1 new (da)' in notifications[0][0]
    assert 'Fresh DA' in notifications[0][1]


@pytest.mark.parametrize(
    ('plat', 'exe_name', 'expected_token'),
    [
        ('win32', 'powershell.exe', 'ToastNotificationManager'),
        ('darwin', 'osascript', 'display notification'),
        ('linux', 'notify-send', '--app-name=CareerFlow'),
    ],
)
def test_os_notifications_dispatch_and_fail_silently(
    monkeypatch: pytest.MonkeyPatch, plat: str, exe_name: str, expected_token: str
) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr('careerflow_cli.notify.shutil.which', lambda name: f'/bin/{exe_name}' if name == exe_name else None)
    monkeypatch.setattr('careerflow_cli.notify.subprocess.run', fake_run)
    assert send_notification('CareerFlow', '2 new jobs', platform=plat) is True
    assert calls and expected_token in ' '.join(calls[-1])

    # Missing executable -> silently returns False.
    monkeypatch.setattr('careerflow_cli.notify.shutil.which', lambda _name: None)
    assert send_notification('CareerFlow', '2 new jobs', platform=plat) is False

    # Subprocess error -> silently returns False.
    monkeypatch.setattr('careerflow_cli.notify.shutil.which', lambda _name: f'/bin/{exe_name}')

    def broken(*_a: Any, **_kw: Any) -> Any:
        raise OSError('no display')

    monkeypatch.setattr('careerflow_cli.notify.subprocess.run', broken)
    assert send_notification('CareerFlow', '2 new jobs', platform=plat) is False
