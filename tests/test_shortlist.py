"""TDD tests for `careerflow save` and `careerflow saved`: local vacancy shortlist without login."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.config import UserConfig
from careerflow_cli.vacancies_store import save_last_vacancies


def _sample_vacancies() -> list[dict[str, object]]:
    return [
        {
            'id': 'v1',
            'source': 'hh',
            'source_id': '101',
            'title': 'Data Scientist [NLP]',
            'company': 'Kaspi',
            'location_city': 'almaty',
            'location_country': 'KZ',
            'work_format': 'office',
            'salary_min': 900000,
            'salary_max': 1200000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': '2026-12-19',
            'url': 'https://hh.kz/vacancy/101',
            'skills': ['python', 'sql'],
        },
        {
            'id': 'v2',
            'source': 'freehire',
            'source_id': '202',
            'title': 'ML Engineer',
            'company': 'RemoteAI',
            'location_country': None,
            'is_remote': True,
            'work_format': 'remote',
            'published_at': '2026-12-18',
            'url': 'https://freehire.me/jobs/202',
            'skills': ['python', 'pytorch'],
        },
        {
            'id': 'v3',
            'source': 'hh',
            'source_id': '303',
            'title': 'Backend Engineer',
            'company': 'Kolesa',
            'location_city': 'astana',
            'location_country': 'KZ',
            'work_format': 'hybrid',
            'published_at': '2026-12-17',
            'url': 'https://hh.kz/vacancy/303',
            'skills': ['go', 'postgresql'],
        },
    ]


def test_save_and_saved_full_local_workflow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir()
    last_path = cfg_dir / 'last_vacancies.json'
    shortlist_file = cfg_dir / 'shortlist.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.shortlist.shortlist_path', lambda: shortlist_file)

    save_last_vacancies(_sample_vacancies())

    # 1. Save range + single index with note (dedupes duplicates)
    assert main_mod.main(['save', '1-2', '1', '--note', 'strong fit', '--json']) == 0
    res = json.loads(capsys.readouterr().out)
    assert res['added'] == 2
    assert res['total'] == 2
    assert shortlist_file.is_file()

    # 2. Save a raw URL directly without needing last_vacancies
    assert main_mod.main(['save', 'https://hh.kz/vacancy/999', '--note', 'from telegram', '--json']) == 0
    res_url = json.loads(capsys.readouterr().out)
    assert res_url['added'] == 1
    assert res_url['total'] == 3

    # 3. `saved` renders Rich table safely (brackets in title) and refreshes last_vacancies.json
    assert main_mod.main(['--no-color', 'saved']) == 0
    out = capsys.readouterr().out
    assert 'Data Scientist [NLP]' in out
    assert 'strong fit' in out
    assert 'from telegram' in out

    # 4. Export shortlist to Markdown file
    md_file = tmp_path / 'picks.md'
    assert main_mod.main(['saved', '-o', str(md_file)]) == 0
    capsys.readouterr()
    md_text = md_file.read_text(encoding='utf-8')
    assert 'Data Scientist [NLP]' in md_text
    assert 'ML Engineer' in md_text

    # 5. Remove item #2 and verify remaining count via JSON
    assert main_mod.main(['saved', 'rm', '2', '--json']) == 0
    rm_res = json.loads(capsys.readouterr().out)
    assert rm_res['removed'] == 1
    assert rm_res['remaining'] == 2

    # 6. Clear all
    assert main_mod.main(['saved', 'clear', '--json']) == 0
    clr_res = json.loads(capsys.readouterr().out)
    assert clr_res['cleared'] == 2
    assert clr_res['remaining'] == 0


def test_save_invalid_index_returns_exit_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cfg_dir = tmp_path / 'cfg'
    cfg_dir.mkdir()
    last_path = cfg_dir / 'last_vacancies.json'
    shortlist_file = cfg_dir / 'shortlist.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.shortlist.shortlist_path', lambda: shortlist_file)

    save_last_vacancies(_sample_vacancies()[:1])
    assert main_mod.main(['save', '5']) == 2
    err = capsys.readouterr().out
    assert '5' in err
