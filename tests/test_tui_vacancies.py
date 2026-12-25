"""Pilot tests for TUI Vacancies power-ups: Ready <=1 filter, Saved Search picker, applied badge, and lang switch."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import Button, DataTable, Input, Static

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.searches import save_search
from careerflow_cli.tui_screens import HelpScreen, SavedSearchPickerScreen

SAMPLE_HISTORY = {
    'updated': '2026-12-18',
    'snapshot': {'open': 100, 'country': 40, 'remote': 60, 'sources': {'hh': 40, 'himalayas': 60}},
    'series': [{'day': '2026-12-18', 'open': 100}],
    'professions': [{'profession': 'Data Analyst', 'open': 30, 'change': 2}],
    'skills': [{'skill': 'sql', 'share': 0.7}],
}

SAMPLE_JUNIORS = {
    'open': 100,
    'junior': 15,
    'in_country': 10,
    'remote': 5,
    'experience': {'none': 5, 'one_to_three': 20},
    'professions': [{'profession': 'Data Analyst', 'junior': 5, 'open': 30, 'share': 0.16}],
    'skills': [{'skill': 'sql', 'share': 0.7}],
    'salary': {'groups': []},
    'companies': [],
}


def _make_vacancies() -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return [
        {
            'title': 'BI Analyst',
            'company': 'Kaspi',
            'profession': 'Data Analyst',
            'url': 'https://hh.kz/vacancy/1',
            'source': 'hh',
            'source_id': '1',
            'location_country': 'KZ',
            'is_remote': False,
            'worldwide': False,
            'salary_min': 600000,
            'salary_max': 800000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': now.isoformat(),  # not hours ago: soon after midnight that was yesterday
            'skills': ['python', 'sql', 'powerbi'],
        },
        {
            'title': 'Global ML Engineer',
            'company': 'Acme AI',
            'profession': 'Machine Learning Engineer',
            'url': 'https://himalayas.app/jobs/2',
            'source': 'himalayas',
            'source_id': '2',
            'location_country': None,
            'is_remote': True,
            'worldwide': True,
            'salary_min': 5000,
            'salary_max': 7000,
            'salary_currency': 'USD',
            'salary_period': 'month',
            'published_at': (now - timedelta(days=2)).isoformat(),
            'skills': ['python', 'pytorch', 'cuda', 'kubernetes', 'rust'],
        },
    ]


@pytest.mark.parametrize('size', [(120, 32), (100, 32)])
async def test_tui_vacancies_ready_filter_saved_picker_and_applied_badge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, size: tuple[int, int]
) -> None:
    searches_file = tmp_path / 'searches.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    save_search(
        'da-hh',
        {'profession': 'Data Analyst', 'place': 'country', 'source': 'hh', 'query': 'bi', 'salary_only': True},
        path=searches_file,
    )

    vacancies = _make_vacancies()
    recorded: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=SAMPLE_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        if p == '/applications':
            return httpx.Response(200, json={
                'items': [{'id': 'a1', 'source': 'hh', 'source_id': '1', 'url': 'https://hh.kz/vacancy/1', 'status': 'applied'},
                          {'id': 'a2', 'source': 'hh', 'source_id': '77', 'title': 'Global ML Engineer', 'company': 'Acme AI', 'status': 'rejected'}],
                'summary': {'total': 2},
            })
        if p == '/market/vacancies':
            params = dict(request.url.params)
            recorded.append(params)
            items = list(vacancies)
            if params.get('source'):
                items = [i for i in items if i['source'] == params['source']]
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', token='tok', retries=0, transport=httpx.MockTransport(handler))
    app = CareerFlowApp(
        client=client,
        show_splash=False,
        config=UserConfig(lang='en', skills=['python', 'sql']),
    )
    async with app.run_test(size=size) as pilot:
        await pilot.pause(0.2)
        await pilot.press('3')
        await pilot.pause(0.3)

        table = app.query_one('#vac-table', DataTable)
        assert table.row_count == 2
        # Row 0 (BI Analyst) is already tracked -> prefixed with checkmark, inspector shows Tracked + salary + age.
        assert str(table.get_row('0')[0]).startswith('✓ ')
        detail_text = str(app.query_one('#vac-detail-body', Static).render())
        assert 'Application: applied' in detail_text
        assert '600–800k ₸' in detail_text
        assert '(today)' in detail_text

        # The same job was applied to in another posting: marked differently, and the inspector says why.
        assert str(table.get_row('1')[0]).startswith('≈ ')
        table.move_cursor(row=1)
        await pilot.pause(0.2)
        assert 'rejected, to another posting of this job' in ' '.join(str(app.query_one('#vac-detail-body', Static).render()).split())

        # Row 1 (Global ML Engineer) shows its whole place, not a cut one, and the salary and the skills have their own columns.
        assert str(table.get_cell('1', '4')) == 'Worldwide'
        assert str(table.get_cell('0', '2')) == '600–800k ₸' and str(table.get_cell('0', '3')) == '2/3'

        # Press `f` -> Ready <=1 gap keeps only BI Analyst (2/3, 1 missing) and drops Global ML Engineer (1/5, 4 missing).
        await pilot.press('f')
        await pilot.pause(0.2)
        assert table.row_count == 1
        assert app.query_one('#vf-ready-only', Button).has_class('-selected')

        # Press `f` again -> back to 2 rows.
        await pilot.press('f')
        await pilot.pause(0.2)
        assert table.row_count == 2

        # Press `S` (Shift+S) -> opens SavedSearchPickerScreen, Enter selects `da-hh`.
        await pilot.press('S')
        await pilot.pause(0.2)
        assert isinstance(app.screen, SavedSearchPickerScreen)
        await pilot.press('enter')
        await pilot.pause(0.3)
        assert not isinstance(app.screen, SavedSearchPickerScreen)
        assert recorded[-1].get('source') == 'hh'
        assert recorded[-1].get('q') == 'bi'
        assert recorded[-1].get('has_salary') == 'true'
        assert app.query_one('#vac-search', Input).value == 'bi'
        assert table.row_count == 1
    await client.aclose()


async def test_tui_language_switch_updates_headers_help_and_button_widths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    for module in ('app', 'tui_match'):
        monkeypatch.setattr(f'careerflow_cli.{module}.save_config', lambda _cfg: Path('config.toml'))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json=SAMPLE_HISTORY)
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json=SAMPLE_JUNIORS)
        return httpx.Response(404)

    client = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.2)
        # Switch EN -> RU.
        await pilot.press('l')
        await pilot.pause(0.2)

        # DataTable headers are translated without losing rows.
        prof_table = app.query_one('#market-prof-table', DataTable)
        assert str(prof_table.ordered_columns[0].label) == 'Профессия'

        # Nothing of the English screen is left: panel titles, tiles, footer keys and the open day.
        titles = [str(app.query_one(zone).border_title) for zone in ('#market-trend-zone', '#market-sources-zone', '#vac-list-zone')]
        assert titles[0].startswith('ОТКРЫТЫЕ ВАКАНСИИ ПО ДНЯМ') and titles[1:] == ['ИСТОЧНИКИ И ЗАРПЛАТЫ', 'ВАКАНСИИ']
        assert 'офис или гибрид' in str(app.query_one('#kpi-kz', Static).render()) or app.screen.has_class('-short')
        footer = [binding.binding.description for binding in app.screen.active_bindings.values() if binding.binding.show]
        assert {'Поиск', 'Аккаунт', 'Обновить', 'Выход'} <= set(footer) and not {'Search', 'Quit', 'Refresh'} & set(footer)

        # HUD Apps tab ("ОТКЛИКИ") and Match button ("Подбор") resized cleanly without truncation.
        apps_tab = app.query_one('#tab-applications', Button)
        assert 'ОТКЛИКИ' in str(apps_tab.label)
        assert apps_tab.size.width >= len('[5] ОТКЛИКИ')

        await pilot.press('4')
        await pilot.pause(0.2)
        match_btn = app.query_one('#match-run-btn', Button)
        assert str(match_btn.label) == 'Подбор'
        assert match_btn.size.width >= len('Подбор') + 2

        # Help modal displays localized close hint and new shortcuts.
        await pilot.press('question_mark')
        await pilot.pause(0.15)
        assert isinstance(app.screen, HelpScreen)
        hint_text = str(app.screen.query_one('#help-hint', Static).render())
        assert 'закрыть' in hint_text
        await pilot.press('escape')
        await pilot.pause(0.1)
    await client.aclose()
