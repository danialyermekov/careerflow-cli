"""Regression tests ensuring heavy libraries (`textual`, `httpx`, `keyring`) stay lazy on startup."""
from __future__ import annotations

import json
import os
import subprocess
import sys


def _check_imported_modules(code: str) -> dict[str, bool]:
    script = (
        f'{code}\n'
        'import json, sys\n'
        'print(json.dumps({\n'
        '    "textual": "textual" in sys.modules,\n'
        '    "httpx": "httpx" in sys.modules,\n'
        '    "keyring": "keyring" in sys.modules,\n'
        '    "rich": "rich" in sys.modules,\n'
        '}))\n'
    )
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    res = subprocess.run(
        [sys.executable, '-c', script],
        capture_output=True,
        text=True,
        encoding='utf-8',
        env=env,
        check=True,
    )
    # Grab the last JSON line (after any command output)
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_cli_version_avoids_heavy_imports() -> None:
    loaded = _check_imported_modules(
        'from careerflow_cli.cli import cli; assert cli(["--version"]) == 0'
    )
    assert loaded == {'textual': False, 'httpx': False, 'keyring': False, 'rich': False}


def test_cli_commands_avoids_textual_httpx_and_keyring() -> None:
    loaded = _check_imported_modules(
        'from careerflow_cli.cli import cli; assert cli(["commands", "--json"]) == 0'
    )
    assert loaded['textual'] is False
    assert loaded['httpx'] is False
    assert loaded['keyring'] is False


def test_mcp_server_creation_avoids_textual_httpx_and_keyring() -> None:
    loaded = _check_imported_modules(
        'from careerflow_cli.mcp_server import create_mcp_server\n'
        'class _S:\n'
        '    def __init__(self, n, **kw): pass\n'
        '    def tool(self, **kw): return lambda f: f\n'
        'create_mcp_server(fastmcp_cls=_S)\n'
    )
    assert loaded['textual'] is False
    assert loaded['httpx'] is False
    assert loaded['keyring'] is False
