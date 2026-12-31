"""Safe one-command MCP client installer (`careerflow mcp install|uninstall`)."""
from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markup import escape as markup_escape

from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED

MCP_CLIENTS = ('claude-desktop', 'cursor', 'claude-code', 'codex')
MCP_MODES = ('auto', 'uvx', 'local')
SERVER_KEY = 'careerflow'


def default_mcp_config_path(
    client: str,
    *,
    project: bool = False,
    cwd: Path | None = None,
    platform: str | None = None,
) -> Path:
    """Resolve the default JSON config file path for file-configured MCP clients."""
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
        raise ValueError('claude-code uses `claude mcp add|remove` instead of editing ~/.claude.json directly.')
    if client == 'codex':
        raise ValueError('codex uses `codex mcp add|remove` instead of editing ~/.codex/config.toml directly.')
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


def build_claude_code_command(
    action: str,
    *,
    entry: dict[str, Any] | None = None,
    project: bool = False,
) -> list[str]:
    scope = 'project' if project else 'user'
    if action == 'install':
        if entry is None:
            raise ValueError('entry is required for install')
        return [
            'claude',
            'mcp',
            'add',
            '--scope',
            scope,
            SERVER_KEY,
            '--',
            str(entry['command']),
            *(str(a) for a in (entry.get('args') or [])),
        ]
    return ['claude', 'mcp', 'remove', '--scope', scope, SERVER_KEY]


def build_codex_command(
    action: str,
    *,
    entry: dict[str, Any] | None = None,
) -> list[str]:
    if action == 'install':
        if entry is None:
            raise ValueError('entry is required for install')
        return [
            'codex',
            'mcp',
            'add',
            SERVER_KEY,
            '--',
            str(entry['command']),
            *(str(a) for a in (entry.get('args') or [])),
        ]
    return ['codex', 'mcp', 'remove', SERVER_KEY]


def format_codex_toml_snippet(entry: dict[str, Any]) -> str:
    args_toml = ', '.join(json.dumps(str(a)) for a in (entry.get('args') or []))
    return (
        f'[mcp_servers.{SERVER_KEY}]\n'
        f'command = {json.dumps(str(entry["command"]))}\n'
        f'args = [{args_toml}]'
    )


def _run_codex_mcp(
    action: str,
    *,
    entry: dict[str, Any] | None = None,
    dry_run: bool = False,
    which_fn: Callable[[str], str | None] | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    cmd = build_codex_command(action, entry=entry)
    manual_cmd = shlex.join(cmd)
    extra: dict[str, Any] = {}
    if entry is not None:
        extra['entry'] = entry
        extra['toml_snippet'] = format_codex_toml_snippet(entry)
    if dry_run:
        return {
            'action': action,
            'client': 'codex',
            'dry_run': True,
            'command': cmd,
            'manual_command': manual_cmd,
            **extra,
        }

    resolver = which_fn or shutil.which
    executor = run_fn or subprocess.run
    codex_bin = resolver('codex')
    if not codex_bin:
        return {
            'action': action,
            'client': 'codex',
            'dry_run': False,
            'codex_found': False,
            'ok': False,
            'command': cmd,
            'manual_command': manual_cmd,
            **extra,
        }

    exec_cmd = [codex_bin, *cmd[1:]]
    proc = executor(
        exec_cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        check=False,
    )
    ok = proc.returncode == 0
    return {
        'action': action,
        'client': 'codex',
        'dry_run': False,
        'codex_found': True,
        'ok': ok,
        'returncode': proc.returncode,
        'command': cmd,
        'manual_command': manual_cmd,
        'stdout': (proc.stdout or '').strip(),
        'stderr': (proc.stderr or '').strip(),
        **extra,
        **({'removed': ok} if action == 'uninstall' else {}),
    }


def _load_json_object(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    raw = path.read_text(encoding='utf-8-sig').strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f'Existing config {path} is not valid JSON: {error}') from error
    if not isinstance(data, dict):
        raise TypeError(f'Existing config {path} must contain a top-level JSON object.')
    return data


def _next_dated_backup_path(path: Path, *, now: datetime | None = None) -> Path:
    stamp = (now or datetime.now(UTC)).strftime('%Y%m%d-%H%M%S')
    candidate = path.with_name(f'{path.name}.{stamp}.bak')
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f'{path.name}.{stamp}-{counter}.bak')
        counter += 1
    return candidate


def _write_json_atomic_with_backup(
    path: Path,
    data: dict[str, Any],
    *,
    now: datetime | None = None,
) -> Path | None:
    """Create a unique dated backup (never overwriting old backups) and atomically replace `path`, keeping symlinks and permissions."""
    target = path.resolve() if path.is_symlink() else path
    target.parent.mkdir(parents=True, exist_ok=True)
    backup: Path | None = None
    existing_mode: int | None = None
    if target.is_file():
        existing_mode = target.stat().st_mode & 0o7777
        backup = _next_dated_backup_path(target, now=now)
        shutil.copy2(target, backup)

    payload = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    tmp = target.parent / f'.{target.name}.{secrets.token_hex(4)}.tmp'
    try:
        tmp.write_text(payload, encoding='utf-8')
        if existing_mode is not None:
            os.chmod(tmp, existing_mode)
        os.replace(tmp, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    return backup


def _run_claude_code_mcp(
    action: str,
    *,
    entry: dict[str, Any] | None = None,
    project: bool = False,
    dry_run: bool = False,
    which_fn: Callable[[str], str | None] | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    cmd = build_claude_code_command(action, entry=entry, project=project)
    manual_cmd = shlex.join(cmd)
    if dry_run:
        return {
            'action': action,
            'client': 'claude-code',
            'dry_run': True,
            'command': cmd,
            'manual_command': manual_cmd,
            **({'entry': entry} if entry is not None else {}),
        }

    resolver = which_fn or shutil.which
    executor = run_fn or subprocess.run
    claude_bin = resolver('claude')
    if not claude_bin:
        return {
            'action': action,
            'client': 'claude-code',
            'dry_run': False,
            'claude_found': False,
            'ok': False,
            'command': cmd,
            'manual_command': manual_cmd,
            **({'entry': entry} if entry is not None else {}),
        }

    exec_cmd = [claude_bin, *cmd[1:]]
    proc = executor(
        exec_cmd,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        check=False,
    )
    ok = proc.returncode == 0
    return {
        'action': action,
        'client': 'claude-code',
        'dry_run': False,
        'claude_found': True,
        'ok': ok,
        'returncode': proc.returncode,
        'command': cmd,
        'manual_command': manual_cmd,
        'stdout': (proc.stdout or '').strip(),
        'stderr': (proc.stderr or '').strip(),
        **({'entry': entry} if entry is not None else {}),
        **({'removed': ok} if action == 'uninstall' else {}),
    }


def install_mcp_client(
    client: str,
    *,
    path: Path | None = None,
    project: bool = False,
    mode: str = 'auto',
    api_url: str | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    which_fn: Callable[[str], str | None] | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    entry = build_mcp_server_entry(mode=mode, api_url=api_url)
    if client == 'claude-code' and path is None:
        return _run_claude_code_mcp(
            'install',
            entry=entry,
            project=project,
            dry_run=dry_run,
            which_fn=which_fn,
            run_fn=run_fn,
        )
    if client == 'codex' and path is None:
        return _run_codex_mcp(
            'install',
            entry=entry,
            dry_run=dry_run,
            which_fn=which_fn,
            run_fn=run_fn,
        )

    target = path or default_mcp_config_path(client, project=project)
    data = _load_json_object(target)
    servers = data.get('mcpServers')
    if servers is None:
        servers = {}
    elif not isinstance(servers, dict):
        raise ValueError(f'Expected "mcpServers" in {target} to be a JSON object.')
    else:
        servers = dict(servers)

    already_same = servers.get(SERVER_KEY) == entry
    servers[SERVER_KEY] = entry
    updated = {**data, 'mcpServers': servers}

    backup: Path | None = None
    if not dry_run and not already_same:
        backup = _write_json_atomic_with_backup(target, updated, now=now)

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
    now: datetime | None = None,
    which_fn: Callable[[str], str | None] | None = None,
    run_fn: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> dict[str, Any]:
    if client == 'claude-code' and path is None:
        return _run_claude_code_mcp(
            'uninstall',
            project=project,
            dry_run=dry_run,
            which_fn=which_fn,
            run_fn=run_fn,
        )
    if client == 'codex' and path is None:
        return _run_codex_mcp(
            'uninstall',
            dry_run=dry_run,
            which_fn=which_fn,
            run_fn=run_fn,
        )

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
        backup = _write_json_atomic_with_backup(target, updated, now=now)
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
        if result.get('ok') is False:
            return 1
        return 0

    if client == 'claude-code' and target is None:
        safe_cmd = markup_escape(str(result['manual_command']))
        if dry_run:
            console.print('[bold #F59E0B]Dry run:[/] Claude Code MCP command')
            console.print(f'  {safe_cmd}')
            return 0
        if result.get('claude_found') is False:
            console.print(f'[bold {AMBER}]`claude` CLI not found on PATH.[/]')
            console.print('Run this command manually once Claude Code is installed:')
            console.print(f'  {safe_cmd}')
            return 1
        if not result.get('ok'):
            err = markup_escape(str(result.get('stderr') or result.get('stdout') or f"exit {result.get('returncode')}"))
            console.print(f'[bold #EF4444]Error:[/] `claude mcp` failed: {err}')
            console.print(f'  [{TEXT_MUTED}]Command:[/] {safe_cmd}')
            return 1
        verb = 'Configured' if action == 'install' else 'Removed'
        console.print(f'[bold {GREEN}]{verb}[/] CareerFlow MCP via Claude Code CLI.')
        console.print(f'  [{TEXT_MUTED}]Command:[/] {safe_cmd}')
        return 0

    if client == 'codex' and target is None:
        safe_cmd = markup_escape(str(result['manual_command']))
        snippet = result.get('toml_snippet')
        if dry_run:
            console.print('[bold #F59E0B]Dry run:[/] Codex MCP command')
            console.print(f'  {safe_cmd}')
            if snippet:
                console.print(f'[{TEXT_MUTED}]Or add to ~/.codex/config.toml:[/]')
                console.print(markup_escape(str(snippet)))
            return 0
        if result.get('codex_found') is False:
            console.print(f'[bold {AMBER}]`codex` CLI not found on PATH.[/]')
            console.print('Run this command manually once Codex is installed:')
            console.print(f'  {safe_cmd}')
            if snippet:
                console.print('Or add this block to ~/.codex/config.toml:')
                console.print(markup_escape(str(snippet)))
            return 1
        if not result.get('ok'):
            err = markup_escape(str(result.get('stderr') or result.get('stdout') or f"exit {result.get('returncode')}"))
            console.print(f'[bold #EF4444]Error:[/] `codex mcp` failed: {err}')
            console.print(f'  [{TEXT_MUTED}]Command:[/] {safe_cmd}')
            return 1
        verb = 'Configured' if action == 'install' else 'Removed'
        console.print(f'[bold {GREEN}]{verb}[/] CareerFlow MCP via Codex CLI.')
        console.print(f'  [{TEXT_MUTED}]Command:[/] {safe_cmd}')
        return 0

    if action == 'install':
        if result.get('unchanged') and not dry_run:
            console.print(f"[{TEXT_MUTED}]Already configured in {result['path']} (no changes written).[/]")
            return 0
        prefix = '[bold #F59E0B]Dry run:[/]' if dry_run else f'[bold {GREEN}]Configured[/]'
        console.print(f"{prefix} CareerFlow MCP for [bold #FAFAFA]{client}[/]")
        console.print(f"  [{TEXT_MUTED}]Config:[/] {markup_escape(str(result['path']))}")
        if result.get('backup_path'):
            console.print(f"  [{TEXT_MUTED}]Backup:[/] {markup_escape(str(result['backup_path']))}")
        console.print(f"  [{TEXT_MUTED}]Entry:[/]  {markup_escape(json.dumps({SERVER_KEY: result['entry']}))}")
        if not dry_run:
            console.print(f'  [{TEXT_MUTED}]Restart {client} to load the CareerFlow MCP tools.[/]')
        return 0

    if not result.get('removed'):
        console.print(f"[{TEXT_MUTED}]No '{SERVER_KEY}' entry found in {result['path']}.[/]")
        return 0
    prefix = '[bold #F59E0B]Dry run:[/]' if dry_run else f'[bold {GREEN}]Removed[/]'
    console.print(f"{prefix} '{SERVER_KEY}' MCP entry from {result['path']}")
    return 0
