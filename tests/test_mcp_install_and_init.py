"""Tests for `careerflow mcp install|uninstall` and `careerflow init` quick setup wizard."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from rich.console import Console

from careerflow_cli.config import load_config
from careerflow_cli.main import main
from careerflow_cli.mcp_install import (
    build_mcp_server_entry,
    default_mcp_config_path,
    install_mcp_client,
    uninstall_mcp_client,
)
from careerflow_cli.searches import load_searches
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
    assert default_mcp_config_path('claude-code', project=True, cwd=tmp_path) == tmp_path / '.mcp.json'


def test_mcp_install_preserves_existing_servers_backups_and_uninstalls(tmp_path: Path) -> None:
    cfg_file = tmp_path / 'mcp.json'
    cfg_file.write_text(
        json.dumps({'theme': 'dark', 'mcpServers': {'other': {'command': 'npx', 'args': ['other']}}}),
        encoding='utf-8',
    )

    # Dry run does not modify file or create backup
    dry = install_mcp_client('cursor', path=cfg_file, mode='uvx', dry_run=True)
    assert dry['dry_run'] is True
    assert dry['entry'] == {'command': 'uvx', 'args': ['--from', 'careerflow-cli[mcp]', 'careerflow', 'mcp']}
    assert 'careerflow' not in json.loads(cfg_file.read_text(encoding='utf-8'))['mcpServers']

    # Real install creates backup and preserves other keys/servers
    res = install_mcp_client('cursor', path=cfg_file, mode='local', api_url='https://example.test')
    assert res['backup_path'] is not None
    assert Path(res['backup_path']).is_file()
    written = json.loads(cfg_file.read_text(encoding='utf-8'))
    assert written['theme'] == 'dark'
    assert 'other' in written['mcpServers']
    assert written['mcpServers']['careerflow'] == {
        'command': 'careerflow',
        'args': ['--api-url', 'https://example.test', 'mcp'],
    }

    # Uninstall removes only careerflow
    uninst = uninstall_mcp_client('cursor', path=cfg_file)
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
    assert main(['mcp', 'install', 'claude-code', '--path', str(target), '--mode', 'uvx', '--json']) == 0
    inst_out = json.loads(capsys.readouterr().out)
    assert inst_out['action'] == 'install'
    assert target.is_file()

    assert main(['mcp', 'uninstall', 'claude-code', '--path', str(target), '--json']) == 0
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
    answers = iter(['kz', 'en', 'remote', 'python, go', 'daily-kz', 'be', 'astana'])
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
