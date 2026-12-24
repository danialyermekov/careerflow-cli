"""Tests for `careerflow roi` marginal skill impact command."""
import csv
import io
import json

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.roi import compute_skill_roi

VACANCIES = [
    # Already 100% matched
    {'id': '1', 'skills': ['python', 'sql'], 'salary_min': 500000, 'salary_max': 500000, 'salary_currency': 'KZT'},
    # Missing 1 skill (docker) -> +1 exact
    {'id': '2', 'skills': ['python', 'sql', 'docker'], 'salary_min': 800000, 'salary_max': 1000000, 'salary_currency': 'KZT'},
    # Missing 2 skills (docker, airflow) -> both get +1 ready
    {'id': '3', 'skills': ['python', 'sql', 'docker', 'airflow'], 'salary_min': 1000000, 'salary_max': 1200000, 'salary_currency': 'KZT'},
    # Missing 2 skills (docker, kubernetes) -> docker gets +2 ready total!
    {'id': '4', 'skills': ['python', 'docker', 'kubernetes'], 'salary_min': 48000, 'salary_max': 72000, 'salary_currency': 'USD', 'salary_period': 'year'},
    # Missing 3 skills (spark, kafka, scala) -> 0 ready unlock, demand=1 each
    {'id': '5', 'skills': ['python', 'spark', 'kafka', 'scala']},
]


def test_compute_skill_roi_ranking_and_salaries() -> None:
    res = compute_skill_roi(VACANCIES, ['python', 'sql'], top=5)
    assert res['with_skills'] == 5
    assert res['exact_now'] == 1
    assert res['ready_now'] == 2  # id 1 (0 missing) + id 2 (1 missing)

    top_skill = res['skills'][0]
    assert top_skill['skill'] == 'Docker'
    assert top_skill['unlocks_ready'] == 2  # id 3, id 4
    assert top_skill['unlocks_exact'] == 1  # id 2
    assert top_skill['demand'] == 3
    assert top_skill['share_pct'] == 60.0
    assert top_skill['medians'] == [
        {'currency': 'KZT', 'median': 1000000, 'count': 2},
        {'currency': 'USD', 'median': 5000, 'count': 1},
    ]


def test_cli_roi_json_csv_md_and_ru_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru', skills=['python', 'sql']))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(VACANCIES), 'items': VACANCIES})
        return httpx.Response(404)

    # JSON
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['roi', 'ds', '--json'], client=client) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['scope']['profession'] == 'Data Scientist'
    assert payload['skills'][0]['skill'] == 'Docker'

    # CSV
    client_csv = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['roi', '--csv'], client=client_csv) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert rows[0]['skill'] == 'Docker'
    assert rows[0]['unlocks_ready'] == '2'

    # MD
    client_md = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['roi', '--md'], client=client_md) == 0
    md = capsys.readouterr().out
    assert '| # | Навык |' in md
    assert '| 1 | Docker | +2 | +1 |' in md

    # Russian Rich output
    client_ru = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main(['--lang', 'ru', 'roi', 'ds'], client=client_ru) == 0
    out_ru = capsys.readouterr().out
    assert 'ROI навыков' in out_ru
    assert 'Docker' in out_ru

    # Missing skills -> exit code 2
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=[]))
    assert main(['roi'], client=client_ru) == 2
