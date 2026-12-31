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
    assert [s['name'] for s in by_name['search']['subcommands']] == ['save', 'list', 'run', 'sync', 'rm']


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
    err_out = capsys.readouterr().err
    assert 'vacancies' in err_out


@pytest.mark.parametrize('lang', ['en', 'ru', 'kk'])
def test_the_main_help_is_one_screen_and_names_every_command(lang: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('COLUMNS', '80')
    with pytest.raises(SystemExit) as stopped:
        main(['--lang', lang, '--help'])
    shown = capsys.readouterr().out
    assert stopped.value.code == 0 and len(shown.splitlines()) <= 60 and max(map(len, shown.splitlines())) <= 80
    words = set(shown.replace(',', ' ').split())
    catalog = collect_command_catalog(build_parser(lang))
    assert not {cmd['name'] for cmd in catalog['commands']} - words
    assert not {flag for opt in catalog['global_flags'] for flag in opt['flags']} - words


def test_the_help_of_one_command_still_lists_its_flags(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['vacancies', '--help'])
    assert '--missing-max' in capsys.readouterr().out


def test_docs_commands_md_documents_every_primary_cli_command() -> None:
    from pathlib import Path

    doc = (Path(__file__).resolve().parent.parent / 'docs' / 'COMMANDS.md').read_text(encoding='utf-8')
    catalog = collect_command_catalog(build_parser())
    missing = [
        cmd['name']
        for cmd in catalog['commands']
        if f"`careerflow {cmd['name']}" not in doc
    ]
    assert not missing, f'Primary commands missing from docs/COMMANDS.md: {missing}'
    assert '--country' in doc
    assert 'moscow' in doc
    assert 'careerflow mcp install' in doc


@pytest.mark.parametrize(('lang', 'groups'), [
    ('en', ['what to find', 'fit to your skills', 'what to show', 'already seen', 'output']),
    ('ru', ['что искать', 'насколько подходит', 'что показать', 'уже просмотренные', 'вывод']),
])
def test_the_flags_of_vacancies_are_in_groups_and_all_there(lang: str, groups: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['--lang', lang, 'vacancies', '--help'])
    shown = capsys.readouterr().out
    places = [shown.index(f'\n{name}:') for name in groups]
    assert places == sorted(places) and shown.index('--city') < places[1] < shown.index('--missing-max') < places[2]
    vacancies = next(cmd for cmd in collect_command_catalog(build_parser())['commands'] if cmd['name'] == 'vacancies')
    assert len(vacancies['flags']) == 30 and all(flag in shown for opt in vacancies['flags'] for flag in opt['flags'])


def test_a_mistake_in_a_long_command_does_not_print_its_thirty_options(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(['vacancies', '--city'])
    assert len(capsys.readouterr().err.splitlines()) == 2


@pytest.mark.parametrize(('typed', 'answer'), [
    ('vacancy', 'Did you mean: vacancies'), ('salarys', 'Did you mean: salaries'), ('qa', 'careerflow profession qa-engineer'),
    ('frontend', 'careerflow profession frontend-developer'), ('ds', 'careerflow profession data-scientist'), ('data analyst', 'careerflow profession data-analyst.'),
    ('zzzz', 'unknown command: zzzz. All commands'),
])
def test_a_mistyped_command_gets_a_suggestion_not_the_whole_list(typed: str, answer: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as stopped:
        build_parser().parse_args([typed])
    shown = capsys.readouterr().err
    assert stopped.value.code == 2 and answer in shown and 'velocity' not in shown and len(shown.splitlines()) == 2


@pytest.mark.parametrize(('columns', 'options', 'flags'), [('80', [], False), ('80', ['--all'], True), ('120', [], True)])
def test_the_list_of_commands_leaves_the_flags_out_of_a_narrow_window(
    columns: str, options: list[str], flags: bool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('COLUMNS', columns)
    assert main(['commands', *options]) == 0
    shown = capsys.readouterr().out
    assert ('--stale-days' in shown) is flags and 'vacancies' in shown and 'velocity' in shown
