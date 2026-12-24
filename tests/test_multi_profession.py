"""Tests for multi-profession filtering across vacancies, searches, digest, me, roi, companies, and cities."""
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.professions import (
    ProfessionNotFoundError,
    format_professions,
    profession_value,
    resolve_professions,
)
from careerflow_cli.searches import load_searches

DS_ITEMS: list[dict[str, Any]] = [
    {
        'title': 'Junior Data Scientist',
        'company': 'Kaspi.kz',
        'url': 'https://hh.kz/vacancy/2001',
        'source': 'hh',
        'source_id': 'hh-2001',
        'location_country': 'KZ',
        'location_city': 'astana',
        'work_format': 'hybrid',
        'published_at': '2026-12-18T10:00:00+00:00',
        'salary_min': 600000,
        'salary_currency': 'KZT',
        'skills': ['python', 'sql', 'scikit-learn'],
    },
    # Shared posting appearing in both DS and ML feeds (must be deduplicated).
    {
        'title': 'DS / ML Engineer',
        'company': 'Kolesa',
        'url': 'https://hh.kz/vacancy/2002',
        'source': 'hh',
        'source_id': 'hh-2002',
        'location_country': 'KZ',
        'location_city': 'astana',
        'work_format': 'office',
        'published_at': '2026-12-17T10:00:00+00:00',
        'salary_min': 900000,
        'salary_currency': 'KZT',
        'skills': ['python', 'sql', 'pytorch', 'docker'],
    },
]

ML_ITEMS: list[dict[str, Any]] = [
    DS_ITEMS[1],
    {
        'title': 'ML Engineer (NLP)',
        'company': 'Freedom',
        'url': 'https://hh.kz/vacancy/2003',
        'source': 'hh',
        'source_id': 'hh-2003',
        'location_country': 'KZ',
        'location_city': 'astana',
        'work_format': 'remote',
        'published_at': '2026-12-18T12:00:00+00:00',
        'salary_min': 1100000,
        'salary_currency': 'KZT',
        'skills': ['python', 'pytorch', 'docker', 'kubernetes', 'airflow'],
    },
]


def _make_mock_client(recorded: list[dict[str, str]]) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/companies':
            recorded.append(dict(request.url.params))
            ds = request.url.params.get('profession') == 'Data Scientist'
            return httpx.Response(200, json={'country': 'KZ', 'total': 20, 'items': [
                {'company': 'Kaspi.kz', 'open': 5 if ds else 4, 'with_salary': 1, 'top_skills': ['python', 'sql' if ds else 'pytorch'], 'sources': ['hh']},
                {'company': 'Kolesa', 'open': 8 if ds else 0, 'with_salary': 0, 'top_skills': [], 'sources': ['freehire']}]})
        if request.url.path == '/market/vacancies':
            params = dict(request.url.params)
            recorded.append(params)
            prof = params.get('profession')
            if prof == 'Data Scientist':
                return httpx.Response(200, json={'total': len(DS_ITEMS), 'offset': 0, 'items': DS_ITEMS})
            if prof == 'Machine Learning Engineer':
                return httpx.Response(200, json={'total': len(ML_ITEMS), 'offset': 0, 'items': ML_ITEMS})
            return httpx.Response(200, json={'total': 0, 'offset': 0, 'items': []})
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-18',
                    'snapshot': {'open': 100, 'country': 60, 'remote': 40, 'sources': {'hh': 60}},
                    'series': [{'day': '2026-12-18', 'open': 100, 'new': 5}],
                },
            )
        return httpx.Response(404)

    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))


def test_resolve_professions_parsing_and_formatting() -> None:
    assert resolve_professions(None) == []
    assert resolve_professions('ds') == ['Data Scientist']
    assert resolve_professions(['ds', 'ml']) == ['Data Scientist', 'Machine Learning Engineer']
    assert resolve_professions(['ds,ml', 'Data Scientist; de']) == [
        'Data Scientist',
        'Machine Learning Engineer',
        'Data Engineer',
    ]
    assert profession_value([]) is None
    assert profession_value(['Data Scientist']) == 'Data Scientist'
    assert profession_value(['Data Scientist', 'Machine Learning Engineer']) == [
        'Data Scientist',
        'Machine Learning Engineer',
    ]
    assert format_professions(['Data Scientist', 'Machine Learning Engineer'], 'en') == (
        'Data Scientist + Machine Learning Engineer'
    )
    with pytest.raises(ProfessionNotFoundError):
        resolve_professions(['ds', 'not-a-role'])


def test_vacancies_multi_profession_forms_dedup_and_fit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    # 1. Exact user syntax: `--profession ds ml --city astana --fit --missing-max 2`
    recorded: list[dict[str, str]] = []
    client = _make_mock_client(recorded)
    rc = main(
        ['vacancies', '--profession', 'ds', 'ml', '--city', 'astana', '--fit', '--missing-max', '2', '--json'],
        client=client,
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    profs_requested = {p['profession'] for p in recorded}
    assert profs_requested == {'Data Scientist', 'Machine Learning Engineer'}
    assert all(p['city'] == 'astana' for p in recorded)
    # 3 unique vacancies total (hh-2002 deduplicated), filtered to missing <= 2 -> hh-2001 (1 missing) & hh-2002 (2 missing)
    assert payload['total'] == 3
    ids = [item['source_id'] for item in payload['items']]
    assert ids == ['hh-2001', 'hh-2002']

    # 2. Comma-separated `--profession ds,ml`
    recorded2: list[dict[str, str]] = []
    client2 = _make_mock_client(recorded2)
    assert main(['vacancies', '--profession', 'ds,ml', '--json'], client=client2) == 0
    payload2 = json.loads(capsys.readouterr().out)
    assert {p['profession'] for p in recorded2} == {'Data Scientist', 'Machine Learning Engineer'}
    assert len(payload2['items']) == 3

    # 3. Repeated flag `--profession ds --profession ml`
    recorded3: list[dict[str, str]] = []
    client3 = _make_mock_client(recorded3)
    assert main(['vacancies', '--profession', 'ds', '--profession', 'ml', '--json'], client=client3) == 0
    payload3 = json.loads(capsys.readouterr().out)
    assert {p['profession'] for p in recorded3} == {'Data Scientist', 'Machine Learning Engineer'}
    assert len(payload3['items']) == 3


def test_saved_search_new_and_digest_with_multi_profession(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_file)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    recorded: list[dict[str, str]] = []
    client = _make_mock_client(recorded)

    # Save multi-profession search and legacy single-profession search.
    assert main(['search', 'save', 'ds-ml', '--profession', 'ds', 'ml', '--city', 'astana'], client=client) == 0
    out_save = capsys.readouterr().out
    assert 'Data Scientist + Machine Learning Engineer' in out_save

    assert main(['search', 'save', 'ds-only', '--profession', 'ds'], client=client) == 0
    capsys.readouterr()

    saved = load_searches(path=searches_file)
    assert saved['ds-ml']['profession'] == ['Data Scientist', 'Machine Learning Engineer']
    assert saved['ds-only']['profession'] == 'Data Scientist'

    # Digest peeks both saved searches without crashing.
    assert main(['digest', '--json'], client=client) == 0
    dig = json.loads(capsys.readouterr().out)
    by_name = {s['name']: s['new_count'] for s in dig['searches']}
    assert by_name['ds-ml'] == 3
    assert by_name['ds-only'] == 2

    # `careerflow new ds-ml --json` returns all 3 deduplicated items.
    assert main(['new', 'ds-ml', '--json'], client=client) == 0
    new_payload = json.loads(capsys.readouterr().out)
    assert new_payload['new_count'] == 3


def test_me_roi_companies_and_cities_support_multi_profession(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    # `careerflow me --profession ds ml --json`
    rec_me: list[dict[str, str]] = []
    assert main(['me', '--profession', 'ds', 'ml', '--json'], client=_make_mock_client(rec_me)) == 0
    me_data = json.loads(capsys.readouterr().out)
    assert me_data['scope']['profession'] == ['Data Scientist', 'Machine Learning Engineer']
    assert me_data['scanned'] == 3

    # `careerflow roi ds ml --json`
    rec_roi: list[dict[str, str]] = []
    assert main(['roi', 'ds', 'ml', '--json'], client=_make_mock_client(rec_roi)) == 0
    roi_data = json.loads(capsys.readouterr().out)
    assert roi_data['scope']['profession'] == ['Data Scientist', 'Machine Learning Engineer']
    assert roi_data['scanned'] == 3

    # `careerflow companies ds ml --json`
    rec_comp: list[dict[str, str]] = []
    assert main(['companies', 'ds', 'ml', '--json'], client=_make_mock_client(rec_comp)) == 0
    comp_data = json.loads(capsys.readouterr().out)
    assert comp_data['profession'] == ['Data Scientist', 'Machine Learning Engineer']
    assert comp_data['total'] == 40
    assert [(c['company'], c['open']) for c in comp_data['companies']] == [('Kaspi.kz', 9), ('Kolesa', 8)]
    assert comp_data['companies'][0]['top_skills'] == ['Python', 'SQL', 'PyTorch']
    assert {params['limit'] for params in rec_comp} == {'50'}  # a company in both lists needs both whole counts

    # `careerflow cities ds ml --json`
    rec_cit: list[dict[str, str]] = []
    assert main(['cities', 'ds', 'ml', '--json'], client=_make_mock_client(rec_cit)) == 0
    cit_data = json.loads(capsys.readouterr().out)
    assert cit_data['profession'] == ['Data Scientist', 'Machine Learning Engineer']
    assert cit_data['scanned'] == 3
