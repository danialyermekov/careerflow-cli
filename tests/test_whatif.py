"""TDD tests for `careerflow whatif`: before/after skill simulator across the full market."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig


def _whatif_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == '/market/vacancies/match' and request.method == 'POST':
        body = json.loads(request.content.decode('utf-8'))
        skills = {str(s).lower() for s in body.get('skills') or []}
        has_pytorch = 'pytorch' in skills
        if not has_pytorch:
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 10,
                    'offset': 0,
                    'counts': {'all': 120, 'exact': 2, 'one': 8, 'almost': 30, 'matched': 40},
                    'items': [
                        {
                            'id': 'v1',
                            'source': 'hh',
                            'source_id': '1',
                            'title': 'Data Analyst',
                            'company': 'Bank A',
                            'location_city': 'almaty',
                            'location_country': 'KZ',
                            'work_format': 'office',
                            'eligibility': 'kz',
                            'published_at': '2026-12-19',
                            'url': 'https://hh.kz/vacancy/1',
                            'skills': ['python', 'sql'],
                            'matched_skills': ['python', 'sql'],
                            'missing_skills': [],
                        },
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'total': 18,
                'offset': 0,
                'counts': {'all': 120, 'exact': 6, 'one': 12, 'almost': 25, 'matched': 43},
                'items': [
                    {
                        'id': 'v1',
                        'source': 'hh',
                        'source_id': '1',
                        'title': 'Data Analyst',
                        'company': 'Bank A',
                        'location_city': 'almaty',
                        'location_country': 'KZ',
                        'work_format': 'office',
                        'eligibility': 'kz',
                        'published_at': '2026-12-19',
                        'url': 'https://hh.kz/vacancy/1',
                        'skills': ['python', 'sql'],
                        'matched_skills': ['python', 'sql'],
                        'missing_skills': [],
                    },
                    {
                        'id': 'v2',
                        'source': 'hh',
                        'source_id': '2',
                        'title': 'ML Engineer [CV]',
                        'company': 'AI Lab',
                        'location_city': 'astana',
                        'location_country': 'KZ',
                        'work_format': 'hybrid',
                        'eligibility': 'kz',
                        'salary_min': 900000,
                        'salary_max': 1300000,
                        'salary_currency': 'KZT',
                        'salary_period': 'month',
                        'published_at': '2026-12-19',
                        'url': 'https://hh.kz/vacancy/2',
                        'skills': ['python', 'sql', 'pytorch'],
                        'matched_skills': ['python', 'sql', 'pytorch'],
                        'missing_skills': [],
                    },
                ],
            },
        )
    return httpx.Response(404)


def test_whatif_computes_deltas_unlocked_vacancies_md_and_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    last_path = tmp_path / 'last_vacancies.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['Python', 'SQL']))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)

    # 1. JSON with +prefix, duplicate already-owned skill (`python`)
    c_json = CareerFlowClient(transport=httpx.MockTransport(_whatif_handler), retries=0)
    assert main_mod.main(['whatif', '+pytorch', 'python', '--profession', 'ds', '--json'], client=c_json) == 0
    data = json.loads(capsys.readouterr().out)
    assert data['added_skills'] == ['PyTorch']
    assert data['already_have'] == ['Python']
    assert data['before']['ready'] == 10
    assert data['after']['ready'] == 18
    assert data['delta']['ready'] == 8
    assert data['delta']['exact'] == 4
    assert len(data['unlocked_vacancies']) == 1
    assert data['unlocked_vacancies'][0]['title'] == 'ML Engineer [CV]'
    assert last_path.is_file()

    # 2. Markdown output
    c_md = CareerFlowClient(transport=httpx.MockTransport(_whatif_handler), retries=0)
    assert main_mod.main(['whatif', 'pytorch', '--md'], client=c_md) == 0
    md = capsys.readouterr().out
    assert 'PyTorch' in md
    assert '+8' in md
    assert 'ML Engineer [CV]' in md

    # 3. Rich terminal output (brackets in title must not crash Rich markup)
    c_rich = CareerFlowClient(transport=httpx.MockTransport(_whatif_handler), retries=0)
    assert main_mod.main(['--no-color', 'whatif', '+pytorch'], client=c_rich) == 0
    out = capsys.readouterr().out
    assert 'PyTorch' in out
    assert 'ML Engineer [CV]' in out
    assert '+8' in out


def test_whatif_errors_when_no_baseline_or_all_already_owned(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    # Empty baseline stack
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=[]))
    c1 = CareerFlowClient(transport=httpx.MockTransport(_whatif_handler), retries=0)
    assert main_mod.main(['whatif', '+pytorch'], client=c1) == 2
    assert 'skills' in capsys.readouterr().out.lower()

    # Every requested skill already in stack
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['Python', 'PyTorch']))
    c2 = CareerFlowClient(transport=httpx.MockTransport(_whatif_handler), retries=0)
    assert main_mod.main(['whatif', '+pytorch'], client=c2) == 2
    assert 'already' in capsys.readouterr().out.lower()


async def test_mcp_what_if_skills_returns_exact_deltas_and_compact_unlocked() -> None:
    from careerflow_cli.mcp_server import _compact_vacancy
    from careerflow_cli.whatif import tool_what_if_skills

    client = CareerFlowClient(transport=httpx.MockTransport(_whatif_handler), retries=0)
    async with client:
        res = await tool_what_if_skills(
            client,
            skills=['python', 'sql'],
            add_skills=['pytorch'],
            profession='ds',
            country='KZ',
            compact_fn=_compact_vacancy,
        )
    assert res['added_skills'] == ['PyTorch']
    assert res['before']['ready'] == 10
    assert res['after']['ready'] == 18
    assert res['delta']['ready'] == 8
    assert res['delta']['exact'] == 4
    assert res['unlocked_count_shown'] == 1
    assert res['unlocked_vacancies'][0]['title'] == 'ML Engineer [CV]'
    assert 'description' not in res['unlocked_vacancies'][0]
