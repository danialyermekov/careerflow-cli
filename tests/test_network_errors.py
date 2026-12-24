"""Tests for clean network and Render cold-start error handling without tracebacks."""
import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.tui_screens import SplashScreen

NETWORK_COMMANDS: list[list[str]] = [
    ['market'],
    ['market', 'da'],
    ['juniors'],
    ['professions'],
    ['profession', 'da'],
    ['vacancies'],
    ['match', 'python, sql'],
    ['login', '--no-browser'],
    ['logout'],
    ['whoami'],
    ['applications'],
    ['apply', 'https://hh.kz/vacancy/123'],
    ['history'],
    ['roadmap'],
    ['courses', 'sql'],
    ['ask', 'What should I learn next?'],
    ['telegram'],
]


@pytest.mark.parametrize(
    ('scenario', 'expected_substring'),
    [
        ('connect_error', 'Cannot reach https://careerflow.live'),
        ('read_timeout', 'cold start'),
        ('http_502', 'waking up or temporarily unavailable (HTTP 502)'),
        ('http_503', 'waking up or temporarily unavailable (HTTP 503)'),
        ('http_504', 'waking up or temporarily unavailable (HTTP 504)'),
        ('html_200', 'Unexpected response from https://careerflow.live'),
    ],
)
@pytest.mark.parametrize('argv', NETWORK_COMMANDS, ids=[' '.join(cmd) for cmd in NETWORK_COMMANDS])
def test_all_commands_handle_network_and_cold_start_without_traceback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    scenario: str,
    expected_substring: str,
    argv: list[str],
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('GEMINI_API_KEY', 'test-env-key')
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    def handler(request: httpx.Request) -> httpx.Response:
        if scenario == 'connect_error':
            raise httpx.ConnectError('network down', request=request)
        if scenario == 'read_timeout':
            raise httpx.ReadTimeout('render waking up', request=request)
        if scenario == 'http_502':
            return httpx.Response(502, text='<html>502 Bad Gateway</html>')
        if scenario == 'http_503':
            return httpx.Response(503, text='<html>Service Unavailable</html>')
        if scenario == 'http_504':
            return httpx.Response(504, text='<html>Gateway Timeout</html>')
        return httpx.Response(200, text='<html>Waking up...</html>', headers={'content-type': 'text/html'})

    client = CareerFlowClient(
        'https://careerflow.live',
        token='cf_cli_test_token',
        retries=0,
        retry_delay=0.0,
        transport=httpx.MockTransport(handler),
    )
    rc = main(argv, client=client)
    captured = capsys.readouterr()
    combined = captured.out + captured.err
    normalized = ' '.join(combined.split())
    assert rc == 1
    assert 'Traceback' not in combined
    assert expected_substring in normalized


@pytest.mark.parametrize(
    ('lang', 'unreachable_hint', 'cold_start_hint'),
    [
        ('en', 'Cannot reach', 'cold start'),
        ('ru', 'Нет доступа', 'холодного старта'),
        ('kk', 'қосылу мүмкін болмады', 'суық іске қосылудан'),
    ],
)
def test_network_error_messages_are_localized(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    lang: str,
    unreachable_hint: str,
    cold_start_hint: str,
) -> None:
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError('offline', request=request)

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout('slow wake', request=request)

    c1 = CareerFlowClient('https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(down))
    assert main(['--lang', lang, 'market'], client=c1) == 1
    out1 = ' '.join(capsys.readouterr().out.split())
    assert unreachable_hint in out1 and 'Traceback' not in out1

    c2 = CareerFlowClient('https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(timeout))
    assert main(['--lang', lang, 'market'], client=c2) == 1
    out2 = ' '.join(capsys.readouterr().out.split())
    assert cold_start_hint in out2 and 'Traceback' not in out2


async def test_client_recovers_after_render_cold_start_timeout_and_502() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout('cold start wake', request=request)
        if calls == 2:
            return httpx.Response(502, text='<html>Starting...</html>')
        return httpx.Response(200, json={'snapshot': {'open': 123}})

    async with CareerFlowClient(
        'https://careerflow.live', retries=2, retry_delay=0.0, transport=httpx.MockTransport(handler)
    ) as client:
        data = await client.market_history()
        assert data['snapshot']['open'] == 123
        assert calls == 3


async def test_tui_handles_cold_start_timeout_and_non_json_cleanly() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout('waking up', request=request)

    c1 = CareerFlowClient(
        'https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(timeout_handler)
    )
    app1 = CareerFlowApp(client=c1, show_splash=True, config=UserConfig(lang='ru'))
    async with app1.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.2)
        assert isinstance(app1.screen, SplashScreen)
        status = str(app1.screen.query_one('#splash-status').render())
        assert 'холодного старта' in status
    await c1.aclose()

    def html_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text='<html>Render restarting</html>', headers={'content-type': 'text/html'})

    c2 = CareerFlowClient(
        'https://careerflow.live', retries=0, retry_delay=0.0, transport=httpx.MockTransport(html_handler)
    )
    app2 = CareerFlowApp(client=c2, show_splash=True, config=UserConfig(lang='en'))
    async with app2.run_test(size=(100, 32)) as pilot:
        await pilot.pause(0.2)
        assert isinstance(app2.screen, SplashScreen)
        status = str(app2.screen.query_one('#splash-status').render())
        assert 'Unexpected response' in status
    await c2.aclose()
