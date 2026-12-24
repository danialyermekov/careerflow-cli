"""Tests for install-method detection, skipped versions, Codex-style startup prompt, TUI `U`, and `careerflow update`."""
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from rich.console import Console

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.update_check import check_for_update, get_skipped_version, skip_version
from careerflow_cli.updater import (
    InstallMethod,
    detect_install_method,
    prompt_startup_update,
    relaunch_careerflow,
    run_update_command,
    run_upgrade,
)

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


def test_detect_install_method_covers_all_installers(tmp_path: Path) -> None:
    uv = detect_install_method(
        r'C:\Users\danial\AppData\Roaming\uv\tools\careerflow-cli\Scripts\python.exe',
        which=lambda name: f'/bin/{name}',
        is_editable=False,
    )
    assert uv.kind == 'uv'
    assert uv.command == ('/bin/uv', 'tool', 'upgrade', 'careerflow-cli')
    assert uv.display == 'uv tool upgrade careerflow-cli'

    uv_scoop_versions = detect_install_method(
        r'C:\Users\kuday\scoop\persist\uv\tools\versions\careerflow-cli\Scripts\python.exe',
        which=lambda name: r'C:\scoop\shims\uv.exe',
        is_editable=False,
    )
    assert uv_scoop_versions.kind == 'uv'
    assert uv_scoop_versions.command == (r'C:\scoop\shims\uv.exe', 'tool', 'upgrade', 'careerflow-cli')

    custom_venv = tmp_path / 'custom-tools' / 'cf'
    (custom_venv / 'bin').mkdir(parents=True)
    (custom_venv / 'uv-receipt.toml').write_text('[tool]\n', encoding='utf-8')
    uv_receipt = detect_install_method(
        str(custom_venv / 'bin' / 'python'),
        which=lambda name: f'/bin/{name}',
        is_editable=False,
    )
    assert uv_receipt.kind == 'uv'
    assert uv_receipt.display == 'uv tool upgrade careerflow-cli'

    scoop = detect_install_method(
        r'C:\Users\danial\scoop\apps\careerflow\current\venv\Scripts\python.exe',
        which=lambda name: r'C:\scoop\shims\scoop.cmd',
        is_editable=False,
    )
    assert scoop.kind == 'scoop'
    assert scoop.command == (r'C:\scoop\shims\scoop.cmd', 'update', 'careerflow')
    assert scoop.display == 'scoop update careerflow'

    pipx = detect_install_method(
        '/home/user/.local/pipx/venvs/careerflow-cli/bin/python',
        which=lambda name: f'/usr/bin/{name}',
        is_editable=False,
    )
    assert pipx.kind == 'pipx'
    assert pipx.command == ('/usr/bin/pipx', 'upgrade', 'careerflow-cli')

    editable = detect_install_method('/repo/.venv/bin/python', is_editable=True)
    assert editable.kind == 'editable'
    assert editable.command == ()

    pip = detect_install_method('/opt/venv/bin/python', is_editable=False)
    assert pip.kind == 'pip'
    assert pip.command == ('/opt/venv/bin/python', '-m', 'pip', 'install', '--upgrade', 'careerflow-cli')


async def test_skip_version_suppresses_same_version_but_notifies_next(tmp_path: Path) -> None:
    cache_file = tmp_path / 'update_check.json'
    version = '0.4.2'

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={'info': {'version': version}})

    transport = httpx.MockTransport(handler)
    assert await check_for_update(
        current_version='0.4.1', cache_file=cache_file, now=1000.0, transport=transport, force=True, respect_skipped=True
    ) == '0.4.2'

    skip_version('0.4.2', cache_file=cache_file)
    assert get_skipped_version(cache_file) == '0.4.2'

    # Same version is suppressed when respect_skipped=True.
    assert await check_for_update(
        current_version='0.4.1', cache_file=cache_file, now=1100.0, transport=transport, force=True, respect_skipped=True
    ) is None

    # Next release (0.4.3) breaks through skip_version='0.4.2'.
    version = '0.4.3'
    assert await check_for_update(
        current_version='0.4.1',
        cache_file=cache_file,
        now=1000.0 + 90000.0,
        transport=transport,
        force=True,
        respect_skipped=True,
    ) == '0.4.3'


def test_prompt_startup_update_choices_and_skip_persistence(tmp_path: Path) -> None:
    cache_file = tmp_path / 'update_check.json'
    method = InstallMethod('uv', ('uv', 'tool', 'upgrade', 'careerflow-cli'), 'uv tool upgrade careerflow-cli')

    con1 = Console(record=True, no_color=True)
    assert prompt_startup_update(
        '0.4.2', current='0.4.1', console=con1, lang='ru', method=method, input_fn=lambda _p: '', cache_file=cache_file
    ) == 'update'
    out1 = con1.export_text()
    assert '0.4.1 → 0.4.2' in out1
    assert 'Обновить сейчас' in out1

    con2 = Console(record=True, no_color=True)
    assert prompt_startup_update(
        '0.4.2', current='0.4.1', console=con2, lang='en', method=method, input_fn=lambda _p: '2', cache_file=cache_file
    ) == 'skip_once'
    assert get_skipped_version(cache_file) is None

    con3 = Console(record=True, no_color=True)
    assert prompt_startup_update(
        '0.4.2', current='0.4.1', console=con3, lang='en', method=method, input_fn=lambda _p: '3', cache_file=cache_file
    ) == 'skip_version'
    assert get_skipped_version(cache_file) == '0.4.2'

    def raise_eof(_p: str) -> str:
        raise EOFError

    assert prompt_startup_update(
        '0.4.2', current='0.4.1', console=Console(record=True, no_color=True), lang='en', method=method, input_fn=raise_eof
    ) == 'skip_once'


def test_run_upgrade_success_failure_and_editable(tmp_path: Path) -> None:
    cache_file = tmp_path / 'update_check.json'
    cache_file.write_text('{"checked_at": 1000, "latest": "0.4.2"}', encoding='utf8')
    method = InstallMethod('uv', ('uv', 'tool', 'upgrade', 'careerflow-cli'), 'uv tool upgrade careerflow-cli')

    called: list[list[str]] = []

    def ok_runner(cmd: list[str], **_kwargs: object) -> SimpleNamespace:
        called.append(cmd)
        return SimpleNamespace(returncode=0)

    con = Console(record=True, no_color=True)
    assert run_upgrade(method, latest='0.4.2', console=con, lang='en', runner=ok_runner, cache_file=cache_file) == 0
    assert called == [['uv', 'tool', 'upgrade', 'careerflow-cli']]
    assert not cache_file.exists()
    assert '0.4.2' in con.export_text()

    con_fail = Console(record=True, no_color=True)
    assert run_upgrade(
        method,
        latest='0.4.2',
        console=con_fail,
        lang='ru',
        runner=lambda _cmd, **_kw: SimpleNamespace(returncode=5),
        cache_file=cache_file,
    ) == 5
    assert 'uv tool upgrade careerflow-cli' in con_fail.export_text()

    def missing_runner(_cmd: list[str], **_kw: object) -> SimpleNamespace:
        raise FileNotFoundError

    con_missing = Console(record=True, no_color=True)
    assert run_upgrade(method, console=con_missing, lang='en', runner=missing_runner) == 1
    assert 'not found' in con_missing.export_text().lower()

    con_edit = Console(record=True, no_color=True)
    assert run_upgrade(InstallMethod('editable', (), 'git pull'), console=con_edit, lang='en') == 0
    assert 'git pull' in con_edit.export_text()


def test_relaunch_careerflow_windows_vs_posix() -> None:
    ran: list[list[str]] = []
    rc = relaunch_careerflow(
        ['--lang', 'ru'],
        which=lambda _n: r'C:\bin\careerflow.exe',
        runner=lambda cmd, **_kw: (ran.append(cmd), SimpleNamespace(returncode=0))[1],
        platform_name='nt',
    )
    assert rc == 0
    assert ran == [[r'C:\bin\careerflow.exe', '--lang', 'ru']]

    execd: list[tuple[str, list[str]]] = []
    rc2 = relaunch_careerflow(
        ['--no-splash'],
        which=lambda _n: '/usr/local/bin/careerflow',
        execv_fn=lambda path, args: execd.append((path, args)),
        platform_name='posix',
    )
    assert rc2 == 0
    assert execd == [('/usr/local/bin/careerflow', ['/usr/local/bin/careerflow', '--no-splash'])]


async def test_run_update_command_check_json_and_yes(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    method = InstallMethod('uv', ('uv', 'tool', 'upgrade', 'careerflow-cli'), 'uv tool upgrade careerflow-cli')
    transport = httpx.MockTransport(lambda _r: httpx.Response(200, json={'info': {'version': '0.5.0'}}))

    rc = await run_update_command(
        check_only=True,
        as_json=True,
        console=Console(no_color=True),
        current_version='0.4.1',
        method=method,
        transport=transport,
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload == {
        'current': '0.4.1',
        'latest': '0.5.0',
        'update_available': True,
        'method': 'uv',
        'command': 'uv tool upgrade careerflow-cli',
    }

    ran: list[list[str]] = []
    con = Console(record=True, no_color=True)
    rc2 = await run_update_command(
        assume_yes=True,
        console=con,
        lang='en',
        current_version='0.4.1',
        method=method,
        transport=transport,
        cache_file=tmp_path / 'cache.json',
        runner=lambda cmd, **_kw: (ran.append(cmd), SimpleNamespace(returncode=0))[1],
    )
    assert rc2 == 0
    assert ran == [['uv', 'tool', 'upgrade', 'careerflow-cli']]

    # Already on latest
    con_latest = Console(record=True, no_color=True)
    rc3 = await run_update_command(
        console=con_latest,
        lang='ru',
        current_version='0.5.0',
        method=method,
        transport=transport,
    )
    assert rc3 == 0
    assert '0.5.0' in con_latest.export_text()


async def test_tui_press_U_exits_with_update_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('CAREERFLOW_NO_UPDATE_CHECK', raising=False)
    monkeypatch.setattr('careerflow_cli.update_check.is_interactive_tty', lambda: True)

    async def fake_check() -> str | None:
        return '0.9.0'

    monkeypatch.setattr('careerflow_cli.app.check_for_update', fake_check)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json=MARKET_HISTORY)
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json=JUNIORS_DATA)
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.25)
        await pilot.press('U')
        await pilot.pause(0.1)
    assert app.return_value == ('update', '0.9.0')
    await client.aclose()


def test_main_startup_prompt_triggers_upgrade_and_relaunch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('CAREERFLOW_NO_UPDATE_CHECK', raising=False)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.update_check_disabled', lambda: False)

    async def fake_check(**_kwargs: object) -> str | None:
        return '0.9.0'

    monkeypatch.setattr('careerflow_cli.main.check_for_update', fake_check)
    method = InstallMethod('uv', ('uv', 'tool', 'upgrade', 'careerflow-cli'), 'uv tool upgrade careerflow-cli')
    monkeypatch.setattr('careerflow_cli.main.detect_install_method', lambda: method)
    monkeypatch.setattr('careerflow_cli.main.prompt_startup_update', lambda *_a, **_kw: 'update')
    monkeypatch.setattr('careerflow_cli.main._in_terminal', lambda: True)

    events: list[str] = []
    monkeypatch.setattr('careerflow_cli.main.run_upgrade', lambda *_a, **_kw: (events.append('upgrade'), 0)[1])
    monkeypatch.setattr(
        'careerflow_cli.main.relaunch_careerflow',
        lambda argv, **_kw: (events.append(f'relaunch:{argv}'), 0)[1],
    )

    assert main(['--lang', 'ru', '--no-splash']) == 0
    assert events == ['upgrade', "relaunch:['--lang', 'ru', '--no-splash']"]
