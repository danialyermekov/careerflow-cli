"""Tests for `whoami` active skills display and `config --add-skills/--rm-skills/--sync-skills/--json`."""
import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig, load_config, save_config
from careerflow_cli.main import main


def test_whoami_displays_account_or_config_skills_and_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru', skills=['excel', 'sql']))

    def handler_with_profile(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/account':
            return httpx.Response(200, json={'id': '11112222-aaaa', 'display_name': 'Danial'})
        if request.url.path == '/telegram/link/status':
            return httpx.Response(200, json={'linked': True, 'available': True})
        if request.url.path == '/recommendation/history':
            return httpx.Response(200, json={'items': [{'results': {'_formData': {'skills': ['python', 'sql', 'docker']}}}]})
        return httpx.Response(404)

    # Signed in with account skills -> prefers account over config.toml
    client = CareerFlowClient(token='cf_cli_tok', transport=httpx.MockTransport(handler_with_profile), retries=0)
    assert main(['whoami'], client=client) == 0
    out = capsys.readouterr().out
    assert 'Навыки' in out
    assert 'Python, SQL, Docker' in out
    assert 'из аккаунта' in out

    assert main(['whoami', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['skills'] == ['python', 'sql', 'docker']
    assert payload['skills_source'] == 'account'

    # Signed out with config.toml skills -> still returns 1 and shows local skills
    client_anon = CareerFlowClient(transport=httpx.MockTransport(handler_with_profile), retries=0)
    assert main(['whoami'], client=client_anon) == 1
    out_anon = capsys.readouterr().out
    assert 'Excel, SQL' in out_anon
    assert 'из config.toml' in out_anon


def test_config_add_remove_sync_skills_and_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    cfg_file = tmp_path / 'config.toml'
    monkeypatch.setattr('careerflow_cli.config.config_path', lambda: cfg_file)
    monkeypatch.setattr('careerflow_cli.main.config_path', lambda: cfg_file)
    save_config(UserConfig(lang='en', skills=['python', 'sql']))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/recommendation/history':
            return httpx.Response(200, json={'items': [{'results': {'_formData': {'skills': ['python', 'pytorch', 'mlflow']}}}]})
        return httpx.Response(404)

    anon = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    # --add-skills deduplicates case-insensitively
    assert main(['config', '--add-skills', 'Python, docker, airflow', '--json'], client=anon) == 0
    added = json.loads(capsys.readouterr().out)
    assert added['skills'] == ['python', 'sql', 'docker', 'airflow']

    # --rm-skills removes cleanly
    assert main(['config', '--rm-skills', 'SQL, airflow', '--json'], client=anon) == 0
    removed = json.loads(capsys.readouterr().out)
    assert removed['skills'] == ['python', 'docker']
    assert load_config().skills == ['python', 'docker']

    # --sync-skills requires login when anonymous
    assert main(['config', '--sync-skills'], client=anon) == 2
    capsys.readouterr()

    # --sync-skills copies account skills into config.toml when signed in
    authed = CareerFlowClient(token='cf_cli_tok', transport=httpx.MockTransport(handler), retries=0)
    assert main(['config', '--sync-skills'], client=authed) == 0
    sync_out = capsys.readouterr().out
    assert 'Synced 3 skills' in sync_out
    assert load_config().skills == ['python', 'pytorch', 'mlflow']
