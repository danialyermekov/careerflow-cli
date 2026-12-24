"""Tests for PyPI update checking, caching, opt-out, CLI stderr, and TUI footer banner."""
from pathlib import Path

import httpx
import pytest
from textual.widgets import Static

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.update_check import (
    CHECK_INTERVAL,
    check_for_update,
    format_update_notice,
    is_newer,
    update_check_disabled,
)

MARKET_HISTORY = {
    'updated': '2026-12-17',
    'snapshot': {'open': 100, 'country': 40, 'remote': 60, 'sources': {'hh': 40}},
    'series': [{'day': '2026-12-17', 'open': 100}],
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


def test_version_comparison() -> None:
    assert is_newer('0.1.2', '0.1.1') is True
    assert is_newer('0.2', '0.1.9') is True
    assert is_newer('1.0.0', '0.9.9') is True
    assert is_newer('0.1.1', '0.1.1') is False
    assert is_newer('0.1.0', '0.1.1') is False
    assert is_newer('0.2.0rc1', '0.1.1') is False
    assert is_newer('', '0.1.1') is False


async def test_check_for_update_caches_for_24h_and_silently_ignores_errors(tmp_path: Path) -> None:
    cache_file = tmp_path / 'update_check.json'
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={'info': {'version': '0.2.0'}})

    transport = httpx.MockTransport(handler)
    # First check hits PyPI and writes cache.
    assert await check_for_update(
        current_version='0.1.1', cache_file=cache_file, now=1000.0, transport=transport, force=True
    ) == '0.2.0'
    assert calls == 1
    assert cache_file.is_file()

    # Second check within 24h uses cache without HTTP.
    assert await check_for_update(
        current_version='0.1.1', cache_file=cache_file, now=1000.0 + CHECK_INTERVAL - 10, transport=transport, force=True
    ) == '0.2.0'
    assert calls == 1

    # Already on latest -> returns None from cache.
    assert await check_for_update(
        current_version='0.2.0', cache_file=cache_file, now=1000.0 + 100, transport=transport, force=True
    ) is None
    assert calls == 1

    # After 24h -> refreshes from PyPI.
    assert await check_for_update(
        current_version='0.1.1', cache_file=cache_file, now=1000.0 + CHECK_INTERVAL + 1, transport=transport, force=True
    ) == '0.2.0'
    assert calls == 2

    # Errors (network, timeout, HTTP 500, invalid JSON) are silently ignored.
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout('timed out', request=request)

    assert await check_for_update(
        current_version='0.1.1',
        cache_file=tmp_path / 'err1.json',
        now=1000.0,
        transport=httpx.MockTransport(timeout_handler),
        force=True,
    ) is None

    def server_error(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text='broken')

    assert await check_for_update(
        current_version='0.1.1',
        cache_file=tmp_path / 'err2.json',
        now=1000.0,
        transport=httpx.MockTransport(server_error),
        force=True,
    ) is None


def test_update_check_disabled_by_env_and_non_tty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('CAREERFLOW_NO_UPDATE_CHECK', raising=False)
    monkeypatch.setattr('careerflow_cli.update_check.is_interactive_tty', lambda: True)
    assert update_check_disabled() is False

    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    assert update_check_disabled() is True

    monkeypatch.delenv('CAREERFLOW_NO_UPDATE_CHECK', raising=False)
    monkeypatch.setattr('careerflow_cli.update_check.is_interactive_tty', lambda: False)
    assert update_check_disabled() is True


def test_cli_prints_one_line_to_stderr_when_tty_and_respects_opt_out(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv('CAREERFLOW_NO_UPDATE_CHECK', raising=False)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))
    monkeypatch.setattr('careerflow_cli.update_check.is_interactive_tty', lambda: True)

    async def fake_check() -> str | None:
        return '0.2.0'

    monkeypatch.setattr('careerflow_cli.main.check_for_update', fake_check)

    client = CareerFlowClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={})), retries=0)
    assert main(['learn'], client=client) == 0
    captured = capsys.readouterr()
    assert '/learn' in captured.out
    assert captured.err.strip() == format_update_notice('0.2.0', lang='ru')
    assert len(captured.err.splitlines()) == 1

    # Disabled via CAREERFLOW_NO_UPDATE_CHECK=1 -> empty stderr.
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    client2 = CareerFlowClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={})), retries=0)
    assert main(['learn'], client=client2) == 0
    assert capsys.readouterr().err == ''


async def test_tui_shows_update_banner_in_footer_and_switches_lang(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv('CAREERFLOW_NO_UPDATE_CHECK', raising=False)
    for module in ('app', 'tui_match'):
        monkeypatch.setattr(f'careerflow_cli.{module}.save_config', lambda _cfg: tmp_path / 'config.toml')
    monkeypatch.setattr('careerflow_cli.update_check.is_interactive_tty', lambda: True)

    async def fake_check() -> str | None:
        return '0.2.0'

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
        banner = app.query_one('#update-banner', Static)
        assert '-hidden' not in banner.classes
        assert '0.2.0' in str(banner.render())
        assert banner.region.height == 1
        assert banner.region.y >= 30

        await pilot.press('l')
        await pilot.pause(0.15)
        assert 'Доступна новая версия' in str(banner.render())
    await client.aclose()
