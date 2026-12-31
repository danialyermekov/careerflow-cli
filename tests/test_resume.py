"""`match --resume`: the skills come from a file the site reads."""
import json
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')


def site(sent: dict, answer: httpx.Response | None = None) -> CareerFlowClient:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/parse-resume':
            sent['file'] = (unquote(request.headers['x-filename']), request.content)
            return answer or httpx.Response(200, json={'filename': 'x', 'skills': ['Java', 'Kafka'], 'role': 'Backend Developer', 'text_preview': ''})
        sent['skills'] = json.loads(request.content)['skills']
        return httpx.Response(200, json={'final_scores': {'Backend Developer': 0.5}, 'top_profession': 'Backend Developer', 'unrecognized_skills': []})
    return CareerFlowClient(transport=httpx.MockTransport(handle), retries=0)


def test_the_skills_of_a_resume_are_matched(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / 'моё резюме.pdf'
    file.write_bytes(b'%PDF java')
    sent: dict = {}
    assert main(['match', '--resume', str(file)], client=site(sent)) == 0
    assert sent == {'file': ('моё резюме.pdf', b'%PDF java'), 'skills': ['Java', 'Kafka']}
    assert 'Из резюме: Бэкенд-разработчик · Java, Kafka' in ' '.join(capsys.readouterr().out.split())
    assert main(['match', 'docker, Java', '--resume', str(file), '--json'], client=site(sent)) == 0
    assert sent['skills'] == ['docker', 'Java', 'Kafka']
    assert json.loads(capsys.readouterr().out)['resume'] == {'profession': 'Backend Developer', 'skills': ['Java', 'Kafka']}


@pytest.mark.parametrize(('answer', 'said'), [
    (httpx.Response(400, json={'detail': 'Could not read this file.'}), 'Не получилось прочитать cv.pdf'),
    (httpx.Response(200, json={'skills': [], 'role': ''}), 'навыки не нашлись'),
])
def test_a_file_without_skills_is_explained(tmp_path: Path, capsys: pytest.CaptureFixture[str], answer: httpx.Response, said: str) -> None:
    (tmp_path / 'cv.pdf').write_bytes(b'x')
    sent: dict = {}
    assert main(['match', '--resume', str(tmp_path / 'cv.pdf')], client=site(sent, answer)) == 2
    assert said in capsys.readouterr().err and 'skills' not in sent


def test_a_file_that_cannot_be_opened_or_is_too_large_is_not_sent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    sent: dict = {}
    assert main(['match', '--resume', str(tmp_path / 'none.pdf')], client=site(sent)) == 2
    assert 'Не получилось открыть' in capsys.readouterr().err
    with (tmp_path / 'big.pdf').open('wb') as file:
        file.truncate(8 * 1024 * 1024 + 1)
    assert main(['match', '--resume', str(tmp_path / 'big.pdf')], client=site(sent)) == 2
    assert 'больше 8 МБ' in capsys.readouterr().err and sent == {}


def test_match_ends_with_the_command_that_lists_the_vacancies(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('COLUMNS', '60')
    sent: dict = {}
    assert main(['match', 'c++, node.js, $(rm x)'], client=site(sent)) == 0
    # On one line however narrow the window is, and without anything a shell would run.
    assert 'careerflow vacancies --profession backend-developer --skills "c++, node.js" --fit\n' in capsys.readouterr().out
    assert main(['match', 'java', '--country', 'ru', '--save'], client=site(sent)) == 0
    assert 'careerflow vacancies --profession backend-developer --country ru --fit\n' in capsys.readouterr().out
    assert main(['match', 'java', '--json'], client=site(sent)) == 0
    assert 'vacancies' not in capsys.readouterr().out
