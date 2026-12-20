"""Tests for native shell completion generation (`careerflow completion powershell|bash|zsh`)."""
import shutil
import subprocess
import sys

import pytest

from careerflow_cli.completion import SHELLS, generate_completion
from careerflow_cli.main import main


@pytest.mark.parametrize(
    ('shell', 'expected_header'),
    [
        ('powershell', 'Register-ArgumentCompleter -Native -CommandName careerflow'),
        ('bash', 'complete -F _careerflow_complete careerflow'),
        ('zsh', '#compdef careerflow'),
    ],
)
def test_completion_cli_outputs_valid_script(
    shell: str, expected_header: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(['completion', shell]) == 0
    out = capsys.readouterr().out
    assert expected_header in out
    for token in ('digest', 'companies', 'vacancies', 'completion', '--append', '--since', '--md', 'freehire', 'da'):
        assert token in out


def test_completion_rejects_unknown_shell() -> None:
    with pytest.raises(ValueError, match='Unsupported shell'):
        generate_completion('fish')
    assert SHELLS == ('powershell', 'bash', 'zsh')


def test_completion_stays_in_sync_with_cli_parser_subcommands_and_key_flags() -> None:
    import argparse

    from careerflow_cli.completion import SUBCOMMAND_FLAGS, SUBCOMMANDS
    from careerflow_cli.main import build_parser

    parser = build_parser()
    sub_action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    parser_cmds = set(sub_action.choices.keys())

    assert set(SUBCOMMANDS) == parser_cmds
    assert set(SUBCOMMAND_FLAGS.keys()) == set(SUBCOMMANDS)
    assert '--dedupe' in SUBCOMMAND_FLAGS['vacancies']
    assert '--short' in SUBCOMMAND_FLAGS['digest']
    assert 'install' in SUBCOMMAND_FLAGS['mcp']
    assert 'uninstall' in SUBCOMMAND_FLAGS['mcp']
    assert 'codex' in SUBCOMMAND_FLAGS['mcp']
    assert '--json' in SUBCOMMAND_FLAGS['show']


def test_completion_syntax_check_with_host_shell() -> None:
    if sys.platform == 'win32':
        pwsh = shutil.which('powershell.exe') or shutil.which('pwsh')
        if not pwsh:
            pytest.skip('PowerShell not available')
        script = generate_completion('powershell')
        check = (
            "$src = [Console]::In.ReadToEnd(); "
            "$err = $null; "
            "[void][System.Management.Automation.Language.Parser]::ParseInput($src, [ref]$null, [ref]$err); "
            "if ($err.Count -gt 0) { $err | ForEach-Object { Write-Error $_.Message }; exit 1 }"
        )
        proc = subprocess.run([pwsh, '-NoProfile', '-Command', check], check=False, input=script, text=True, capture_output=True)
        assert proc.returncode == 0, proc.stderr
    else:
        bash = shutil.which('bash')
        if not bash:
            pytest.skip('bash not available')
        script = generate_completion('bash')
        proc = subprocess.run([bash, '-n'], check=False, input=script, text=True, capture_output=True)
        assert proc.returncode == 0, proc.stderr
