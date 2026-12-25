"""Files in the config directory are never lost, and a request that may have changed something is not sent twice."""
import asyncio
import io
import json
import os
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.config import UserConfig, load_config, save_config
from careerflow_cli.export import parse_since
from careerflow_cli.searches import load_searches, save_search
from careerflow_cli.seen_store import mark_seen
from careerflow_cli.storage import write_text_atomic
from careerflow_cli.trends import enough_history


def test_damaged_files_are_kept_before_anything_writes_over_them(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    searches = tmp_path / 'searches.json'
    searches.write_text('{"a": {"country": "kz"}, "b": {"cou', encoding='utf-8')
    save_search('c', {'country': 'kz'}, path=searches)
    assert list(load_searches(path=searches)) == ['c']
    assert (tmp_path / 'searches.json.bak').read_text(encoding='utf-8').startswith('{"a"')
    assert 'searches.json.bak' in capsys.readouterr().err

    config = tmp_path / 'config.toml'
    config.write_text('lang = "ru"\nskills = ["python", ', encoding='utf-8')
    assert load_config(config) == UserConfig()
    save_config(UserConfig(lang='kk'), config)
    assert 'python' in (tmp_path / 'config.toml.bak').read_text(encoding='utf-8')

    seen = tmp_path / 'agent_seen.json'
    seen.write_text('[1, 2', encoding='utf-8')
    assert mark_seen(['https://hh.kz/vacancy/1'], path=seen) == (1, 1)
    assert (tmp_path / 'agent_seen.json.bak').read_text(encoding='utf-8') == '[1, 2'


def test_config_values_survive_a_round_trip(tmp_path: Path) -> None:
    cfg = UserConfig(lang='ru', skills=['C++', 'say "hi"', 'back\\slash', 'два\nслова'])
    assert load_config(save_config(cfg, tmp_path / 'config.toml')) == cfg


def test_an_interrupted_write_leaves_the_old_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / 'searches.json'
    target.write_text('old', encoding='utf-8')

    def fail(*args: object) -> None:
        raise OSError('disk full')
    monkeypatch.setattr(os, 'replace', fail)
    with pytest.raises(OSError, match='disk full'):
        write_text_atomic(target, 'new')
    assert target.read_text(encoding='utf-8') == 'old' and list(tmp_path.iterdir()) == [target]


@pytest.mark.skipif(sys.platform == 'win32', reason='symlinks need rights on Windows')
def test_a_linked_file_stays_a_link(tmp_path: Path) -> None:
    real, link = tmp_path / 'dotfiles.toml', tmp_path / 'config.toml'
    real.write_text('', encoding='utf-8')
    link.symlink_to(real)
    save_config(UserConfig(lang='ru'), link)
    assert link.is_symlink() and 'ru' in real.read_text(encoding='utf-8')


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', [httpx.ReadTimeout('slow'), httpx.RemoteProtocolError('gone'), 502])
async def test_an_application_is_not_sent_twice(failure: Exception | int) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.method)
        if isinstance(failure, int):
            return httpx.Response(failure)
        raise failure
    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=2, retry_delay=0) as client:
        with pytest.raises(ApiError) as caught:
            await client.add_application({'title': 'DA', 'company': 'Kaspi'})
        assert caught.value.kind == 'unconfirmed' and sent == ['POST']
        with pytest.raises(ApiError):
            await client.market_vacancies_match(skills=['sql'])
        assert len(sent) == 4  # reading is repeated


@pytest.mark.asyncio
async def test_an_application_that_never_left_is_sent_again() -> None:
    sent: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(1)
        if len(sent) == 1:
            raise httpx.ConnectError('no network')
        return httpx.Response(201, json={'id': '1'})
    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=2, retry_delay=0) as client:
        assert await client.add_application({'title': 'DA'}) == ({'id': '1'}, True)


def test_since_has_a_longest_period() -> None:
    assert parse_since('52w') == timedelta(weeks=52)
    for raw in ('99999999999d', '366d', '53w'):
        with pytest.raises(ValueError, match='365d'):
            parse_since(raw)


@pytest.mark.parametrize(('comparable', 'days', 'enough'), [(30, 30, True), (27, 30, True), (26, 30, False), (6, 7, True), (5, 7, False), (81, 90, True)])
def test_one_missed_collection_in_ten_days_does_not_hide_a_trend(comparable: int, days: int, enough: bool) -> None:
    assert enough_history(comparable, days) is enough


@pytest.mark.skipif(sys.platform == 'win32', reason='no SIGPIPE semantics on Windows')
def test_a_closed_pipe_ends_without_a_traceback(tmp_path: Path) -> None:
    script = (
        'import httpx, sys\n'
        'from careerflow_cli.api import CareerFlowClient\n'
        'from careerflow_cli.main import main\n'
        "items = [{'title': 'x' * 200, 'source': 'hh', 'source_id': str(n)} for n in range(200)]\n"
        "answer = lambda request: httpx.Response(200, json={'total': 200, 'items': items})\n"
        "sys.exit(main(['vacancies', '--json', '--limit', '50'], client=CareerFlowClient(transport=httpx.MockTransport(answer))))\n"
    )
    env = {**os.environ, 'XDG_CONFIG_HOME': str(tmp_path), 'CAREERFLOW_NO_UPDATE_CHECK': '1'}
    process = subprocess.Popen([sys.executable, '-c', script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    assert process.stdout is not None and process.stderr is not None
    process.stdout.read(1)
    process.stdout.close()
    errors = process.stderr.read().decode()
    process.stderr.close()
    process.wait(timeout=30)
    assert 'Traceback' not in errors and 'BrokenPipe' not in errors


def test_match_names_the_skills_it_did_not_recognise(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from careerflow_cli.main import main
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    unknown: list[str] = []

    def client() -> CareerFlowClient:
        return CareerFlowClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={
            'final_scores': {'Data Analyst': 0.5}, 'top_profession': 'Data Analyst', 'unrecognized_skills': unknown})))
    assert main(['match', 'python'], client=client()) == 0
    assert 'recognised' not in capsys.readouterr().out
    unknown.append('asdkjhasd')
    assert main(['match', 'python, asdkjhasd'], client=client()) == 0
    out = capsys.readouterr().out
    assert 'left out of the match: asdkjhasd' in out and 'None of these' not in out
    assert main(['match', 'asdkjhasd', '--json'], client=client()) == 0
    assert json.loads(capsys.readouterr().out)['unrecognized_skills'] == ['asdkjhasd']
    assert main(['match', 'asdkjhasd'], client=client()) == 0
    assert 'None of these skills was recognised' in ' '.join(capsys.readouterr().out.split())


@pytest.mark.asyncio
async def test_a_slow_server_is_mentioned_once_per_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    from rich.console import Console

    from careerflow_cli import api
    from careerflow_cli.main import _SpinnerTracker
    monkeypatch.setattr(api, 'SLOW_AFTER', 0.01)
    console = Console(record=True, width=200, file=io.StringIO())
    waiting = _SpinnerTracker(console, 'Waiting')
    calls = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return httpx.Response(503 if calls <= 2 else 200, json={})

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=2, retry_delay=0,
                                on_slow=lambda *attempt: waiting.slow('attempt {attempt} of {attempts}', *attempt)) as client:
        await asyncio.gather(client.market_history(), client.market_salaries('Data Analyst'))
    assert console.export_text().splitlines() == ['attempt 1 of 3', 'attempt 2 of 3']


def test_timeout_flag_gives_up_after_one_attempt(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from careerflow_cli import main as cli
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    made: list[dict[str, object]] = []

    class Client(CareerFlowClient):
        def __init__(self, **kwargs: object) -> None:
            made.append(kwargs)
            super().__init__(transport=httpx.MockTransport(lambda request: httpx.Response(200, json={'total': 0, 'items': [], 'cities': []})), retries=0)
    monkeypatch.setattr(cli, 'CareerFlowClient', Client)
    cli.main(['--timeout', '10', 'cities', '--json'])
    assert (made[0]['timeout'], made[0]['retries']) == (10.0, 0)
    cli.main(['cities', '--json'])
    assert 'timeout' not in made[1]
    with pytest.raises(SystemExit):
        cli.main(['--timeout', '0', 'cities'])


def test_match_asks_about_a_misspelling_and_ranks_on_the_market_of_the_settings(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    from careerflow_cli.main import main
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', country='ru'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    sent: list[dict[str, object]] = []
    fit = {'Data Analyst': 0.4}

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={
            'final_scores': {'Data Analyst': 0.5}, 'skill_scores': fit, 'top_profession': 'Data Analyst',
            'unrecognized_skills': ['raect'], 'skill_suggestions': {'raect': 'react.js'}})

    def client() -> CareerFlowClient:
        return CareerFlowClient(transport=httpx.MockTransport(answer))
    assert main(['match', 'python, raect'], client=client()) == 0
    out = ' '.join(capsys.readouterr().out.split())
    assert 'left out of the match: raect (perhaps React)' in out and 'Russia' in out and 'rare in open vacancies' not in out
    fit['Data Analyst'] = 0
    assert main(['match', 'python, raect', '--country', 'kz'], client=client()) == 0
    assert 'rare in open vacancies' in ' '.join(capsys.readouterr().out.split())
    assert [body['country'] for body in sent] == ['RU', 'KZ']
