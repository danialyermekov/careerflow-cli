"""Tests for `careerflow mcp install|uninstall` and `careerflow init` quick setup wizard."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console

from careerflow_cli.config import config_path, load_config
from careerflow_cli.main import main
from careerflow_cli.mcp_install import (
    build_mcp_server_entry,
    default_mcp_config_path,
    install_mcp_client,
    uninstall_mcp_client,
)
from careerflow_cli.searches import load_searches, save_search
from careerflow_cli.setup_wizard import run_init_wizard


def test_default_mcp_config_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('APPDATA', str(tmp_path / 'AppData'))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))

    win_path = default_mcp_config_path('claude-desktop', platform='win32')
    assert win_path == tmp_path / 'AppData' / 'Claude' / 'claude_desktop_config.json'

    mac_path = default_mcp_config_path('claude-desktop', platform='darwin')
    assert mac_path.name == 'claude_desktop_config.json'
    assert 'Application Support' in str(mac_path)

    lin_path = default_mcp_config_path('claude-desktop', platform='linux')
    assert lin_path == tmp_path / 'xdg' / 'Claude' / 'claude_desktop_config.json'

    assert default_mcp_config_path('cursor', project=True, cwd=tmp_path) == tmp_path / '.cursor' / 'mcp.json'
    with pytest.raises(ValueError, match='claude mcp add'):
        default_mcp_config_path('claude-code')


def test_claude_code_uses_claude_cli_and_prints_manual_cmd_when_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))

    ran_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        ran_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout='Added careerflow', stderr='')

    res = install_mcp_client(
        'claude-code',
        mode='uvx',
        which_fn=lambda name: '/usr/bin/claude' if name == 'claude' else None,
        run_fn=fake_run,
    )
    assert res['ok'] is True
    assert ran_cmds[0][:5] == ['/usr/bin/claude', 'mcp', 'add', '--scope', 'user']
    assert 'careerflow' in ran_cmds[0]
    assert not (tmp_path / '.claude.json').exists()

    rem = uninstall_mcp_client(
        'claude-code',
        project=True,
        which_fn=lambda name: '/usr/bin/claude' if name == 'claude' else None,
        run_fn=fake_run,
    )
    assert rem['ok'] is True
    assert ran_cmds[1] == ['/usr/bin/claude', 'mcp', 'remove', '--scope', 'project', 'careerflow']

    # When `claude` is missing from PATH: do NOT write ~/.claude.json, show manual command, return non-zero
    monkeypatch.setattr('careerflow_cli.mcp_install.shutil.which', lambda _name: None)
    rc_missing = main(['--no-color', 'mcp', 'install', 'claude-code', '--mode', 'uvx'])
    assert rc_missing == 1
    out_missing = capsys.readouterr().out
    assert 'claude mcp add' in out_missing
    assert 'careerflow-cli[mcp]' in out_missing
    assert not (tmp_path / '.claude.json').exists()


def test_codex_uses_codex_cli_and_prints_manual_cmd_and_toml_when_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.setenv('USERPROFILE', str(tmp_path))

    ran_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        ran_cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout='Added careerflow', stderr='')

    res = install_mcp_client(
        'codex',
        mode='uvx',
        which_fn=lambda name: '/usr/bin/codex' if name == 'codex' else None,
        run_fn=fake_run,
    )
    assert res['ok'] is True
    assert ran_cmds[0][:4] == ['/usr/bin/codex', 'mcp', 'add', 'careerflow']
    assert '--' in ran_cmds[0]
    assert 'careerflow-cli[mcp]' in ran_cmds[0]

    rem = uninstall_mcp_client(
        'codex',
        which_fn=lambda name: '/usr/bin/codex' if name == 'codex' else None,
        run_fn=fake_run,
    )
    assert rem['ok'] is True
    assert ran_cmds[1] == ['/usr/bin/codex', 'mcp', 'remove', 'careerflow']

    # Dry-run JSON includes command and TOML snippet
    assert main(['mcp', 'install', 'codex', '--mode', 'uvx', '--dry-run', '--json']) == 0
    dry_payload = json.loads(capsys.readouterr().out)
    assert dry_payload['client'] == 'codex'
    assert dry_payload['dry_run'] is True
    assert '[mcp_servers.careerflow]' in dry_payload['toml_snippet']

    # When `codex` is missing from PATH: exit 1, print both CLI command and config.toml snippet
    monkeypatch.setattr('careerflow_cli.mcp_install.shutil.which', lambda _name: None)
    assert main(['--no-color', 'mcp', 'install', 'codex', '--mode', 'uvx']) == 1
    out_missing = capsys.readouterr().out
    assert 'codex mcp add' in out_missing
    assert '[mcp_servers.careerflow]' in out_missing


def test_mcp_install_atomic_write_noop_unchanged_and_dated_backups(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_file = tmp_path / 'mcp.json'
    cfg_file.write_text(
        json.dumps({'theme': 'dark', 'mcpServers': {'other': {'command': 'npx', 'args': ['other']}}}),
        encoding='utf-8',
    )

    replace_calls: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def spy_replace(src: str | os.PathLike[str], dst: str | os.PathLike[str]) -> None:
        replace_calls.append((Path(src), Path(dst)))
        real_replace(src, dst)

    monkeypatch.setattr('careerflow_cli.mcp_install.os.replace', spy_replace)

    # Dry run does not modify file or create backup
    dry = install_mcp_client('cursor', path=cfg_file, mode='uvx', dry_run=True)
    assert dry['dry_run'] is True
    assert not replace_calls

    # First install uses atomic temp + os.replace and creates a dated .bak
    t1 = datetime(2026, 12, 19, 12, 0, 0, tzinfo=UTC)
    res1 = install_mcp_client('cursor', path=cfg_file, mode='local', api_url='https://example.test', now=t1)
    assert len(replace_calls) == 1
    assert replace_calls[0][1] == cfg_file
    assert replace_calls[0][0].suffix == '.tmp'
    assert res1['backup_path'] is not None
    bak1 = Path(res1['backup_path'])
    assert bak1.is_file()
    assert '20261219-120000' in bak1.name
    bak1_original = bak1.read_text(encoding='utf-8')

    # Re-running with identical entry MUST NOT touch the file or create a new backup!
    replace_calls.clear()
    res_same = install_mcp_client('cursor', path=cfg_file, mode='local', api_url='https://example.test', now=t1)
    assert res_same['unchanged'] is True
    assert res_same['backup_path'] is None
    assert not replace_calls

    # Second distinct edit even at the SAME timestamp MUST NOT overwrite bak1!
    res2 = install_mcp_client('cursor', path=cfg_file, mode='uvx', now=t1)
    assert res2['backup_path'] is not None
    bak2 = Path(res2['backup_path'])
    assert bak2 != bak1
    assert bak2.is_file()
    assert bak1.read_text(encoding='utf-8') == bak1_original

    # Uninstall removes only careerflow and keeps other servers
    uninst = uninstall_mcp_client('cursor', path=cfg_file, now=t1)
    assert uninst['removed'] is True
    after = json.loads(cfg_file.read_text(encoding='utf-8'))
    assert 'careerflow' not in after['mcpServers']
    assert 'other' in after['mcpServers']


def test_mcp_install_rejects_corrupt_json(tmp_path: Path) -> None:
    bad = tmp_path / 'bad.json'
    bad.write_text('{broken json', encoding='utf-8')
    with pytest.raises(ValueError, match='not valid JSON'):
        install_mcp_client('cursor', path=bad, mode='uvx')
    assert bad.read_text(encoding='utf-8') == '{broken json'
    assert build_mcp_server_entry(mode='uvx')['command'] == 'uvx'


def test_cli_mcp_install_and_init_flags_and_interactive(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    target = tmp_path / 'client.json'
    assert main(['mcp', 'install', 'cursor', '--path', str(target), '--mode', 'uvx', '--json']) == 0
    inst_out = json.loads(capsys.readouterr().out)
    assert inst_out['action'] == 'install'
    assert target.is_file()

    assert main(['mcp', 'uninstall', 'cursor', '--path', str(target), '--json']) == 0
    uninst_out = json.loads(capsys.readouterr().out)
    assert uninst_out['removed'] is True

    # Flag-driven `careerflow init`
    rc = main([
        'init',
        '--country', 'ru',
        '--lang', 'ru',
        '--place', 'country',
        '--skills', 'python, sql, docker',
        '--search-name', 'moscow-ds',
        '--profession', 'ds', 'ml',
        '--city', 'moscow',
        '--json',
    ])
    assert rc == 0
    init_out = json.loads(capsys.readouterr().out)
    assert init_out['country'] == 'RU'
    assert init_out['lang'] == 'ru'
    assert init_out['skills'] == ['python', 'sql', 'docker']
    assert init_out['saved_search']['name'] == 'moscow-ds'
    assert load_config().country == 'ru'
    assert 'moscow-ds' in load_searches()

    # Interactive wizard with scripted inputs
    # The language is asked first, a mistake is asked again, and a name of two words stays one name.
    answers = iter(['en', 'xx', 'kz', 'remote', 'python, go', 'daily-kz', 'nonsense', 'backend developer, ds', 'astana'])
    rc2 = run_init_wizard(
        console=Console(no_color=True),
        input_fn=lambda _prompt: next(answers),
    )
    assert rc2 == 0
    cfg = load_config()
    assert cfg.country == 'kz'
    assert cfg.default_place == 'remote'
    assert cfg.skills == ['python', 'go']
    searches = load_searches()
    assert 'daily-kz' in searches
    assert searches['daily-kz']['city'] == 'astana'
    assert searches['daily-kz']['profession'] == ['Backend Developer', 'Data Scientist']


def test_init_keeps_a_search_of_that_name_and_asks_again_for_a_wrong_city_or_place(capsys: pytest.CaptureFixture[str]) -> None:
    save_search('daily', {'profession': 'Data Analyst', 'city': 'almaty'})
    # "kz" is a place of the other market; Moscow is fine for Russia, "moskow" and Almaty are not.
    answers = iter(['en', 'ru', 'kz', 'country', 'python', 'daily', 'daily-ru', 'da', 'moskow', 'almaty', 'moskva'])
    assert run_init_wizard(console=Console(no_color=True), input_fn=lambda _prompt: next(answers)) == 0
    searches = load_searches()
    assert searches['daily']['city'] == 'almaty' and searches['daily-ru']['city'] == 'moscow'
    assert run_init_wizard(console=Console(no_color=True), search_name='daily', city='astana') == 0
    assert 'Replaced search: daily' in capsys.readouterr().out
    assert run_init_wizard(console=Console(no_color=True), search_name='daily', as_json=True) == 0
    assert json.loads(capsys.readouterr().out)['replaced'] is True


def test_init_changes_nothing_when_one_of_its_options_is_wrong(capsys: pytest.CaptureFixture[str]) -> None:
    assert run_init_wizard(console=Console(no_color=True), search_name='bad/name', skills='go') == 2
    assert run_init_wizard(console=Console(no_color=True), profession=['zzzz'], skills='go') == 2
    assert 'Unknown profession: zzzz' in capsys.readouterr().err
    assert not config_path().exists()


def test_init_without_input_saves_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    def no_input(_prompt: str) -> str:
        raise EOFError

    assert run_init_wizard(console=Console(no_color=True), default_lang='ru', input_fn=no_input) == 2
    shown = capsys.readouterr()
    assert 'Быстрая настройка' in shown.out and 'ничего не сохранено' in shown.err
    assert not config_path().exists()


def test_mcp_install_reads_a_config_saved_with_a_bom(tmp_path: Path) -> None:
    """Notepad on Windows writes one."""
    config = tmp_path / 'mcp.json'
    config.write_bytes(b'\xef\xbb\xbf{"mcpServers": {"other": {"command": "echo"}}}\n')

    install_mcp_client('cursor', path=config, mode='uvx')
    servers = json.loads(config.read_text(encoding='utf-8'))['mcpServers']
    assert 'other' in servers and 'careerflow' in servers


@pytest.mark.skipif(sys.platform == 'win32', reason='symlinks need rights on Windows, and files have no such mode there')
def test_mcp_install_keeps_the_symlink_and_the_file_mode(tmp_path: Path) -> None:
    real = tmp_path / 'real_mcp.json'
    real.write_text('{"mcpServers": {}}', encoding='utf-8')
    real.chmod(0o600)
    link = tmp_path / 'mcp.json'
    link.symlink_to(real)

    install_mcp_client('cursor', path=link, mode='uvx')
    assert link.is_symlink()
    assert stat.S_IMODE(real.stat().st_mode) == 0o600
    assert 'careerflow' in json.loads(real.read_text(encoding='utf-8'))['mcpServers']
