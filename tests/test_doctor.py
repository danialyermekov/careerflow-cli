"""Tests for `careerflow doctor` self-diagnostics command."""
import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.updater import InstallMethod


def test_doctor_healthy_unauthenticated_and_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru', skills=['python', 'sql']))
    monkeypatch.setattr('careerflow_cli.doctor.config_path', lambda: tmp_path / 'config.toml')
    monkeypatch.setattr('careerflow_cli.doctor.load_searches', lambda: {'da-kz': {'profession': 'Data Analyst'}})
    monkeypatch.setattr('careerflow_cli.doctor.load_last_vacancies', lambda: [{'id': '1'}, {'id': '2'}])
    monkeypatch.setattr(
        'careerflow_cli.doctor.detect_install_method',
        lambda: InstallMethod('uv', ('uv', 'tool', 'upgrade', 'careerflow-cli'), 'uv tool upgrade careerflow-cli'),
    )
    monkeypatch.setattr('careerflow_cli.doctor._mcp_installed', lambda: False)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'updated': '2026-12-18', 'snapshot': {'open': 3020}})
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={'total': 3020, 'items': [{'id': '1', 'eligibility': 'kz', 'location_city': 'almaty', 'work_format': 'office'}]},
            )
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['doctor', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['ok'] is True
    assert payload['cli']['install_method'] == 'uv'
    assert payload['cli']['mcp_extra'] is False
    assert payload['api']['ok'] is True
    assert payload['api']['open_vacancies'] == 3020
    assert payload['api']['features'] == {'eligibility': True, 'location_city': True, 'work_format': True}
    assert payload['auth']['status'] == 'not_signed_in'
    assert payload['config']['saved_skills_count'] == 2
    assert payload['config']['saved_searches_count'] == 1
    assert payload['config']['last_vacancies_count'] == 2

    # Russian Rich panel output
    client_ru = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['--lang', 'ru', 'doctor'], client=client_ru) == 0
    out_ru = capsys.readouterr().out
    assert 'Диагностика CareerFlow' in out_ru
    assert 'открыто: 3 020' in out_ru
    assert 'вход не выполнен' in out_ru


def test_doctor_authenticated_never_leaks_token_or_email(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.doctor.config_path', lambda: tmp_path / 'config.toml')
    monkeypatch.setattr('careerflow_cli.doctor.load_searches', dict)
    monkeypatch.setattr('careerflow_cli.doctor.load_last_vacancies', list)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'updated': '2026-12-18', 'snapshot': {'open': 100}})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 100, 'items': []})
        if request.url.path == '/account':
            return httpx.Response(
                200,
                json={'display_name': 'Danial', 'email': 'secret@example.com', 'telegram': {'linked': True}},
            )
        return httpx.Response(404)

    client = CareerFlowClient(token='cf_cli_super_secret_token_value', transport=httpx.MockTransport(handler), retries=0)
    assert main(['doctor'], client=client) == 0
    out = capsys.readouterr().out
    assert 'Danial' in out
    assert 'Telegram linked' in out
    assert 'secret@example.com' not in out
    assert 'cf_cli_super_secret_token_value' not in out


def test_doctor_returns_exit_1_when_api_unreachable_or_token_expired(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.doctor.config_path', lambda: tmp_path / 'config.toml')
    monkeypatch.setattr('careerflow_cli.doctor.load_searches', dict)
    monkeypatch.setattr('careerflow_cli.doctor.load_last_vacancies', list)

    def down_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('connection refused', request=request)

    client_down = CareerFlowClient(transport=httpx.MockTransport(down_handler), retries=0)
    assert main(['doctor', '--json'], client=client_down) == 1
    down_payload = json.loads(capsys.readouterr().out)
    assert down_payload['ok'] is False
    assert down_payload['api']['ok'] is False

    def expired_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'updated': '2026-12-18', 'snapshot': {'open': 10}})
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 10, 'items': []})
        if request.url.path == '/account':
            return httpx.Response(401, json={'detail': 'Unauthorized'})
        return httpx.Response(404)

    client_exp = CareerFlowClient(token='cf_cli_expired', transport=httpx.MockTransport(expired_handler), retries=0)
    assert main(['doctor', '--json'], client=client_exp) == 1
    exp_payload = json.loads(capsys.readouterr().out)
    assert exp_payload['ok'] is False
    assert exp_payload['auth']['status'] == 'expired'
