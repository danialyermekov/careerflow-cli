"""Safe one-command MCP client installer (`careerflow mcp install|uninstall`)."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from rich.console import Console

from careerflow_cli.charts import GREEN, TEXT_MUTED

MCP_CLIENTS = ('claude-desktop', 'cursor', 'claude-code')
MCP_MODES = ('auto', 'uvx', 'local')
SERVER_KEY = 'careerflow'


def default_mcp_config_path(
    client: str,
    *,
    project: bool = False,
    cwd: Path | None = None,
    platform: str | None = None,
) -> Path:
    """Resolve the default MCP JSON config file path for a supported AI client."""
    plat = platform or sys.platform
    root = cwd or Path.cwd()
    if client == 'claude-desktop':
        if plat == 'win32':
            appdata = os.environ.get('APPDATA')
            base = Path(appdata) if appdata else Path.home() / 'AppData' / 'Roaming'
            return base / 'Claude' / 'claude_desktop_config.json'
        if plat == 'darwin':
            return Path.home() / 'Library' / 'Application Support' / 'Claude' / 'claude_desktop_config.json'
        xdg = os.environ.get('XDG_CONFIG_HOME')
        base = Path(xdg) if xdg else Path.home() / '.config'
        return base / 'Claude' / 'claude_desktop_config.json'
    if client == 'cursor':
        return (root / '.cursor' / 'mcp.json') if project else (Path.home() / '.cursor' / 'mcp.json')
    if client == 'claude-code':
        return (root / '.mcp.json') if project else (Path.home() / '.claude.json')
    raise ValueError(f'Unsupported MCP client "{client}". Use: {", ".join(MCP_CLIENTS)}.')


def build_mcp_server_entry(
    *,
    mode: str = 'auto',
    api_url: str | None = None,
) -> dict[str, Any]:
    """Build the `mcpServers.careerflow` JSON entry (`uvx` or local `careerflow` binary)."""
    if mode not in MCP_MODES:
        raise ValueError(f'Invalid mode "{mode}". Use: {", ".join(MCP_MODES)}.')

    use_local = False
    if mode == 'local':
        use_local = True
    elif mode == 'auto':
        has_mcp = importlib.util.find_spec('mcp') is not None
        has_bin = shutil.which('careerflow') is not None
        use_local = has_mcp and has_bin

    extra_args: list[str] = ['--api-url', api_url] if api_url else []
    if use_local:
        return {'command': 'careerflow', 'args': [*extra_args, 'mcp']}
    return {'command': 'uvx', 'args': ['--from', 'careerflow-cli[mcp]', 'careerflow', *extra_args, 'mcp']}


def _load_json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    raw = path.read_text(encoding='utf-8').strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f'Existing config {path} is not valid JSON: {error}') from error
    if not isinstance(data, dict):
        raise TypeError(f'Existing config {path} must contain a top-level JSON object.')
    return data


def _write_json_with_backup(path: Path, data: dict[str, Any]) -> Path | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    if path.is_file():
        backup = path.with_suffix(path.suffix + '.bak')
        shutil.copy2(path, backup)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return backup


def install_mcp_client(
    client: str,
    *,
    path: Path | None = None,
    project: bool = False,
    mode: str = 'auto',
    api_url: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    target = path or default_mcp_config_path(client, project=project)
    data = _load_json_object(target)
    servers = data.get('mcpServers')
    if servers is None:
        servers = {}
    elif not isinstance(servers, dict):
        raise ValueError(f'Expected "mcpServers" in {target} to be a JSON object.')
    else:
        servers = dict(servers)

    entry = build_mcp_server_entry(mode=mode, api_url=api_url)
    already_same = servers.get(SERVER_KEY) == entry
    servers[SERVER_KEY] = entry
    updated = {**data, 'mcpServers': servers}

    backup: Path | None = None
    if not dry_run:
        backup = _write_json_with_backup(target, updated)

    return {
        'action': 'install',
        'client': client,
        'path': str(target),
        'dry_run': dry_run,
        'unchanged': already_same,
        'entry': entry,
        'backup_path': str(backup) if backup else None,
    }


def uninstall_mcp_client(
    client: str,
    *,
    path: Path | None = None,
    project: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    target = path or default_mcp_config_path(client, project=project)
    if not target.is_file():
        return {
            'action': 'uninstall',
            'client': client,
            'path': str(target),
            'dry_run': dry_run,
            'removed': False,
            'backup_path': None,
        }
    data = _load_json_object(target)
    servers = data.get('mcpServers')
    if not isinstance(servers, dict) or SERVER_KEY not in servers:
        return {
            'action': 'uninstall',
            'client': client,
            'path': str(target),
            'dry_run': dry_run,
            'removed': False,
            'backup_path': None,
        }
    updated_servers = {k: v for k, v in servers.items() if k != SERVER_KEY}
    updated = {**data, 'mcpServers': updated_servers}
    backup: Path | None = None
    if not dry_run:
        backup = _write_json_with_backup(target, updated)
    return {
        'action': 'uninstall',
        'client': client,
        'path': str(target),
        'dry_run': dry_run,
        'removed': True,
        'backup_path': str(backup) if backup else None,
    }


def run_mcp_install_cli(
    *,
    action: str,
    client: str,
    path: str | None = None,
    project: bool = False,
    mode: str = 'auto',
    api_url: str | None = None,
    dry_run: bool = False,
    as_json: bool = False,
    console: Console,
) -> int:
    target = Path(path).expanduser() if path else None
    try:
        if action == 'install':
            result = install_mcp_client(
                client,
                path=target,
                project=project,
                mode=mode,
                api_url=api_url,
                dry_run=dry_run,
            )
        else:
            result = uninstall_mcp_client(
                client,
                path=target,
                project=project,
                dry_run=dry_run,
            )
    except (ValueError, TypeError, OSError) as error:
        console.print(f'[bold #EF4444]Error:[/] {error}')
        return 2

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    if action == 'install':
        prefix = '[bold #F59E0B]Dry run:[/]' if dry_run else f'[bold {GREEN}]Configured[/]'
        console.print(f"{prefix} CareerFlow MCP for [bold #FAFAFA]{client}[/]")
        console.print(f"  [{TEXT_MUTED}]Config:[/] {result['path']}")
        if result.get('backup_path'):
            console.print(f"  [{TEXT_MUTED}]Backup:[/] {result['backup_path']}")
        console.print(f"  [{TEXT_MUTED}]Entry:[/]  {json.dumps({SERVER_KEY: result['entry']})}")
        if not dry_run:
            console.print(f'  [{TEXT_MUTED}]Restart {client} to load the CareerFlow MCP tools.[/]')
        return 0

    if not result.get('removed'):
        console.print(f"[{TEXT_MUTED}]No '{SERVER_KEY}' entry found in {result['path']}.[/]")
        return 0
    prefix = '[bold #F59E0B]Dry run:[/]' if dry_run else f'[bold {GREEN}]Removed[/]'
    console.print(f"{prefix} '{SERVER_KEY}' MCP entry from {result['path']}")
    return 0
