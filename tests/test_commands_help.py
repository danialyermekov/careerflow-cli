"""Tests for `careerflow commands` (aliases `cmds`, `help`) live command & flag catalog."""
import json

import pytest

from careerflow_cli.commands_help import collect_command_catalog
from careerflow_cli.config import UserConfig
from careerflow_cli.main import build_parser, main


def test_collect_command_catalog_covers_all_commands_and_flags() -> None:
    catalog = collect_command_catalog(build_parser())
    global_flag_names = {f for opt in catalog['global_flags'] for f in opt['flags']}
    assert {'--lang', '--api-url', '--no-splash', '--no-color'}.issubset(global_flag_names)

    by_name = {c['name']: c for c in catalog['commands']}
    assert {'vacancies', 'me', 'digest', 'compare', 'skills', 'salaries', 'mcp', 'doctor', 'commands'}.issubset(by_name)
    vac_flags = {f for opt in by_name['vacancies']['flags'] for f in opt['flags']}
    assert {'--city', '--format', '--eligibility', '--min-salary', '--exclude', '--fit'}.issubset(vac_flags)
    assert 'apps' in by_name['applications']['aliases']
    assert [s['name'] for s in by_name['search']['subcommands']] == ['save', 'list', 'run', 'rm']


def test_cli_commands_overview_detail_json_and_unknown(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))

    # Grouped RU overview
    assert main(['commands']) == 0
    out = capsys.readouterr().out
    assert 'все команды и флаги' in out
    assert 'vacancies' in out
    assert 'doctor' in out

    # Detail by alias (`apps` -> `applications`)
    assert main(['help', 'apps']) == 0
    out_apps = capsys.readouterr().out
    assert 'careerflow applications' in out_apps
    assert 'update' in out_apps
    assert '--status' in out_apps

    # Detail JSON for `vacancies`
    assert main(['cmds', 'vacancies', '--json']) == 0
    vac_data = json.loads(capsys.readouterr().out)
    assert vac_data['name'] == 'vacancies'
    assert any('--eligibility' in opt['flags'] for opt in vac_data['flags'])

    # Full JSON catalog
    assert main(['commands', '--json']) == 0
    full_data = json.loads(capsys.readouterr().out)
    assert len(full_data['commands']) >= 20

    # Unknown command -> exit 2 with closest suggestion
    assert main(['commands', 'vacancie']) == 2
    err_out = capsys.readouterr().out
    assert 'vacancies' in err_out
