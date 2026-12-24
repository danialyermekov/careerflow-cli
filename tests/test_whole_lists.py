"""Lists longer than one page: the order, the filters and what counts as seen hold for the whole market."""
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.mcp_server import tool_search_vacancies
from careerflow_cli.searches import load_seen, save_search
from careerflow_cli.seen_store import get_seen_keys

ANALYST, SCIENTIST = 'Data Analyst', 'Data Scientist'


def posting(number: int, profession: str, *, salary: int | None = None, matched: int = 1, missing: int = 1) -> dict[str, Any]:
    return {
        'source': 'hh', 'source_id': str(number), 'url': f'https://hh.kz/vacancy/{number}', 'title': f'{profession} {number}',
        'company': f'Company {number}', 'profession': profession, 'published_at': f'2026-12-{28 - number % 28:02}T10:00:00Z',
        'salary_min': salary, 'salary_max': None, 'salary_currency': 'KZT' if salary else None, 'salary_period': 'month' if salary else None,
        'skills': ['python', 'sql'], 'location_country': 'KZ', 'eligibility': 'kz', 'work_format': 'office',
        'matched_skills': ['python', 'sql', 'git', 'go'][:matched], 'missing_skills': ['docker', 'spark', 'kafka', 'java'][:missing],
    }


class Market:
    """The two list endpoints: filters by profession, sorts and pages like the server."""

    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items
        self.queries: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            query: dict[str, Any] = dict(request.url.params)
        elif request.url.path == '/market/vacancies/match':
            query = json.loads(request.content)
        else:
            return httpx.Response(404)
        self.queries.append(query)
        items = [item for item in self.items if query.get('profession') in (None, item['profession'])]
        keys: dict[str, Callable[[dict[str, Any]], Any]] = {
            'salary': lambda i: i['salary_min'] or -1,
            'fit': lambda i: len(i['matched_skills']) / (len(i['matched_skills']) + len(i['missing_skills'])),
        }
        items.sort(key=keys.get(query.get('sort') or '', lambda i: i['published_at']), reverse=True)
        start = int(query.get('offset') or 0)
        page = items[start:start + int(query.get('limit') or 20)]
        return httpx.Response(200, json={'total': len(items), 'offset': start, 'items': page, 'counts': {'all': len(items)}})


def client(handler: Callable[[httpx.Request], httpx.Response], **options: Any) -> CareerFlowClient:
    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler), **options)


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    return tmp_path / 'careerflow'


def listed(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    return json.loads(capsys.readouterr().out)['items']


@pytest.mark.parametrize('skills', [[], ['--skills', 'python,sql']])
@pytest.mark.parametrize('professions', [['da'], ['ds', 'da']])
def test_the_best_paid_of_the_whole_market_come_first(
    capsys: pytest.CaptureFixture[str], professions: list[str], skills: list[str]
) -> None:
    items = [posting(n, SCIENTIST if n % 2 else ANALYST, salary=n * 1000 if n > 100 else None) for n in range(1, 121)]
    assert main(['vacancies', '--profession', *professions, *skills, '--sort', 'salary', '--limit', '6', '--json'], client=client(Market(items))) == 0
    step = 2 if professions == ['da'] else 1
    assert [item['salary_min'] for item in listed(capsys)] == [120_000 - 1000 * step * i for i in range(6)]


def test_the_closest_vacancies_of_every_profession_are_read_before_merging(capsys: pytest.CaptureFixture[str]) -> None:
    far = [posting(n, SCIENTIST, matched=1, missing=4) for n in range(1, 81)]
    close = [posting(n, ANALYST, matched=3, missing=1) for n in range(101, 161)]
    assert main(['vacancies', '--profession', 'ds', 'da', '--skills', 'python', '--fit', '--limit', '60', '--json'], client=client(Market([*far, *close]))) == 0
    assert {item['profession'] for item in listed(capsys)} == {ANALYST}


def test_unseen_vacancies_are_looked_for_past_the_first_page(capsys: pytest.CaptureFixture[str]) -> None:
    market = Market([posting(n, ANALYST) for n in range(1, 161)])
    shown: list[str] = []
    for _ in range(4):
        assert main(['vacancies', '--exclude-seen', '--mark-seen', '--limit', '40', '--json'], client=client(market)) == 0
        shown += [item['source_id'] for item in listed(capsys)]
    assert len(shown) == len(set(shown)) == 160


async def test_an_agent_gets_every_unseen_vacancy(tmp_path: Path) -> None:
    async with client(Market([posting(n, ANALYST) for n in range(1, 131)])) as api:
        pages = [
            (await tool_search_vacancies(api, limit=20, mark_seen=True, seen_path=tmp_path / 'seen.json'))['returned'] for _ in range(8)
        ]
    assert pages == [20, 20, 20, 20, 20, 20, 10, 0]


def test_a_total_that_was_not_read_to_the_end_is_a_minimum(capsys: pytest.CaptureFixture[str]) -> None:
    market = Market([posting(n, ANALYST, missing=4) for n in range(1, 131)])
    assert main(['vacancies', '--skills', 'python', '--missing-max', '6', '--limit', '5'], client=client(market)) == 0
    assert '50+ total' in capsys.readouterr().out
    assert main(['vacancies', '--skills', 'python', '--missing-max', '6', '--limit', '200', '--json'], client=client(market)) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer['total'] == 130 and 'total_at_least' not in answer


def test_only_what_was_shown_counts_as_seen(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    market = Market([posting(n, ANALYST) for n in range(1, 6)])
    save_search('aa', {'profession': ANALYST})
    save_search('bb', {'profession': SCIENTIST})

    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500) if request.url.params.get('profession') == SCIENTIST else market(request)

    assert main(['new'], client=client(broken)) == 1
    assert not load_seen('aa')
    assert main(['new', 'aa', '-o', str(tmp_path)], client=client(market)) != 0
    assert main(['vacancies', '--mark-seen', '-o', str(tmp_path)], client=client(market)) != 0
    assert not load_seen('aa') and not get_seen_keys()
    capsys.readouterr()
    assert main(['new', 'aa', '--json'], client=client(market)) == 0
    assert json.loads(capsys.readouterr().out)['new_count'] == 5 and len(load_seen('aa')) == 5


def test_numbers_of_the_listing_can_be_marked_as_seen(capsys: pytest.CaptureFixture[str]) -> None:
    market = Market([posting(n, ANALYST) for n in range(1, 6)])
    assert main(['vacancies', '--json'], client=client(market)) == 0
    urls = [item['url'] for item in listed(capsys)]
    assert main(['seen', 'mark', '1', '3-4']) == 0
    assert get_seen_keys() == {urls[0], urls[2], urls[3]}
    assert main(['seen', 'rm', '3']) == 0
    assert get_seen_keys() == {urls[0], urls[3]}
    assert main(['seen', 'mark', '9']) == 2
    assert 'out of range' in capsys.readouterr().err


async def test_other_errors_of_the_list_are_not_an_empty_list() -> None:
    async with client(lambda _: httpx.Response(500)) as api:
        with pytest.raises(ApiError):
            await api.market_vacancies_all(item_filter=lambda _: True)
