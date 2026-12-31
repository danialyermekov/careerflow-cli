"""What a new user meets first: the arrows, a resized window, the help, a wrong option, no terminal."""
import asyncio
import json
import string

import httpx
import pytest
from test_app import mock_client
from textual.containers import VerticalScroll
from textual.widgets import DataTable, Static

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.i18n import tr, tr_cli
from careerflow_cli.main import main
from careerflow_cli.vacancies_store import load_last_vacancies, save_last_vacancies


@pytest.fixture(autouse=True)
def _own_settings(monkeypatch: pytest.MonkeyPatch, tmp_path):
    for name in ('XDG_CONFIG_HOME', 'APPDATA'):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')


async def test_the_arrows_move_the_table_from_the_start_and_a_resize_is_drawn_to_the_new_size():
    app = CareerFlowApp(client=mock_client(), show_splash=False, config=UserConfig())
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause(0.3)
        assert isinstance(app.focused, DataTable)
        market = app._country
        await pilot.press('down', 'enter')
        await pilot.pause()
        assert app._country == market and app._active_table().cursor_row == 1

        ticker = app._base().query_one('#hud-ticker', Static)
        assert 'junior' not in str(ticker.render())
        await pilot.resize_terminal(160, 50)
        await pilot.pause(0.3)
        assert 'junior' in str(ticker.render())

        await pilot.press('question_mark')
        await pilot.pause()
        assert isinstance(app.focused, VerticalScroll)


@pytest.mark.parametrize('lang', ['en', 'ru', 'kk'])
async def test_the_header_never_shows_a_part_of_a_number(lang):
    app = CareerFlowApp(client=mock_client(), show_splash=False, config=UserConfig(lang=lang))
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause(0.3)
        ticker = app._base().query_one('#hud-ticker', Static)
        for width in (60, 74, 80, 96, 100, 122, 136, 160):
            await pilot.resize_terminal(width, 24)
            await pilot.pause(0.2)
            shown = str(ticker.render())
            assert len(shown) <= ticker.size.width and (not shown or shown.startswith('3 439')), (width, shown)
        assert '160' in shown


@pytest.mark.parametrize(('command', 'token', 'said', 'not_said'), [
    (['applications'], None, 'You are not signed in', 'expired'),
    (['roadmap'], None, 'careerflow match', 'expired'),
    (['roadmap'], 'cf_old', 'token expired', 'You are not signed in'),
])
def test_a_command_of_the_account_says_whether_the_sign_in_is_missing_or_old(command, token, said, not_said, capsys, monkeypatch):
    monkeypatch.setenv('COLUMNS', '200')
    refused = httpx.MockTransport(lambda request: httpx.Response(401, json={'detail': 'Unauthorized'}))
    assert main(command, client=CareerFlowClient(token=token, transport=refused, retries=0)) == 1
    error = capsys.readouterr().err
    assert said in error and not_said not in error and 'careerflow login' in error


@pytest.mark.parametrize('height', [16, 24])
async def test_the_help_scrolls_in_a_small_window(height):
    app = CareerFlowApp(client=mock_client(), show_splash=False, config=UserConfig())
    async with app.run_test(size=(80, height)) as pilot:
        await pilot.press('question_mark')
        await pilot.pause()
        text = app.screen.query_one('#help-scroll', VerticalScroll)
        assert text.max_scroll_y > 0 and app.screen.query_one('#help-hint').region.bottom < height
        await pilot.press('end')
        await pilot.wait_for_scheduled_animations()  # the scroll is smooth, and a busy machine takes its time
        assert text.scroll_offset.y == text.max_scroll_y


@pytest.mark.parametrize('lang', ['en', 'ru', 'kk'])
async def test_the_help_is_not_cut_off_on_the_right(lang):
    app = CareerFlowApp(client=mock_client(), show_splash=False, config=UserConfig(lang=lang))
    async with app.run_test(size=(60, 50)) as pilot:
        await pilot.press('question_mark')
        await pilot.pause()
        body = app.screen.query_one('#help-body')
        shown = ' '.join(' '.join(segment.text for segment in body.render_line(y)) for y in range(body.size.height))
        for line in str(tr(lang)['help_body']).splitlines():
            assert all(word in shown for word in line.split()), line


def test_without_a_terminal_the_dashboard_does_not_start(capsys):
    assert main(['--lang', 'ru']) == 2
    assert 'careerflow --help' in capsys.readouterr().err


@pytest.mark.parametrize('argv', [
    ['compare', 'da', 'zzzz'], ['trend', 'zzzz'], ['vacancies', '--min-salary', 'abc'], ['vacancies', '--since', '5x'],
    ['vacancies', '-o', 'list.foo'], ['skills', '--place', 'mars'], ['compare-cities', 'almaty'], ['--country', 'ru', 'market', '--place', 'kz'],
    ['match', ' '], ['salaries', '--offer', 'abc'], ['search', 'save', '!!'],
    ['trend', ''], ['init', '--profession', 'zzzz'], ['--country', 'ru', 'config', '--place', 'ru'],
    ['report', '--country', 'ru', '--place', 'kz', '--md'], ['config', '--country', 'ru', '--place', 'kz'], ['init', '--country', 'ru', '--place', 'kz'],
])
def test_a_mistake_is_explained_in_russian(argv, capsys):
    assert main(['--lang', 'ru', *argv], client=mock_client()) == 2
    message = capsys.readouterr().err.removeprefix('Ошибка: ')
    assert any('а' <= letter <= 'я' for letter in message.lower()) and 'Unknown' not in message and 'Invalid' not in message


@pytest.mark.parametrize(('argv', 'answer'), [
    (['vacancies', '--level', 'foo'], '--level: foo не подходит. Можно: junior, junior-1-3, middle, senior, lead'),
    (['trend', 'da', '--days', 'x'], 'x не подходит, нужно число'), (['trend', 'da', '--days', '1000'], '--days: от '),
    (['salaries', '--offer'], '--offer: не хватает значения'), (['search', 'save'], 'не хватает: name'),
    (['market', '--country', 'xx'], 'Нет такого рынка: xx'), (['market', '--foo'], 'неизвестный флаг или лишнее слово: --foo'), (['vacansies'], 'Возможно, vacancies'),
])
def test_a_wrong_option_is_explained_in_russian(argv, answer, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(['--lang', 'ru', *argv])
    assert stopped.value.code == 2 and answer in capsys.readouterr().err


def test_the_error_texts_take_the_same_values_in_every_language():
    def names(text: str) -> set[str]:
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}

    english = tr_cli('en')
    for key in (key for key in english if key.startswith(('err_', 'init_', 'city_', 'arg_', 'cmd_'))):
        assert names(english[key]) == names(tr_cli('ru')[key]) == names(tr_cli('kk')[key]), key


def test_show_compares_with_the_skills_of_the_listing_and_an_empty_answer_keeps_the_list(capsys):
    save_last_vacancies([{'title': 'Data Analyst', 'url': 'https://x.kz/1', 'skills': ['python', 'sql', 'excel'],
                          'matched_skills': ['python', 'sql'], 'missing_skills': ['excel']}])
    assert main(['show', '1'], client=mock_client()) == 0
    assert '2/3' in capsys.readouterr().out
    nothing = CareerFlowClient(retries=0, transport=httpx.MockTransport(lambda _: httpx.Response(200, json={'total': 0, 'items': []})))
    assert main(['vacancies'], client=nothing) == 0
    assert main(['search', 'save', 'empty', '--query', 'zzz'], client=nothing) == 0
    assert main(['search', 'run', 'empty'], client=nothing) == 0
    assert 'q=zzz' in capsys.readouterr().out
    assert len(load_last_vacancies()) == 1


def test_a_misspelt_city_is_named_on_stderr_wherever_the_answer_is_empty(capsys):
    nothing = CareerFlowClient(retries=0, transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json={'total': 0, 'items': [], 'companies': []})))
    assert main(['search', 'save', 'typo', '--city', 'Moscw'], client=nothing) == 0
    capsys.readouterr()
    for argv in (['companies', '--city', 'Moscw'], ['vacancies', '--city', 'Moscw', '--json'], ['vacancies', '--city', 'Moscw', '--csv'],
                 ['search', 'run', 'typo', '--json'], ['new', 'typo'], ['new', 'typo', '--json']):
        assert main(argv, client=nothing) == 0
        said = capsys.readouterr()
        assert said.err.count('Did you mean Moscow?') == 1 and 'Did you mean' not in said.out, argv


def test_an_answer_that_is_no_object_is_an_error_not_a_traceback(capsys):
    odd = CareerFlowClient(retries=0, transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[])))
    assert main(['market'], client=odd) == 1
    assert 'Error' in capsys.readouterr().err


def test_a_failed_request_takes_its_neighbours_along(capsys):
    ended: list[str] = []

    async def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/juniors':
            return httpx.Response(500)
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            ended.append(request.url.path)
            raise
        return httpx.Response(200, json={})

    client = CareerFlowClient(retries=0, transport=httpx.MockTransport(answer))
    assert main(['compare', 'da', 'ds'], client=client) == 1
    assert ended and 'Traceback' not in capsys.readouterr().err


def _skill_client(courses: httpx.Response) -> CareerFlowClient:
    base = mock_client()._transport

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == '/market/skills':
            return httpx.Response(200, json={'items': [{'skill': 'sql', 'open': 900}, {'skill': 'nosql', 'open': 80}, {'skill': 'kubernetes', 'open': 40}]})
        if path == '/market/skill/courses':
            assert dict(request.url.params) == {'skill': 'kubernetes', 'lang': 'ru'}
            return courses
        if path == '/market/skill':
            if request.url.params['skill'] != 'kubernetes':
                return httpx.Response(404, json={'detail': 'Unknown skill.'})
            return httpx.Response(200, json={'skill': 'kubernetes', 'open': 40, 'share': .1, 'new_7d': 3, 'junior': 2, 'groups': [], 'with_salary': 1,
                                             'professions': [{'profession': 'Backend Developer', 'open': 30, 'share': .3}],
                                             'with': [{'skill': 'docker', 'open': 25, 'share': .6}]})
        return base.handler(request)
    return CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))


def _shown(app: CareerFlowApp) -> str:
    return '\n'.join(''.join(segment.text for segment in strip) for strip in app.screen._compositor.render_strips())


async def _until(pilot, app: CareerFlowApp, text: str) -> None:
    for _ in range(100):  # a busy machine takes its time
        await pilot.pause(.05)
        if text in _shown(app):
            return
    raise AssertionError(f'{text!r} never came:\n{_shown(app)}')


async def test_one_skill_in_the_dashboard(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr('webbrowser.open', opened.append)
    client = _skill_client(httpx.Response(200, json={'items': [{'title': 'Kubernetes с нуля', 'platform': 'Stepik', 'language': 'ru', 'hours': 9, 'url': 'https://stepik.org/7'}]}))
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='ru'))
    async with app.run_test(size=(110, 50)) as pilot:
        await pilot.press('n')
        await _until(pilot, app, 'NoSQL')
        assert 'НАВЫК НА РЫНКЕ' in _shown(app) and _shown(app).index('SQL') < _shown(app).index('NoSQL')
        await pilot.press(*'k8s', 'enter')
        await _until(pilot, app, '1: открыть курс')
        text = _shown(app)
        assert 'Бэкенд-разработчик' in text and 'Docker' in text and 'Kubernetes с нуля' in text
        await pilot.press('1', 'o')
        assert opened == ['https://stepik.org/7', f'{client.base_url}/market?skill=kubernetes']
        await pilot.press('escape')
        await pilot.pause()
        assert len(app.screen_stack) == 1


async def test_a_skill_without_courses_or_unknown(monkeypatch):
    app = CareerFlowApp(client=_skill_client(httpx.Response(503)), show_splash=False, config=UserConfig(lang='ru'))
    async with app.run_test(size=(110, 50)) as pilot:
        for typed, expected in (('k8s', 'Бэкенд-разработчик'), ('zzz', 'Неизвестный навык: zzz')):
            await pilot.press('n')
            await _until(pilot, app, 'NoSQL')
            await pilot.press(*typed, 'enter')
            await _until(pilot, app, expected)
            assert 'открыть курс' not in _shown(app)
            await pilot.press('escape')
            await pilot.pause()


@pytest.mark.parametrize(('typed', 'opened'), [('java', 'java'), ('go', 'go'), ('c', 'c'), ('postg', 'postgresql'), ('sq', 'sql'), ('k8s', 'kubernetes')])
async def test_enter_opens_the_skill_that_was_typed(typed: str, opened: str):
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/skills':
            names = ('javascript', 'sql', 'mongodb', 'ci/cd', 'postgresql', 'kubernetes')  # as the site lists them: no Java, Go or C
            return httpx.Response(200, json={'items': [{'skill': name, 'open': 90 - i} for i, name in enumerate(names)]})
        if request.url.path == '/market/skill':
            asked.append(request.url.params['skill'])
        return httpx.Response(404, json={})

    app = CareerFlowApp(client=CareerFlowClient(retries=0, transport=httpx.MockTransport(handler)), show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(110, 50)) as pilot:
        await pilot.press('n')
        await _until(pilot, app, 'MongoDB')
        await pilot.press(*typed, 'enter')
        await _until(pilot, app, 'SKILL ON THE MARKET · Kazakhstan')
        await pilot.pause(.1)
        assert asked == [opened]


async def test_a_key_that_is_a_digit_only_by_name_is_ignored():
    client = _skill_client(httpx.Response(200, json={'items': [{'title': 'Kubernetes с нуля', 'platform': 'Stepik', 'language': 'ru', 'hours': 9, 'url': 'https://stepik.org/7'}]}))
    app = CareerFlowApp(client=client, show_splash=False, config=UserConfig(lang='ru'))
    async with app.run_test(size=(110, 50)) as pilot:
        await pilot.press('n')
        await _until(pilot, app, 'NoSQL')
        await pilot.press(*'k8s', 'enter')
        await _until(pilot, app, '1: открыть курс')
        await pilot.press('²', '³', '9')  # the first two have keys of their own on a French keyboard
        await pilot.pause()
        assert len(app.screen_stack) == 2


@pytest.mark.parametrize('key', ['g', 'question_mark'])
async def test_the_market_or_a_window_changed_while_the_skills_were_loading(key: str):
    gate = asyncio.Event()
    asked: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/skills':
            asked.append(request.url.params.get('country') or 'KZ')
            await gate.wait()
            return httpx.Response(200, json={'items': [{'skill': 'sql', 'open': 111 if asked[-1] == 'KZ' else 222}]})
        return httpx.Response(404, json={})

    app = CareerFlowApp(client=CareerFlowClient(retries=0, transport=httpx.MockTransport(handler)), show_splash=False, config=UserConfig(lang='en'))
    async with app.run_test(size=(110, 50)) as pilot:
        await pilot.press('n')
        while not asked:
            await pilot.pause(.05)
        await pilot.press(key)
        await pilot.pause()
        gate.set()
        if key == 'g':
            await _until(pilot, app, '222')
            assert asked == ['KZ', 'RU']
        else:
            await pilot.pause(.3)
            assert type(app.screen).__name__ == 'HelpScreen'


@pytest.mark.parametrize('width', [48, 60, 66, 80])
@pytest.mark.parametrize('lang', ['en', 'ru', 'kk'])
async def test_every_tab_is_in_sight_in_a_narrow_window(width: int, lang: str):
    app = CareerFlowApp(client=mock_client(), show_splash=False, config=UserConfig(lang=lang))
    async with app.run_test(size=(width, 30)) as pilot:
        await pilot.pause()
        assert app.query_one('#tab-applications').region.right <= width


def test_the_command_for_courses_works_in_every_shell(capsys):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={'skill': 'machine learning', 'open': 40, 'share': .1, 'new_7d': 3, 'junior': 2, 'groups': [], 'with_salary': 0, 'professions': [], 'with': []})
    assert main(['--lang', 'en', 'skill', 'machine', 'learning'], client=CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))) == 0
    assert 'careerflow courses "machine learning"' in capsys.readouterr().out  # cmd.exe does not know single quotes


def test_courses_for_several_skills(capsys):
    asked: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        names = json.loads(request.content)['skills_gaps']
        asked.append(names)
        course = {'platform': 'Stepik', 'price_type': 'free'}
        return httpx.Response(200, json={'courses_by_skills': {name: [{**course, 'title': f'{name} course'}] if name != 'zzz' else [] for name in names}})

    def run(*argv: str) -> str:
        assert main(['--lang', 'ru', 'courses', *argv], client=CareerFlowClient(retries=0, transport=httpx.MockTransport(handler))) == 0
        return capsys.readouterr().out

    out = run('python и sql, zzz')
    assert asked == [['python', 'sql', 'zzz']]
    assert 'python course' in out and 'sql course' in out and 'zzz' in out and 'адрес неизвестен' in out
    assert [row['skill'] for row in json.loads(run('python, sql', '--json'))['courses']] == ['python', 'sql']
    assert json.loads(run('rest api', '--json')) == {'skill': 'rest api', 'courses': [{'platform': 'Stepik', 'price_type': 'free', 'title': 'rest api course'}]}


@pytest.mark.parametrize(('typed', 'said'), [
    (['vacancies', '--professon', 'da'], 'Did you mean: --profession?'),
    (['vacancies', '--mising-max=1'], 'Did you mean: --missing-max?'),
    (['vacancies', '--no-cache'], '--no-cache goes before the command: careerflow --no-cache vacancies'),
    (['vacancies', '--timeout', '5'], 'careerflow --timeout 5 vacancies.'),
    (['search', 'run', 'x', '--jsn'], 'Did you mean: --json?'),
    (['vacancies', '--zzzz'], 'careerflow vacancies --help'),
    (['vacancies', 'extra'], 'careerflow vacancies --help'),
    (['--zzzz'], 'Help: careerflow --help'),
    (['mcp', 'install'], 'missing: client. One of: claude-desktop, cursor, claude-code, codex.'),
    (['courses'], 'missing: skill. Help: careerflow courses --help'),
])
def test_a_mistake_in_an_option_says_what_to_type(typed, said, capsys):
    with pytest.raises(SystemExit) as stopped:
        main(typed)
    assert stopped.value.code == 2 and said in capsys.readouterr().err
