"""The dashboard with empty lists, slow and failing answers and a change of market."""
import asyncio
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import DataTable, Input, Static

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig

Answer = Callable[[httpx.Request, dict[str, Any]], httpx.Response | None]


def posting(number: int, title: str = 'Analyst') -> dict[str, Any]:
    return {
        'title': f'{title} {number}', 'company': 'Kaspi', 'profession': 'Data Analyst', 'url': f'https://hh.kz/vacancy/{number}',
        'source': 'hh', 'source_id': str(number), 'published_at': '2026-12-20T10:00:00Z', 'skills': ['sql'], 'location_country': 'KZ',
    }


def dashboard(answer: Answer | None = None, **config: Any) -> tuple[CareerFlowApp, list[tuple[str, dict[str, Any]]]]:
    asked: list[tuple[str, dict[str, Any]]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        params: dict[str, Any] = json.loads(request.content) if request.content else dict(request.url.params)
        path = request.url.path
        asked.append((path, params))
        if answer and (given := answer(request, params)):
            if delay := given.headers.get('x-delay'):
                await asyncio.sleep(float(delay))
            return given
        if path == '/market/history':
            number = 22584 if params.get('country') == 'RU' else 12452
            return httpx.Response(200, json={
                'updated': '2026-12-20', 'snapshot': {'open': number, 'country': 40, 'remote': 60, 'sources': {}},
                'series': [{'day': '2026-12-20', 'open': number}], 'professions': [{'profession': 'Data Analyst', 'open': 30, 'change': 2}], 'skills': [],
            })
        if path == '/market/vacancies':
            items = [] if params.get('q') == 'nothing' else [posting(n) for n in range(1, 26)]
            return httpx.Response(200, json={'total': len(items) * 4, 'items': items})
        return httpx.Response(404)

    client = CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))
    return CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='en', **config)), asked


@pytest.fixture(autouse=True)
def quiet(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))


def shown(app: CareerFlowApp, widget: str) -> str:
    return str(app.query_one(widget, Static).render())


@pytest.mark.parametrize('failing', [False, True])
async def test_moving_in_an_empty_list_does_nothing(failing: bool) -> None:
    app, _ = dashboard((lambda *_: httpx.Response(500)) if failing else None)
    async with app.run_test(size=(120, 32)) as pilot:
        for tab in '12345':
            await pilot.press(tab)
            await pilot.pause(0.1)
            if tab == '3':
                app.query_one('#vac-search', Input).value = 'nothing'
                app.query_one('#vac-search', Input).focus()
                await pilot.press('enter')
                await pilot.pause(0.1)
            app._active_table().focus()
            await pilot.press('k', 'up', 'pageup', 'pagedown', 'home', 'end', 'j')
            await pilot.pause(0.05)
        assert app.is_running


async def test_lists_are_sorted_by_the_server() -> None:
    def match(request: httpx.Request, _: dict[str, Any]) -> httpx.Response | None:
        return httpx.Response(200, json={'total': 7, 'items': [posting(1)]}) if request.url.path == '/market/vacancies/match' else None

    app, asked = dashboard(match, skills=['sql'])
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.press('3')
        await pilot.pause(0.2)
        await pilot.click('#vf-sort-btn')
        await pilot.click('#vf-sort-btn')
        await pilot.pause(0.2)
        assert {params['sort'] for path, params in asked if 'sort' in params} >= {'salary', 'fit'}
        await pilot.press('f')
        await pilot.pause(0.2)
        assert asked[-1][1]['missing_max'] == 1


async def test_a_server_without_matching_still_lists_vacancies() -> None:
    app, asked = dashboard(skills=['sql'])
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.press('3', 'f')
        await pilot.pause(0.3)
        assert ('/market/vacancies/match' in [path for path, _ in asked]) and app.query_one('#vac-table', DataTable).row_count == 25


async def test_rows_of_another_filter_do_not_stay_after_an_error() -> None:
    app, _ = dashboard(lambda _, params: httpx.Response(500) if params.get('q') == 'boom' else None)
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.press('3')
        await pilot.pause(0.2)
        assert app.query_one('#vac-table', DataTable).row_count == 25
        app.query_one('#vac-search', Input).value = 'boom'
        app.query_one('#vac-search', Input).focus()
        await pilot.press('enter')
        await pilot.pause(0.3)
        assert app.query_one('#vac-table', DataTable).row_count == 0


async def test_a_late_answer_about_the_other_market_is_dropped() -> None:
    def slow_role(request: httpx.Request, params: dict[str, Any]) -> httpx.Response | None:
        if request.url.path == '/market/history' and params.get('profession'):
            return httpx.Response(200, headers={'x-delay': '0.4'}, json={
                'updated': '2026-12-20', 'snapshot': {'open': 1165, 'country': 9, 'remote': 9, 'sources': {}}, 'series': [], 'professions': [], 'skills': [],
            })
        return None

    app, _ = dashboard(slow_role)
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.2)
        app._active_table().focus()
        await pilot.press('down', 'enter')
        await pilot.pause(0.05)
        await pilot.press('g')
        await pilot.pause(0.8)
        open_now = shown(app, '#kpi-open').replace(' ', '').replace('\u202f', '').replace('\xa0', '')
        assert '22584' in open_now and '1165' not in open_now


async def test_numbers_of_the_other_market_do_not_stay_when_it_fails() -> None:
    app, _ = dashboard(lambda _, params: httpx.Response(500) if params.get('country') == 'RU' else None)
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.2)
        table = app.query_one('#market-prof-table', DataTable)
        assert table.row_count == 2
        await pilot.press('g')
        await pilot.pause(0.3)
        assert [str(cell) for cell in table.get_row_at(0)][1:] == ['—'] and table.row_count == 1  # only "All professions"
        assert not shown(app, '#hud-ticker')


async def test_half_of_the_data_is_shown_when_the_other_half_fails() -> None:
    app, _ = dashboard()  # it has no answer about juniors
    async with app.run_test(size=(140, 40)) as pilot:
        await pilot.pause(0.2)
        assert app.query_one('#market-prof-table', DataTable).row_count > 0
        assert 'older than this command' in ' '.join(shown(app, '#juniors-skills-bars').split())


async def test_the_help_and_the_way_out_fit_the_smallest_screen() -> None:
    app, _ = dashboard()
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press('3')
        await pilot.pause(0.2)
        first = [binding.binding.key for binding in app.screen.active_bindings.values() if binding.binding.show and binding.node is app][:2]
        assert first == ['question_mark', 'q']


@pytest.mark.asyncio
async def test_the_match_is_made_again_for_the_other_market() -> None:
    def answer(request: httpx.Request, params: dict[str, Any]) -> httpx.Response | None:
        if request.url.path != '/recommend':
            return None
        return httpx.Response(200, json={
            'session_id': 's', 'final_scores': {'Data Analyst': 0.5}, 'skill_scores': {'Data Analyst': 0.4}, 'top_profession': 'Data Analyst',
            'unrecognized_skills': ['raect'], 'skill_suggestions': {'raect': 'react.js'}, '_formData': {'country': params['country']}})

    app, requests = dashboard(answer, country='kz', skills=['sql', 'raect'])

    def markets() -> list[str]:
        return [params['country'] for path, params in requests if path == '/recommend']
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause(0.2)
        await pilot.press('4')
        await pilot.pause(0.3)
        assert markets() == ['KZ']
        assert 'raect (perhaps React)' in shown(app, '#match-gap-body')
        await pilot.press('g')
        await pilot.pause(0.3)
        assert markets() == ['KZ', 'RU']
        await pilot.press('1')
        await pilot.press('g')
        await pilot.pause(0.3)
        assert markets() == ['KZ', 'RU']  # not on another tab: the next visit asks
        await pilot.press('4')
        await pilot.pause(0.3)
        assert markets() == ['KZ', 'RU', 'KZ']
