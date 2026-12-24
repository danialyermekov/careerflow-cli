"""In-CLI self-update: install method detection, Codex-style startup prompt, and upgrade runner."""
import importlib.metadata
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from rich.console import Console
from rich.panel import Panel

from careerflow_cli import __version__
from careerflow_cli.charts import AMBER, GREEN, RED, TEXT_MUTED
from careerflow_cli.i18n import tr_cli
from careerflow_cli.update_check import (
    clear_update_cache,
    fetch_latest_version,
    is_newer,
    skip_version,
)

InstallKind = Literal['uv', 'uvx', 'scoop', 'pipx', 'pip', 'editable']
PromptChoice = Literal['update', 'skip_once', 'skip_version']


@dataclass(frozen=True)
class InstallMethod:
    kind: InstallKind
    command: tuple[str, ...]
    display: str


def _is_editable_install() -> bool:
    try:
        dist = importlib.metadata.distribution('careerflow-cli')
        direct_url = dist.read_text('direct_url.json')
        if not direct_url:
            return False
        data = json.loads(direct_url)
        return bool((data.get('dir_info') or {}).get('editable'))
    except (importlib.metadata.PackageNotFoundError, OSError, ValueError, TypeError, AttributeError):
        return False


def _is_uv_tool_env(exe: str, norm: str) -> bool:
    """Return True for default, Scoop-persisted (`.../uv/tools/versions/...`), or custom `UV_TOOL_DIR` uv tool venvs."""
    if '/uv/tools/' in norm and '/careerflow-cli/' in norm:
        return True
    try:
        return (Path(exe).parent.parent / 'uv-receipt.toml').is_file()
    except OSError:
        return False


def detect_install_method(
    executable: str | None = None,
    *,
    which: Callable[[str], str | None] = shutil.which,
    is_editable: bool | None = None,
    has_pip: bool | None = None,
) -> InstallMethod:
    """Detect how careerflow-cli was installed so self-update runs the matching package manager."""
    exe = executable or sys.executable
    norm = exe.replace('\\', '/').lower()

    if '/scoop/apps/careerflow/' in norm:
        scoop_bin = which('scoop') or 'scoop'
        return InstallMethod('scoop', (scoop_bin, 'update', 'careerflow'), 'scoop update careerflow')

    if _is_uv_tool_env(exe, norm):
        uv_bin = which('uv') or 'uv'
        return InstallMethod('uv', (uv_bin, 'tool', 'upgrade', 'careerflow-cli'), 'uv tool upgrade careerflow-cli')

    if '/pipx/venvs/careerflow-cli/' in norm:
        pipx_bin = which('pipx') or 'pipx'
        return InstallMethod('pipx', (pipx_bin, 'upgrade', 'careerflow-cli'), 'pipx upgrade careerflow-cli')

    editable = _is_editable_install() if is_editable is None else is_editable
    if editable:
        return InstallMethod('editable', (), 'git pull')

    if '/uv/archive-v' in norm or '/uv/cache/archive-v' in norm:  # the environment `uvx` makes for one run
        return InstallMethod('uvx', (), 'uvx --from careerflow-cli@latest careerflow')

    if has_pip is None:
        has_pip = executable is not None or importlib.util.find_spec('pip') is not None
    if not has_pip and (uv_bin := which('uv')):  # `uv venv` leaves pip out
        return InstallMethod(
            'pip',
            (uv_bin, 'pip', 'install', '--python', exe, '--upgrade', 'careerflow-cli'),
            'uv pip install --upgrade careerflow-cli',
        )

    return InstallMethod(
        'pip',
        (exe, '-m', 'pip', 'install', '--upgrade', 'careerflow-cli'),
        'pip install --upgrade careerflow-cli',
    )


def prompt_startup_update(
    latest: str,
    *,
    current: str = __version__,
    console: Console,
    lang: str = 'en',
    method: InstallMethod | None = None,
    input_fn: Callable[[str], str] = input,
    cache_file: Path | None = None,
) -> PromptChoice:
    """Show a Codex-style interactive update prompt before entering the TUI."""
    cli = tr_cli(lang)
    resolved = method or detect_install_method()
    body = (
        f"[bold #FAFAFA]{cli['update_version_line'].format(current=current, latest=latest)}[/]\n"
        f"[{TEXT_MUTED}]{cli['update_method_line'].format(command=resolved.display)}[/]\n\n"
        f"  [bold {GREEN}]{cli['update_opt_now']}[/]\n"
        f"  {cli['update_opt_later']}\n"
        f"  [{TEXT_MUTED}]{cli['update_opt_skip_version']}[/]"
    )
    console.print(Panel(body, title=cli['update_panel_title'], border_style=AMBER, expand=False))

    try:
        raw = input_fn(cli['update_prompt_choose']).strip().lower()
    except (EOFError, KeyboardInterrupt):
        console.print()
        return 'skip_once'

    if raw in {'', '1', 'y', 'yes', 'да', 'иә'}:
        return 'update'
    if raw in {'3', 's', 'skip'}:
        skip_version(latest, cache_file=cache_file)
        console.print(f"[{TEXT_MUTED}]{cli['update_skipped_version'].format(latest=latest)}[/]")
        return 'skip_version'
    return 'skip_once'


def installed_version() -> str | None:
    """The version on disk now: this process still runs the old one."""
    code = 'import importlib.metadata as m; print(m.version("careerflow-cli"))'
    try:
        done = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() or None


def run_upgrade(
    method: InstallMethod | None = None,
    *,
    latest: str | None = None,
    console: Console,
    lang: str = 'en',
    runner: Any = subprocess.run,
    cache_file: Path | None = None,
    installed: Callable[[], str | None] = installed_version,
) -> int:
    """Execute the detected package-manager upgrade command and clear the update cache on success."""
    cli = tr_cli(lang)
    resolved = method or detect_install_method()
    if resolved.kind == 'editable':
        console.print(f"[{AMBER}]{cli['update_editable']}[/]")
        return 0
    if resolved.kind == 'uvx':
        console.print(f"[{AMBER}]{cli['update_uvx'].format(command=resolved.display)}[/]")
        return 0

    console.print(f"[{TEXT_MUTED}]{cli['update_running'].format(command=resolved.display)}[/]")
    try:
        proc = runner(list(resolved.command), check=False)
    except FileNotFoundError:
        tool = resolved.command[0] if resolved.command else resolved.kind
        console.print(f"[bold {RED}]{cli['update_not_found'].format(tool=tool, command=resolved.display)}[/]")
        return 1
    except OSError:
        console.print(f"[bold {RED}]{cli['update_failed'].format(code=1, command=resolved.display)}[/]")
        return 1

    code = int(getattr(proc, 'returncode', 1))
    if code == 0:
        now = installed() if latest else None
        if latest and now and is_newer(latest, now):
            console.print(f"[{AMBER}]{cli['update_unchanged'].format(current=now, command=resolved.display)}[/]")
            return 1
        clear_update_cache(cache_file)
        version_label = latest or 'latest'
        console.print(f"[bold {GREEN}]{cli['update_success'].format(latest=version_label)}[/]")
        return 0

    console.print(f"[bold {RED}]{cli['update_failed'].format(code=code, command=resolved.display)}[/]")
    return code


def relaunch_careerflow(
    relaunch_argv: list[str] | None = None,
    *,
    console: Console | None = None,
    lang: str = 'en',
    which: Callable[[str], str | None] = shutil.which,
    runner: Any = subprocess.run,
    execv_fn: Any = os.execv,
    platform_name: str = os.name,
) -> int:
    """Restart into the newly installed careerflow binary after a successful self-update."""
    if console is not None:
        console.print(f"[{TEXT_MUTED}]{tr_cli(lang)['update_restarting']}[/]")
    extra = list(relaunch_argv or [])
    binary = which('careerflow')
    cmd = [binary, *extra] if binary else [sys.executable, '-m', 'careerflow_cli', *extra]

    if platform_name == 'nt':
        proc = runner(cmd, check=False)
        return int(getattr(proc, 'returncode', 0))

    execv_fn(cmd[0], cmd)
    return 0


async def run_update_command(
    *,
    check_only: bool = False,
    assume_yes: bool = False,
    as_json: bool = False,
    console: Console,
    lang: str = 'en',
    current_version: str = __version__,
    method: InstallMethod | None = None,
    transport: Any = None,
    cache_file: Path | None = None,
    input_fn: Callable[[str], str] = input,
    runner: Any = subprocess.run,
) -> int:
    """Handle `careerflow update` / `careerflow upgrade`."""
    cli = tr_cli(lang)
    resolved = method or detect_install_method()
    latest = await fetch_latest_version(current_version=current_version, transport=transport, timeout=5.0)
    if latest is None:
        if as_json:
            print(json.dumps({
                'current': current_version,
                'latest': None,
                'update_available': False,
                'method': resolved.kind,
                'command': resolved.display,
                'error': 'pypi_unreachable',
            }, indent=2))
            return 1
        console.print(f"[bold {RED}]{cli['update_check_failed']}[/]")
        return 1

    available = is_newer(latest, current_version)
    if as_json:
        print(json.dumps({
            'current': current_version,
            'latest': latest,
            'update_available': available,
            'method': resolved.kind,
            'command': resolved.display,
        }, indent=2))
        return 0

    if not available:
        console.print(f"[bold {GREEN}]{cli['update_already_latest'].format(current=current_version)}[/]")
        return 0

    console.print(f"[bold #FAFAFA]{cli['update_version_line'].format(current=current_version, latest=latest)}[/]")
    console.print(f"[{TEXT_MUTED}]{cli['update_method_line'].format(command=resolved.display)}[/]")
    if check_only:
        return 0

    if resolved.kind in {'editable', 'uvx'}:
        return run_upgrade(resolved, console=console, lang=lang)

    if not assume_yes:
        try:
            answer = input_fn(cli['update_confirm']).strip().lower()
        except (EOFError, KeyboardInterrupt):
            console.print()
            return 130
        if answer not in {'', 'y', 'yes', 'да', 'иә'}:
            return 0

    return run_upgrade(resolved, latest=latest, console=console, lang=lang, runner=runner, cache_file=cache_file)
