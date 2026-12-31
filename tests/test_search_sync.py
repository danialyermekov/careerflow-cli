"""`search sync` keeps one list of saved searches here and in the account."""
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main
from careerflow_cli.search_sync import account_filters, local_spec
from careerflow_cli.searches import load_searches


class Account:
    """The site's side: /account/searches as the server serves it."""

    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.created = 0

    def add(self, name: str, filters: dict[str, Any], notify: bool = False) -> dict[str, Any]:
        self.created += 1
        self.items.append({'id': f'id-{self.created}', 'name': name, 'filters': filters, 'notify_telegram': notify})
        return self.items[-1]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get('authorization') != 'Bearer tok':
            return httpx.Response(401)
        if request.method == 'GET':
            return httpx.Response(200, json={'items': self.items, 'limit': 10})
        if request.method == 'DELETE':
            kept = [item for item in self.items if item['id'] != request.url.path.rsplit('/', 1)[1]]
            found, self.items = len(kept) < len(self.items), kept
            return httpx.Response(200 if found else 404, json={'deleted': found})
        body = json.loads(request.content)
        if any(item['name'] == body['name'] for item in self.items):
            return httpx.Response(409, json={'detail': 'A saved search with this name already exists.'})
        return httpx.Response(201, json=self.add(body['name'], body['filters'], body['notify_telegram']))


@pytest.fixture
def account(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Account:
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: tmp_path / 'searches.json')
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: tmp_path / 'seen.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    return Account()


def run(account: Account, *argv: str, token: str | None = 'tok') -> int:
    return main(list(argv), client=CareerFlowClient(token=token, retries=0, transport=httpx.MockTransport(account)))


def test_searches_of_both_sides_meet_and_deletions_travel(account: Account, capsys: pytest.CaptureFixture[str]) -> None:
    account.add('Аналитик · Москва', {'country': 'RU', 'profession': 'Data Analyst', 'city': 'moscow', 'fresh_days': 7, 'sort': 'newest'})
    run(account, 'search', 'save', 'go-kz', '-q', 'go', '--min-salary', '500k', '--since', '36h')
    run(account, 'search', 'save', 'two', '--profession', 'da', 'ds')
    capsys.readouterr()

    assert run(account, 'search', 'sync', '--json') == 0
    result = json.loads(capsys.readouterr().out)
    assert result['pulled'] == ['Аналитик · Москва'] and result['pushed'] == ['go-kz'] and list(result['skipped']) == ['two']
    assert load_searches()['Аналитик · Москва'] == {
        'profession': 'Data Analyst', 'city': 'moscow', 'country': 'ru', 'since': '7d', 'account_id': 'id-1'}
    assert account.items[1]['filters'] == {'q': 'go', 'fresh_days': 2, 'min_salary': 500_000, 'has_salary': True}

    assert run(account, 'search', 'sync', '--json') == 0  # nothing left to do
    again = json.loads(capsys.readouterr().out)
    assert not again['pulled'] and not again['pushed'] and not again['removed'] and len(account.items) == 2

    account.items.pop(0)  # deleted on the site
    run(account, 'search', 'sync')
    assert set(load_searches()) == {'go-kz', 'two'}
    assert run(account, 'search', 'rm', 'go-kz') == 0  # and deleted here
    assert account.items == [] and set(load_searches()) == {'two'}


def test_a_search_saved_again_replaces_the_accounts_copy_and_keeps_its_alerts(account: Account) -> None:
    account.add('da', {'profession': 'Data Analyst'}, notify=True)
    run(account, 'search', 'sync')
    run(account, 'search', 'save', 'da', '--profession', 'da', '--city', 'astana')
    run(account, 'search', 'sync')
    assert [(item['filters'], item['notify_telegram']) for item in account.items] == [({'profession': 'Data Analyst', 'city': 'astana'}, True)]
    assert load_searches()['da']['account_id'] == 'id-2' and 'account_changed' not in load_searches()['da']


def test_the_same_name_with_other_filters_is_left_to_the_user(account: Account, capsys: pytest.CaptureFixture[str]) -> None:
    account.add('da', {'profession': 'Data Analyst'})
    account.add('ds', {'profession': 'Data Scientist'})
    run(account, 'search', 'save', 'da', '--profession', 'da', '--city', 'astana')
    run(account, 'search', 'save', 'ds', '--profession', 'ds')
    capsys.readouterr()
    run(account, 'search', 'sync', '--json')
    result = json.loads(capsys.readouterr().out)
    assert list(result['skipped']) == ['da'] and result['linked'] == ['ds'] and len(account.items) == 2
    assert load_searches()['da']['city'] == 'astana'


def test_guests_are_asked_to_sign_in(account: Account, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(account, 'search', 'sync', token=None) == 2
    assert 'careerflow login' in capsys.readouterr().err


@pytest.mark.parametrize('filters', [
    {'profession': 'Data Analyst'}, {'country': 'RU', 'q': 'go', 'exclude': '1c', 'source': 'hh', 'level': 'junior'},
    {'place': 'remote', 'eligibility': 'worldwide', 'work_format': 'remote', 'fresh_days': 3, 'sort': 'salary'},
    {'min_salary': 300_000, 'has_salary': True},
])
def test_the_accounts_filters_survive_the_way_here_and_back(filters: dict[str, Any]) -> None:
    assert account_filters(local_spec(filters)) == filters


def test_sync_under_another_account_unlinks_instead_of_deleting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from careerflow_cli.searches import save_search

    searches_file = tmp_path / 'searches.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: tmp_path / 'seen.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    save_search('da1', {'profession': 'Data Analyst', 'account_id': 'acc-a-1', 'account_owner': 'user-a'})
    save_search('legacy', {'profession': 'Data Scientist', 'account_id': 'acc-a-2'})
    created: list[dict[str, Any]] = []

    def handler_user_b(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/account':
            return httpx.Response(200, json={'id': 'user-b'})
        if request.url.path == '/account/searches' and request.method == 'GET':
            return httpx.Response(200, json={'items': [], 'limit': 10})
        if request.url.path == '/account/searches' and request.method == 'POST':
            created.append(json.loads(request.content))
            return httpx.Response(201, json={'id': 'b-1', **created[-1]})
        return httpx.Response(404)

    rc = main(['search', 'sync'], client=CareerFlowClient(token='tok', retries=0, transport=httpx.MockTransport(handler_user_b)))
    assert rc == 0
    saved = load_searches()
    assert 'da1' in saved and 'account_id' not in saved['da1'] and 'account_owner' not in saved['da1']
    assert 'legacy' in saved and 'account_id' not in saved['legacy']
    assert created == []


async def test_sync_preserves_search_saved_concurrently(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from careerflow_cli.search_sync import sync_searches
    from careerflow_cli.searches import save_search

    searches_file = tmp_path / 'searches.json'
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: tmp_path / 'seen.json')
    save_search('one', {'query': 'py'})

    class ConcurrentClient:
        async def account_searches(self) -> dict[str, Any]:
            return {'items': []}

        async def create_account_search(self, name: str, filters: dict[str, Any], notify_telegram: bool = False) -> dict[str, Any]:
            save_search('added-meanwhile', {'query': 'go'})
            return {'id': '1'}

    await sync_searches(ConcurrentClient(), 'en')  # type: ignore[arg-type]
    assert set(load_searches()) == {'one', 'added-meanwhile'}

