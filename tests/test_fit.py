"""Tests for vacancy skill-fit calculation, `--skills`, `--fit`, `--missing-max`, and TUI Fit column."""
import json
from pathlib import Path

import httpx
import pytest
from textual.widgets import DataTable, Static

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.fit import compute_fit
from careerflow_cli.main import main

VACANCIES_POOL = [
    {
        'title': 'Senior ML Engineer',
        'company': 'Alpha',
        'url': 'https://hh.kz/vacancy/1',
        'source': 'hh',
        'source_id': 'hh-1',
        'location_country': 'KZ',
        'skills': ['python', 'sql', 'pytorch', 'docker', 'kubernetes'],
    },
    {
        'title': 'Data Analyst',
        'company': 'Beta',
        'url': 'https://hh.kz/vacancy/2',
        'source': 'hh',
        'source_id': 'hh-2',
        'location_country': 'KZ',
        'skills': ['python', 'sql', 'powerbi', 'docker'],
    },
    {
        'title': 'BI Analyst',
        'company': 'Gamma',
        'url': 'https://hh.kz/vacancy/3',
        'source': 'hh',
        'source_id': 'hh-3',
        'location_country': 'KZ',
        'skills': ['python', 'sql', 'power bi'],
    },
    {
        'title': 'Unknown Stack Role',
        'company': 'Delta',
        'url': 'https://hh.kz/vacancy/4',
        'source': 'hh',
        'source_id': 'hh-4',
        'location_country': 'KZ',
        'skills': [],
    },
]

SAMPLE_HISTORY = {
    'updated': '2026-12-18',
    'snapshot': {'open': 100, 'country': 40, 'remote': 60, 'sources': {'hh': 40}},
    'series': [{'day': '2026-12-18', 'open': 100}],
    'professions': [{'profession': 'Data Analyst', 'open': 20, 'change': 1}],
    'skills': [{'skill': 'python', 'share': 0.5}],
}

SAMPLE_JUNIORS = {
    'open': 100,
    'junior': 10,
    'in_country': 5,
    'remote': 5,
    'experience': {'none': 4, 'one_to_three': 10},
    'professions': [{'profession': 'Data Analyst', 'junior': 2, 'open': 20, 'share': 0.1}],
    'skills': [{'skill': 'sql', 'share': 0.5}],
    'salary': {'groups': []},
    'companies': [],
}


def test_compute_fit_handles_aliases_and_deduplicates() -> None:
    fit = compute_fit(['python', 'PostgreSQL', 'react.js', 'golang', 'docker', 'Python'], ['python', 'postgres', 'react', 'go'])
    assert fit.matched == 4
    assert fit.total == 5
    assert fit.label == '4/5'
    assert fit.missing == ('docker',)


def test_vacancies_fit_sorting_missing_max_and_top_missing_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python']))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(VACANCIES_POOL), 'offset': 0, 'items': VACANCIES_POOL})
        if request.url.path == '/recommendation/history':
            return httpx.Response(200, json={
                'items': [{'id': 's1', 'results': {'_formData': {'skills': ['python', 'sql', 'power bi']}}}]
            })
        return httpx.Response(404)

    # 1. Explicit --skills overrides config & account; --fit sorts best match first and prints missing summary.
    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    assert main(['vacancies', '--skills', 'python, sql, power bi', '--fit'], client=client) == 0
    out = capsys.readouterr().out
    assert '3/3' in out and '3/4' in out and '2/5' in out
    assert out.index('BI Analyst') < out.index('Data Analyst') < out.index('Senior ML Engineer')
    assert 'Most often missing in these vacancies:' in out
    assert 'Docker (2)' in out

    # 2. --missing-max 1 keeps only BI Analyst (0 missing) and Data Analyst (1 missing: docker).
    assert main(['vacancies', '--skills', 'python, sql, power bi', '--fit', '--missing-max', '1', '--json'], client=client) == 0
    data = json.loads(capsys.readouterr().out)
    assert [item['title'] for item in data['items']] == ['BI Analyst', 'Data Analyst']
    assert data['items'][1]['fit'] == {'matched': 3, 'total': 4, 'missing': ['docker']}
    assert data['top_missing'] == [{'skill': 'Docker', 'count': 1}]

    # 3. Signed-in account profile takes priority over config when --skills is omitted.
    authed = CareerFlowClient('https://careerflow.live', token='cf_cli_tok', retries=0, transport=httpx.MockTransport(handler))
    assert main(['vacancies', '--fit', '--json'], client=authed) == 0
    authed_data = json.loads(capsys.readouterr().out)
    assert authed_data['skills_used'] == ['python', 'sql', 'power bi']

    # 4. --fit with no skills from any source exits with code 2.
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru', skills=[]))
    assert main(['vacancies', '--fit'], client=client) == 2
    assert 'Навыки для расчёта совпадения не найдены' in capsys.readouterr().err


async def test_tui_vacancies_fit_column_and_match_sort() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=SAMPLE_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/market/vacancies':
            return httpx.Response(200, json={'total': len(VACANCIES_POOL), 'offset': 0, 'items': VACANCIES_POOL})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    app = CareerFlowApp(
        client=client,
        show_splash=False,
        config=UserConfig(lang='en', skills=['python', 'sql', 'power bi']),
    )
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.2)
        await pilot.press('3')
        await pilot.pause(0.25)

        table = app.query_one('#vac-table', DataTable)
        assert table.row_count == 4
        # The key of a column is its index in i18n `tables.vac`: 3 is the skills.
        assert str(table.get_cell('0', '3')) == '2/5'
        assert str(table.get_cell('2', '3')) == '3/3'
        assert 'You have 2 of 5' in str(app.query_one('#vac-detail-body', Static).render())

        # Cycle sort: Date -> Salary -> Match; BI Analyst (3/3) moves to row 0.
        await pilot.click('#vf-sort-btn')
        await pilot.pause(0.25)
        await pilot.click('#vf-sort-btn')
        await pilot.pause(0.25)
        assert str(table.get_cell_at((0, table.get_column_index('3')))) == '3/3'
    await client.aclose()
