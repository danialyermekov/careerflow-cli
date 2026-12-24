"""What reaches the terminal, a pipe or a file, and which server is asked with which sign-in."""
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import keyring.backends.fail
import keyring.core
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.auth_store import get_token, save_token
from careerflow_cli.config import UserConfig, load_config
from careerflow_cli.export import export_vacancies_to_file
from careerflow_cli.main import main
from careerflow_cli.searches import load_searches, load_seen, rename_seen, update_seen
from careerflow_cli.seen_store import get_seen_keys
from careerflow_cli.updater import InstallMethod, detect_install_method, run_upgrade

SRC = Path(__file__).parents[1] / 'src'


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('keyring.core._keyring_backend', keyring.backends.fail.Keyring())  # credentials.json is used then
    (tmp_path / 'careerflow').mkdir()
    return tmp_path / 'careerflow'


def run(*args: str, **env: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, '-m', 'careerflow_cli', *args], capture_output=True, check=False, timeout=60,
        env={**os.environ, 'PYTHONPATH': str(SRC), **env},
    )


@pytest.mark.parametrize('encoding', ['cp1251', 'cp866', 'ascii'])
def test_redirected_output_is_utf8_on_any_code_page(encoding: str) -> None:
    done = run('--lang', 'kk', 'commands', PYTHONIOENCODING=encoding)
    assert done.returncode == 0, done.stderr.decode('utf-8', 'replace')
    assert 'қ' in done.stdout.decode('utf-8')


def test_an_error_is_plain_text_on_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['market', '[/b] [data]', '--json']) == 2
    out, err = capsys.readouterr()
    assert out == '' and '[/b] [data]' in err


def test_a_file_that_cannot_be_written_is_an_error_not_a_traceback(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={'total': 1, 'items': [{'title': 'QA', 'url': 'https://hh.kz/vacancy/1'}]})

    client = CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))
    assert main(['vacancies', '-o', str(tmp_path), '--csv'], client=client) == 1
    assert str(tmp_path) in capsys.readouterr().err


def test_a_windows_path_in_an_error_can_be_copied(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(*_: object, **__: object) -> int:
        raise PermissionError(13, 'Permission denied', r'C:\Users\me\list.csv')

    monkeypatch.setattr('careerflow_cli.main._run', refuse)
    assert main(['vacancies']) == 1
    assert capsys.readouterr().err == 'careerflow: Permission denied: C:\\Users\\me\\list.csv\n'


def test_the_sign_in_goes_only_to_the_server_it_is_for(monkeypatch: pytest.MonkeyPatch) -> None:
    save_token('cf_cli_of_the_site')
    asked: list[tuple[str | None, str | None]] = []

    class Spy(CareerFlowClient):
        def __init__(self, *, base_url: str | None = None, token: str | None = None, **_: object) -> None:
            asked.append((base_url, token))
            super().__init__(base_url, token=token, retries=0, transport=httpx.MockTransport(lambda _: httpx.Response(200, json={})))

    monkeypatch.setattr('careerflow_cli.main.CareerFlowClient', Spy)
    main(['whoami', '--json'])
    monkeypatch.setenv('CAREERFLOW_API_URL', 'http://127.0.0.1:8182')
    main(['whoami', '--json'])
    assert asked == [(None, 'cf_cli_of_the_site'), ('http://127.0.0.1:8182', None)]


def test_signing_out_without_a_network_still_removes_the_token(capsys: pytest.CaptureFixture[str]) -> None:
    save_token('cf_cli_token')

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('offline', request=request)

    client = CareerFlowClient(token='cf_cli_token', retries=0, transport=httpx.MockTransport(down))
    assert main(['--lang', 'en', 'logout'], client=client) == 1
    assert get_token() is None
    assert 'This computer is signed out' in ' '.join(capsys.readouterr().err.split())


def test_free_courses_are_asked_for_in_the_words_of_the_server() -> None:
    sent: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={'courses_by_skills': {}})

    assert main(['courses', 'sql', '--free'], client=CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))) == 0
    assert sent[0]['filters'] == {'price_types': ['free']}


def test_the_salary_of_a_role_follows_its_filters() -> None:
    asked: dict[str, dict[str, str]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        asked[request.url.path] = dict(request.url.params)
        return httpx.Response(200, json={'snapshot': {}, 'series': [], 'skills': [], 'groups': []})

    client = CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))
    assert main(['market', 'da', '--place', 'kz', '--level', 'junior'], client=client) == 0
    assert asked['/market/salaries'] == {'profession': 'Data Analyst', 'place': 'country', 'level': 'junior'}


def test_files_saved_by_notepad_and_excel_are_read(home: Path, tmp_path: Path) -> None:
    (home / 'config.toml').write_text('lang = "ru"\nskills = ["sql"]\n', encoding='utf-8-sig')
    assert load_config() == UserConfig(lang='ru', skills=['sql'])
    (home / 'searches.json').write_text('{"da": {"limit": 5}}', encoding='utf-8-sig')
    assert load_searches() == {'da': {'limit': 5}}
    csv_file = tmp_path / 'list.csv'
    one, two = ({'title': f'QA {n}', 'url': f'https://hh.kz/vacancy/{n}', 'source': 'hh', 'source_id': str(n)} for n in (1, 2))
    export_vacancies_to_file(csv_file, [one])
    csv_file.write_text(csv_file.read_text(encoding='utf-8'), encoding='utf-8-sig')
    assert export_vacancies_to_file(csv_file, [one, two], append=True) == (1, 1, 2)
    assert csv_file.read_text(encoding='utf-8').splitlines()[0].split(',').count('title') == 1


def test_programs_writing_at_once_keep_each_others_marks() -> None:
    code = "import sys\nfrom careerflow_cli.seen_store import mark_seen\nfor n in range(15): mark_seen([f'https://hh.kz/vacancy/{sys.argv[1]}{n}'])"
    env = {**os.environ, 'PYTHONPATH': str(SRC)}
    writers = [subprocess.Popen([sys.executable, '-c', code, name], env=env) for name in '123']
    assert [writer.wait(timeout=60) for writer in writers] == [0, 0, 0]
    assert len(get_seen_keys()) == 45


def test_a_renamed_search_keeps_what_it_has_shown() -> None:
    update_seen('old', ['hh:1', 'hh:2'])
    rename_seen('old', 'new')
    assert load_seen('new') == ['hh:1', 'hh:2'] and load_seen('old') == []


def test_an_update_that_changed_nothing_is_not_a_success() -> None:
    from types import SimpleNamespace

    from rich.console import Console

    method = InstallMethod('scoop', ('scoop', 'update', 'careerflow'), 'scoop update careerflow')
    for installed, code, word in (('0.5.0', 1, 'still installed'), ('0.6.0', 0, 'Updated'), (None, 0, 'Updated')):
        console = Console(record=True, width=200)
        rc = run_upgrade(
            method, latest='0.6.0', console=console, runner=lambda *_a, **_k: SimpleNamespace(returncode=0),
            installed=lambda version=installed: version,
        )
        assert rc == code and word in console.export_text()


def test_environments_of_uv_are_updated_by_uv() -> None:
    uvx = detect_install_method('/home/u/.cache/uv/archive-v0/abc/bin/python', is_editable=False)
    assert uvx.kind == 'uvx' and uvx.command == () and '@latest' in uvx.display
    plain = detect_install_method('/w/.venv/bin/python', which=lambda _: '/bin/uv', is_editable=False, has_pip=False)
    assert plain.command == ('/bin/uv', 'pip', 'install', '--python', '/w/.venv/bin/python', '--upgrade', 'careerflow-cli')
