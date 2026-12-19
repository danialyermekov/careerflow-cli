"""Tests for skill alias normalization and soft cross-board vacancy deduplication."""
from __future__ import annotations

import json

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.export import dedupe_vacancies
from careerflow_cli.fit import canonicalize_skill, canonicalize_skills, compute_fit, normalize_skill, parse_skills_csv
from careerflow_cli.main import main


def test_skill_aliases_canonicalize_and_match() -> None:
    assert canonicalize_skill('pg') == 'PostgreSQL'
    assert canonicalize_skill('postgres') == 'PostgreSQL'
    assert canonicalize_skill('sklearn') == 'scikit-learn'
    assert canonicalize_skill('k8s') == 'Kubernetes'
    assert canonicalize_skill('ts') == 'TypeScript'
    assert canonicalize_skill('py') == 'Python'
    assert canonicalize_skill('tf') == 'Terraform'
    assert canonicalize_skill('FastAPI') == 'FastAPI'

    # Deduplicates aliases while preserving order
    assert canonicalize_skills(['pg', 'PostgreSQL', 'sklearn', 'k8s', 'py']) == [
        'PostgreSQL',
        'scikit-learn',
        'Kubernetes',
        'Python',
    ]
    assert parse_skills_csv('pg, sklearn, ts, py') == ['PostgreSQL', 'scikit-learn', 'TypeScript', 'Python']

    assert normalize_skill('c#') != normalize_skill('c++')
    assert normalize_skill('csharp') == normalize_skill('C#')
    assert normalize_skill('cpp') == normalize_skill('C++')

    fit = compute_fit(['Python', 'PostgreSQL', 'scikit-learn', 'Airflow'], ['py', 'pg', 'sklearn'])
    assert fit.matched == 3
    assert fit.total == 4
    assert fit.missing == ('Airflow',)


def test_dedupe_vacancies_collapses_cross_posts_and_picks_richest() -> None:
    hh_item = {
        'id': '1',
        'title': 'Senior Data Scientist',
        'company': 'ТОО Kaspi Bank',
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/1',
        'location_country': 'KZ',
        'skills': ['Python'],
        'published_at': '2026-12-18T10:00:00+00:00',
    }
    fh_item = {
        'id': '2',
        'title': 'Senior Data Scientist!',
        'company': 'Kaspi Bank',
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/2',
        'location_country': 'KZ',
        'salary_min': 1200000,
        'salary_currency': 'KZT',
        'skills': ['Python', 'SQL', 'PyTorch'],
        'published_at': '2026-12-18T12:00:00+00:00',
    }
    distinct_item = {
        'id': '3',
        'title': 'ML Engineer',
        'company': 'Kolesa Group',
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/3',
        'location_country': 'KZ',
    }
    nameless_1 = {'id': '4', 'title': 'Backend Dev', 'company': '', 'source': 'hh', 'url': 'https://hh.kz/vacancy/4'}
    nameless_2 = {'id': '5', 'title': 'Backend Dev', 'company': '', 'source': 'freehire', 'url': 'https://freehire.me/5'}

    deduped, merged = dedupe_vacancies([hh_item, fh_item, distinct_item, nameless_1, nameless_2], country='kz')
    assert merged == 1
    assert len(deduped) == 4
    # Keeps richest card (freehire with salary + 3 skills) and records also_on=['hh.kz']
    assert deduped[0]['source'] == 'freehire'
    assert deduped[0]['also_on'] == ['hh.kz']
    # Never mutates original dict
    assert 'also_on' not in fh_item
    # Empty company items are never falsely merged
    assert len([x for x in deduped if x['title'] == 'Backend Dev']) == 2


def test_dedupe_does_not_merge_different_cities_or_work_formats() -> None:
    astana_office = {
        'id': '1',
        'title': 'Data Scientist',
        'company': 'Kaspi Bank',
        'location_city': 'astana',
        'work_format': 'office',
        'source': 'hh',
        'url': 'https://hh.kz/vacancy/1',
    }
    almaty_office = {
        'id': '2',
        'title': 'Data Scientist',
        'company': 'Kaspi Bank',
        'location_city': 'almaty',
        'work_format': 'office',
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/2',
    }
    astana_hybrid = {
        'id': '3',
        'title': 'Data Scientist',
        'company': 'Kaspi Bank',
        'location_city': 'astana',
        'work_format': 'hybrid',
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/3',
    }
    astana_office_dup = {
        'id': '4',
        'title': 'Data Scientist',
        'company': 'ТОО Kaspi Bank',
        'location_city': 'astana',
        'work_format': 'office',
        'source': 'freehire',
        'url': 'https://freehire.me/jobs/4',
    }

    deduped, merged = dedupe_vacancies([astana_office, almaty_office, astana_hybrid, astana_office_dup])
    assert merged == 1
    assert len(deduped) == 3
    cities_and_fmts = {(i['location_city'], i['work_format']) for i in deduped}
    assert cities_and_fmts == {('astana', 'office'), ('almaty', 'office'), ('astana', 'hybrid')}
    merged_item = next(i for i in deduped if i['location_city'] == 'astana' and i['work_format'] == 'office')
    assert merged_item['also_on'] == ['hh.kz']


def test_cli_vacancies_dedupe_flag_json_and_table(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: object,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))

    items = [
        {
            'id': '1',
            'title': 'Data Scientist',
            'company': 'Acme LLC',
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/1',
            'location_country': 'KZ',
            'skills': ['Python', 'PostgreSQL'],
        },
        {
            'id': '2',
            'title': 'Data Scientist',
            'company': 'Acme',
            'source': 'freehire',
            'url': 'https://freehire.me/jobs/2',
            'location_country': 'KZ',
            'salary_min': 900000,
            'salary_currency': 'KZT',
            'skills': ['Python', 'PostgreSQL', 'scikit-learn'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 2, 'offset': 0, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient(base_url='https://careerflow.live', transport=httpx.MockTransport(handler))
    rc = main(['vacancies', '--dedupe', '--skills', 'py, pg, sklearn', '--json'], client=client)
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload['items']) == 1
    assert payload['items'][0]['also_on'] == ['hh.kz']
    assert payload['items'][0]['fit']['matched'] == 3

    # Table view shows combined sources (`freehire.me + hh.kz`)
    rc2 = main(['--no-color', 'vacancies', '--dedupe'], client=client)
    assert rc2 == 0
    out_table = capsys.readouterr().out
    assert 'freehire.me + hh.kz' in out_table
