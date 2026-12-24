"""The server filters the whole market for direct and saved searches alike, and `new` loses nothing on a busy day."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient, server_exclude
from careerflow_cli.config import UserConfig
from careerflow_cli.export import market_min_salary, parse_min_salary
from careerflow_cli.main import main
from careerflow_cli.mcp_server import tool_search_vacancies
from careerflow_cli.searches import load_seen, save_search

NOW = datetime.now(UTC)
RATES = {'KZT': 1, 'RUB': 5}


def posting(number: int, **extra: Any) -> dict[str, Any]:
    """Number 0 is the newest."""
    return {
        'title': f'Analyst {number}', 'company': f'Company {number}', 'url': f'https://hh.kz/vacancy/{number}', 'source': 'hh',
        'source_id': str(number), 'location_country': 'KZ', 'skills': ['sql', 'excel'],
        'published_at': (NOW - timedelta(minutes=number)).isoformat(), **extra,
    }


class Server:
    """Filters like the real one: `min_salary` is in the market's currency, `exclude` looks at the title."""

    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path not in {'/market/vacancies', '/market/vacancies/match'}:
            return httpx.Response(404)
        query = json.loads(request.content) if request.method == 'POST' else dict(request.url.params)
        self.requests.append((path, query))
        items = sorted(self.items, key=lambda item: item['published_at'], reverse=True)
        if query.get('min_salary'):
            floor = int(query['min_salary']) * RATES['RUB' if str(query.get('country')).upper() == 'RU' else 'KZT']
            items = [i for i in items if i.get('salary_min', 0) * RATES[i.get('salary_currency', 'KZT')] >= floor]
        for term in str(query.get('exclude') or '').lower().split(','):
            items = [i for i in items if not term or term not in i['title'].lower()]
        if path.endswith('/match'):
            known = set(query['skills'])
            items = [{**i, 'matched_skills': [s for s in i['skills'] if s in known],
                      'missing_skills': [s for s in i['skills'] if s not in known]} for i in items]
            if query.get('missing_max') is not None:
                items = [i for i in items if len(i['missing_skills']) <= query['missing_max']]
        offset, limit = int(query.get('offset', 0)), int(query.get('limit', 20))
        return httpx.Response(200, json={'total': len(items), 'offset': offset, 'items': items[offset:offset + limit]})

    def client(self) -> CareerFlowClient:
        return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(self))


@pytest.fixture(autouse=True)
def local_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: tmp_path / 'searches.json')
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: tmp_path / 'seen.json')
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')


def run_json(server: Server, capsys: pytest.CaptureFixture[str], *argv: str) -> Any:
    assert main([*argv, '--json'], client=server.client()) == 0
    return json.loads(capsys.readouterr().out)


def titles(payload: dict[str, Any]) -> list[str]:
    return [item['title'] for item in payload['items']]


def test_threshold_is_sent_in_the_currency_of_the_market() -> None:
    assert market_min_salary(parse_min_salary('200k', default_country='ru'), 'ru') == 200_000
    assert market_min_salary(parse_min_salary('500k'), 'kz') == 500_000
    assert market_min_salary(parse_min_salary('$1k'), 'kz') == 500_000
    assert market_min_salary(parse_min_salary('$1k'), 'ru') == 100_000
    assert market_min_salary(None, 'ru') is None


def test_only_whole_terms_the_server_accepts_are_sent() -> None:
    assert server_exclude(' senior; Lead ') == 'senior; Lead'
    assert server_exclude(None) is None
    assert server_exclude(','.join(f't{n}' for n in range(12))) == ','.join(f't{n}' for n in range(10))
    assert server_exclude('a' * 150 + ',' + 'b' * 60) == 'a' * 150


@pytest.mark.parametrize('extra', [[], ['--fit', '--skills', 'sql']])
def test_a_match_far_down_the_list_is_found(extra: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    server = Server([posting(n) for n in range(120)] + [
        posting(150, title='Paid Analyst', location_country='RU', salary_min=300_000, salary_currency='RUB', salary_period='month'),
        posting(151, title='Paid Senior', location_country='RU', salary_min=400_000, salary_currency='RUB', salary_period='month'),
    ])
    out = run_json(server, capsys, 'vacancies', '--country', 'ru', '--min-salary', '200k', '-x', 'senior', '--no-local', *extra)
    assert titles(out) == ['Paid Analyst']
    assert int(server.requests[-1][1]['min_salary']) == 200_000


async def test_mcp_search_sends_both_filters() -> None:
    server = Server([posting(n) for n in range(80)] + [posting(90, title='Paid', salary_min=700_000), posting(91, title='Paid Lead', salary_min=700_000)])
    async with server.client() as client:
        out = await tool_search_vacancies(client, min_salary='500k', exclude='lead', exclude_seen=False)
    assert [item['title'] for item in out['items']] == ['Paid'] and out['total'] == 1


def test_saved_search_finds_what_the_direct_command_does(capsys: pytest.CaptureFixture[str]) -> None:
    server = Server([posting(n, skills=['java', 'scala', 'kafka', 'sql']) for n in range(100)] + [posting(n) for n in range(100, 104)])
    filters = ['--skills', 'sql,excel', '--fit', '--missing-max', '1']
    direct = titles(run_json(server, capsys, 'vacancies', '--no-local', *filters))
    assert main(['search', 'save', 'fit', *filters], client=server.client()) == 0
    capsys.readouterr()
    assert titles(run_json(server, capsys, 'search', 'run', 'fit')) == direct
    assert len(direct) == 4


def test_new_returns_every_vacancy_since_the_last_check(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    server = Server([posting(n) for n in range(100, 200)])
    save_search('da', {'limit': 15})
    # First check: the newest 15. The rest of the backlog is not news, then or later.
    assert run_json(server, capsys, 'new', 'da')['new_count'] == 15
    assert run_json(server, capsys, 'new', 'da')['new_count'] == 0
    server.items = [posting(n) for n in range(60)] + server.items
    fresh = run_json(server, capsys, 'new', 'da')
    assert titles(fresh) == [f'Analyst {n}' for n in range(60)]
    assert run_json(server, capsys, 'new', 'da')['new_count'] == 0
    assert len(load_seen('da', path=tmp_path / 'seen.json')) == 75


def test_new_by_fit_reads_past_unsuitable_vacancies(capsys: pytest.CaptureFixture[str]) -> None:
    server = Server([posting(200)])
    save_search('fit', {'skills': 'sql,excel', 'fit': True, 'missing_max': 0, 'limit': 5})
    assert run_json(server, capsys, 'new', 'fit')['new_count'] == 1
    server.items += [posting(n, skills=['java']) for n in range(70)] + [posting(n) for n in range(80, 90)]
    assert run_json(server, capsys, 'new', 'fit')['new_count'] == 10
