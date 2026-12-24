import csv
import io
import json

import httpx
import pytest
from textual.widgets import Input

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.tui_screens import HelpScreen, SplashScreen

MARKET_HISTORY = {
    'country': 'KZ',
    'updated': '2026-12-17',
    'days': 30,
    'snapshot': {'open': 3439, 'country': 940, 'remote': 2499, 'sources': {'hh': 849, 'freehire': 2036, 'himalayas': 553}},
    'series': [
        {'day': '2026-12-15', 'open': 2800, 'new': 40, 'reconstructed': True},
        {'day': '2026-12-16', 'open': 2950, 'new': 55, 'reconstructed': False},
        {'day': '2026-12-17', 'open': 3439, 'new': 120, 'reconstructed': False},
    ],
    'professions': [
        {'profession': 'Software Engineer', 'open': 437, 'change': 12},
        {'profession': 'Data Analyst', 'open': 97, 'change': -3},
    ],
    'skills': [
        {'skill': 'python', 'open': 877, 'share': 0.26, 'change': 0.01},
        {'skill': 'sql', 'open': 792, 'share': 0.23, 'change': 0.0},
    ],
}

JUNIORS_DATA = {
    'country': 'KZ',
    'updated': '2026-12-17',
    'open': 3436,
    'junior': 160,
    'in_country': 58,
    'remote': 102,
    'experience': {'none': 40, 'one_to_three': 312},
    'professions': [
        {'profession': 'IT Support Specialist', 'junior': 24, 'open': 197, 'share': 0.122},
        {'profession': 'Data Analyst', 'junior': 8, 'open': 97, 'share': 0.082},
    ],
    'skills': [{'skill': 'python', 'share': 0.263}, {'skill': 'sql', 'share': 0.237}],
    'companies': [{'company': 'Beeline, ТМ', 'open': 4}, {'company': 'Kcell', 'open': 4}],
    'salary': {'open': 160, 'with_salary': 39, 'period': 'month', 'groups': [{'currency': 'KZT', 'count': 28, 'median': 270000, 'p25': 240125, 'p75': 300000}]},
}

SALARIES_DATA = {
    'profession': 'Data Analyst',
    'open': 97,
    'with_salary': 11,
    'period': 'month',
    'groups': [{'currency': 'KZT', 'count': 7, 'median': 800000, 'p25': 625000, 'p75': 1300000}],
}

VACANCIES_DATA = {
    'total': 2,
    'offset': 0,
    'items': [
        {
            'title': 'Junior Data Analyst',
            'company': 'Kaspi.kz',
            'url': 'https://hh.kz/vacancy/12345',
            'source': 'hh',
            'location_country': 'KZ',
            'seniority': 'Entry-level',
            'salary_min': 300000,
            'salary_max': 400000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'published_at': '2026-12-17T10:00:00+00:00',
            'profession': 'Data Analyst',
            'skills': ['sql', 'python', 'excel'],
        },
        {
            'title': 'Backend Engineer',
            'company': 'Remote Co',
            'url': 'https://himalayas.app/jobs/1',
            'source': 'himalayas',
            'location_country': None,
            'seniority': 'Mid-level',
            'published_at': '2026-12-16T08:00:00+00:00',
            'profession': 'Backend Developer',
            'skills': ['python', 'docker'],
        },
    ],
}

RECOMMEND_DATA = {
    'top_profession': 'Data Analyst',
    'alternative_profession': 'Data Scientist',
    'final_scores': {'Data Analyst': 0.86, 'Data Scientist': 0.72, 'Backend Developer': 0.45},
    'demand_scores': {'Data Analyst': {'vacancies': 97, 'market_share': 0.05}},
    'roadmap_with_courses': {
        'bi': {'powerbi': {'courses': [{'title': 'Power BI Free', 'platform': 'Stepik', 'price_type': 'free', 'course_url': 'https://stepik.org/1'}]}}
    },
    'roadmaps_by_profession': {
        'Data Analyst': {
            'full': {'core': ['sql', 'python'], 'bi': ['powerbi']},
            'gap': {'bi': ['powerbi']},
            'roadmap_with_courses': {
                'bi': {'powerbi': {'courses': [{'title': 'Power BI Free', 'platform': 'Stepik', 'price_type': 'free', 'course_url': 'https://stepik.org/1'}]}}
            },
        },
    },
}


def mock_client(recorded: list[tuple[str, str, dict[str, str]]] | None = None) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if recorded is not None:
            recorded.append((request.method, request.url.path, dict(request.url.params)))
        path = request.url.path
        if path == '/market/history':
            return httpx.Response(200, json=MARKET_HISTORY)
        if path == '/market/juniors':
            if request.url.params.get('experience') == '1-3':
                return httpx.Response(200, json={**JUNIORS_DATA, 'junior': 472})
            return httpx.Response(200, json=JUNIORS_DATA)
        if path == '/market/salaries':
            return httpx.Response(200, json=SALARIES_DATA)
        if path == '/market/vacancies':
            items = list(VACANCIES_DATA['items'])
            if request.url.params.get('has_salary') == 'true':
                items = [i for i in items if i.get('salary_min') or i.get('salary_max')]
            if request.url.params.get('source'):
                items = [i for i in items if i.get('source') == request.url.params['source']]
            if request.url.params.get('q'):
                needle = request.url.params['q'].lower()
                items = [i for i in items if needle in f"{i.get('title', '')} {' '.join(i.get('skills') or [])}".lower()]
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})
        if path == '/recommend':
            return httpx.Response(200, json=RECOMMEND_DATA)
        return httpx.Response(404)

    return CareerFlowClient('https://careerflow.live', retry_delay=0.0, transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_tui_wide_workflow_vim_keys_help_and_decoupled_vacancies(monkeypatch, tmp_path):
    for module in ('app', 'tui_match'):
        monkeypatch.setattr(f'careerflow_cli.{module}.save_config', lambda cfg: tmp_path / 'config.toml')
    recorded: list[tuple[str, str, dict[str, str]]] = []
    client = mock_client(recorded)
    monkeypatch.setattr('careerflow_cli.app.SPLASH_SECONDS', 60)  # only a key closes it here, however slow the machine is
    app = CareerFlowApp(client=client, show_splash=True, config=UserConfig())
    async with app.run_test(size=(150, 45)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, SplashScreen)
        await pilot.press('enter')
        await pilot.pause()
        assert not isinstance(app.screen, SplashScreen)

        # `e` (1-3 yrs) is hidden on Market tab.
        assert app.check_action('toggle_experience', ()) is False

        # Filter bug check: "install" must NOT match "All professions".
        await pilot.press('slash')
        assert isinstance(app.focused, Input)
        app.query_one('#market-prof-search', Input).value = 'install'
        await pilot.pause()
        assert len(app.query_one('#market-prof-table').rows) == 0
        app.query_one('#market-prof-search', Input).value = ''
        await pilot.press('escape')
        await pilot.pause()
        assert not isinstance(app.focused, Input)

        # Vim j/k navigation works on the profession table.
        table = app.query_one('#market-prof-table')
        assert table.cursor_row == 0
        await pilot.press('j')
        await pilot.pause()
        assert table.cursor_row == 1
        await pilot.press('k')
        await pilot.pause()
        assert table.cursor_row == 0

        # Help modal opens on `?` and closes on `Esc`.
        await pilot.press('question_mark')
        await pilot.pause()
        assert isinstance(app.screen, HelpScreen)
        await pilot.press('escape')
        await pilot.pause()
        assert not isinstance(app.screen, HelpScreen)

        # Switch to Juniors tab -> `e` is enabled and toggles 1-3 years!
        await pilot.press('2')
        await pilot.pause()
        assert app.check_action('toggle_experience', ()) is True
        await pilot.press('e')
        await pilot.pause()
        assert '472' in str(app.query_one('#jkpi-open').render())

        # Vacancies tab stays independent of Market selection (profession param is absent).
        await pilot.press('3')
        await pilot.pause()
        vac_calls = [params for _, path, params in recorded if path == '/market/vacancies']
        assert vac_calls and 'profession' not in vac_calls[-1]
        assert len(app.query_one('#vac-table').rows) == 2

        # Salary-only filter narrows to the 1 posting with a salary.
        await pilot.click('#vf-salary-only')
        await pilot.pause()
        assert len(app.query_one('#vac-table').rows) == 1

        # Match tab preset & language cycle.
        await pilot.press('4')
        await pilot.pause()
        await pilot.click('#preset-data')
        await pilot.pause()
        assert 'Power BI Free' in str(app.query_one('#match-gap-body').render())
        await pilot.press('l')
        await pilot.pause()
        assert app._lang == 'ru'
    await client.aclose()


@pytest.mark.asyncio
async def test_tui_narrow_100x32_and_network_error_state():
    client = mock_client()
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig())
    async with app.run_test(size=(100, 32)) as pilot:
        await pilot.pause()
        assert app.screen.has_class('-narrow')
        assert app.screen.has_class('-short')
        assert '3 439 open · 160 junior' in str(app.query_one('#hud-ticker').render())
        for key in ('2', '3', '4'):
            await pilot.press(key)
            await pilot.pause()
    await client.aclose()

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('down', request=request)

    offline = CareerFlowClient('https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(failing_handler))
    offline_app = CareerFlowApp(client=offline, show_splash=True, config=UserConfig())
    async with offline_app.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.2)
        assert isinstance(offline_app.screen, SplashScreen)
        assert 'Cannot reach' in str(offline_app.screen.query_one('#splash-status').render())
        # Under the splash every panel says why it is empty and what to press, instead of an endless "Loading".
        await pilot.press('space')
        await pilot.pause()
        for panel in ('#market-trend-chart', '#market-skills-bars', '#market-sources-body', '#juniors-skills-bars', '#juniors-meta-body'):
            text = str(offline_app.query_one(panel).render())
            assert 'Cannot reach' in text and 'r: try again' in text
        await pilot.press('3')
        await pilot.pause(0.2)
        assert 'r: try again' in str(offline_app.query_one('#vac-detail-body').render())
    await offline.aclose()


def test_cli_subcommands_validation_aliases_csv_and_json(capsys):
    # Empty match returns exit code 2 without hitting the server.
    assert main(['match', '   '], client=mock_client()) == 2
    assert 'Provide at least one skill' in capsys.readouterr().out

    # Unknown profession returns exit code 2 with suggestions.
    assert main(['market', 'data analist'], client=mock_client()) == 2
    assert 'Data Analyst' in capsys.readouterr().out

    # Case-insensitive alias + --place KZ work cleanly.
    recorded: list[tuple[str, str, dict[str, str]]] = []
    assert main(['market', 'da', '--place', 'KZ', '--json'], client=mock_client(recorded)) == 0
    _ = json.loads(capsys.readouterr().out)
    assert ('GET', '/market/history', {'profession': 'Data Analyst', 'days': '30', 'place': 'country'}) in recorded

    # Professions, profession, juniors, learn, vacancies --csv.
    assert main(['professions', '--json'], client=mock_client()) == 0
    assert len(json.loads(capsys.readouterr().out)) == 20

    assert main(['profession', 'аналитик данных', '--json'], client=mock_client()) == 0
    prof_out = json.loads(capsys.readouterr().out)
    assert prof_out['profession'] == 'Data Analyst' and prof_out['url'].endswith('/professions/data-analyst')

    assert main(['juniors'], client=mock_client()) == 0
    jun_text = capsys.readouterr().out
    assert 'Where entry is easier' in jun_text and 'Beeline' in jun_text

    assert main(['vacancies', '--csv'], client=mock_client()) == 0
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out)))
    assert rows[0][0] == 'title' and len(rows) == 3

    assert main(['learn'], client=mock_client()) == 0
    assert '/learn/python' in capsys.readouterr().out


@pytest.mark.asyncio
@pytest.mark.parametrize('size', [(120, 32), (100, 32)])
async def test_tui_match_ordered_learning_path_and_step_marking(monkeypatch, tmp_path, size):
    from textual.widgets import Button, Static

    for module in ('app', 'tui_match'):
        monkeypatch.setattr(f'careerflow_cli.{module}.save_config', lambda cfg: tmp_path / 'config.toml')
    session_id = 'sess-plan-0001'
    stored_progress: dict[str, object] = {'doneSkills': [], 'selectedProfession': 'Data Analyst', 'weeklyHours': 5}
    saved_payloads: list[dict[str, object]] = []

    rec_data = {
        'session_id': session_id,
        'top_profession': 'Data Analyst',
        'final_scores': {'Data Analyst': 0.86, 'Data Scientist': 0.65},
        'demand_scores': {'Data Analyst': {'vacancies': 70}},
        'roadmaps_by_profession': {
            'Data Analyst': {
                'full': {'core': ['sql', 'python'], 'bi': ['tableau', 'power bi'], 'stats': ['a/b testing']},
                'gap': {'bi': ['tableau', 'power bi'], 'stats': ['a/b testing']},
                'roadmap_with_courses': {
                    'bi': {
                        'tableau': {
                            'courses': [
                                {'title': 'Paid Tableau Pro', 'platform': 'Udemy', 'price_type': 'paid', 'course_url': 'https://example.com/paid'},
                                {'title': 'Tableau Free Basics', 'platform': 'Coursera', 'price_type': 'free', 'course_url': 'https://example.com/tableau'},
                            ]
                        },
                        'power bi': {
                            'courses': [
                                {'title': 'Power BI Free', 'platform': 'Stepik', 'price_type': 'free', 'course_url': 'https://example.com/pbi'},
                            ]
                        },
                    },
                    'stats': {'a/b testing': {'courses': []}},
                },
            }
        },
    }
    path_data = {
        'profession': 'Data Analyst',
        'total': 70,
        'ready_before': 20,
        'steps': [
            {'category': 'bi', 'skill': 'powerbi', 'hours': 15, 'share': 0.4, 'unlocks': 3, 'gain': 8, 'ready_after': 28},
            {'category': 'bi', 'skill': 'tableau', 'hours': 15, 'share': 0.3, 'unlocks': 0, 'gain': 0, 'ready_after': 28},
            {'category': 'stats', 'skill': 'a/b testing', 'hours': 20, 'share': 0.25, 'unlocks': 0, 'gain': 13, 'ready_after': 41},
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        p = request.url.path
        body = json.loads(request.content.decode()) if request.content else None
        if p == '/market/history':
            return httpx.Response(200, json=MARKET_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=JUNIORS_DATA)
        if p == '/recommend':
            return httpx.Response(200, json=rec_data)
        if p == '/recommendation/learning-path':
            return httpx.Response(200, json=path_data)
        if p == f'/recommendation/{session_id}/state':
            return httpx.Response(200, json={'results': rec_data, 'progress': dict(stored_progress), 'filters': {}})
        if p == f'/recommendation/{session_id}/progress':
            saved_payloads.append(body)
            stored_progress.update(body)
            return httpx.Response(200, json={'saved': True, 'progress': dict(stored_progress)})
        if p == '/recommendation/progress-impact':
            return httpx.Response(200, json={
                'profession': 'Data Analyst',
                'marked_count': len(body['done_skills']),
                'ready_vacancies_before': 20,
                'ready_vacancies_after': 28,
            })
        return httpx.Response(404)

    # Signed-out user sees ordered path, summary, free course, and no mark-done button.
    guest = CareerFlowClient('https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(handler))
    guest_app = CareerFlowApp(client=guest, show_splash=False, config=UserConfig(lang='ru'))
    async with guest_app.run_test(size=size) as pilot:
        await pilot.pause(0.2)
        await pilot.press('4')
        await pilot.pause(0.15)
        await pilot.click('#preset-data')
        await pilot.pause(0.25)

        plan_text = str(guest_app.query_one('#match-gap-body', Static).render())
        assert 'Сейчас 20 из 70 → 41 после плана · ≈ 50 ч' in plan_text
        assert 'Power BI' in plan_text and 'Tableau' in plan_text
        assert plan_text.index('Power BI') < plan_text.index('Tableau') < plan_text.index('A/B testing')
        assert '+8 вакансий' in plan_text and '≈ 15 ч' in plan_text
        assert 'Power BI Free' in plan_text
        assert guest_app.check_action('mark_step_done', ()) is False
        assert '-hidden' in guest_app.query_one('#match-done-btn', Button).classes
        assert guest_app.query_one('#match-gap-zone').region.width > 35
        assert guest_app.query_one('#match-rank-zone').region.width > 35
    await guest.aclose()

    # Signed-in user can mark the next step done with `d` and undo with `D`.
    authed = CareerFlowClient('https://careerflow.live', token='cf_cli_test_tok', retries=0, retry_delay=0.0, transport=httpx.MockTransport(handler))
    authed_app = CareerFlowApp(client=authed, show_splash=False, config=UserConfig(lang='en'))
    async with authed_app.run_test(size=size) as pilot:
        await pilot.pause(0.2)
        await pilot.press('4')
        await pilot.pause(0.15)
        await pilot.click('#preset-data')
        await pilot.pause(0.25)

        assert authed_app.check_action('mark_step_done', ()) is True
        assert '-hidden' not in authed_app.query_one('#match-done-btn', Button).classes
        assert authed_app._match_primary_url == 'https://example.com/pbi'

        await pilot.press('d')
        await pilot.pause(0.25)
        assert saved_payloads[-1]['doneSkills'] == ['bi::power bi']
        assert 'weeklyHours' not in saved_payloads[-1]
        plan_after = str(authed_app.query_one('#match-gap-body', Static).render())
        assert '1/3 done' in plan_after
        assert 'With marked steps: 28 ready (was 20)' in plan_after
        assert 'Tableau Free Basics' in plan_after
        assert 'Paid Tableau Pro' not in plan_after
        assert '✓ Power BI' in plan_after
        assert authed_app._match_primary_url == 'https://example.com/tableau'

        await pilot.press('D')
        await pilot.pause(0.25)
        assert saved_payloads[-1]['doneSkills'] == []
        plan_undone = str(authed_app.query_one('#match-gap-body', Static).render())
        assert '0/3 done' in plan_undone
    await authed.aclose()
