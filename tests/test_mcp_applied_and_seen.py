"""Tests for MCP application tracking (`track_application`, `list_applications`) and bucketed `seen` store."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.mcp_server import (
    create_mcp_server,
    tool_list_applications,
    tool_manage_seen,
    tool_match_skills_to_vacancies,
    tool_search_vacancies,
    tool_track_application,
)
from careerflow_cli.seen_store import (
    clear_seen,
    filter_unseen,
    list_seen_summary,
    mark_seen,
    normalize_bucket,
    normalize_seen_key,
    unmark_seen,
)

SAMPLE_VACANCIES = [
    {
        'id': 'v1',
        'title': 'Senior ML Engineer',
        'company': 'Kaspi',
        'profession': 'Machine Learning Engineer',
        'location_country': 'KZ',
        'location_city': 'almaty',
        'work_format': 'office',
        'eligibility': 'kz',
        'skills': ['python', 'sql'],
        'source': 'hh',
        'source_id': '1001',
        'url': 'https://hh.kz/vacancy/1001',
    },
    {
        'id': 'v2',
        'title': 'Remote Data Scientist',
        'company': 'Acme AI',
        'profession': 'Data Scientist',
        'is_remote': True,
        'worldwide': True,
        'eligibility': 'worldwide',
        'salary_min': 4000,
        'salary_max': 6000,
        'salary_currency': 'USD',
        'skills': ['python', 'sql', 'pytorch'],
        'source': 'freehire',
        'source_id': '2002',
        'url': 'https://freehire.me/jobs/2002',
    },
    {
        'id': 'v3',
        'title': 'Analytics Engineer',
        'company': 'DataCorp',
        'profession': 'Data Analyst',
        'is_remote': True,
        'worldwide': True,
        'eligibility': 'worldwide',
        'skills': ['python', 'sql', 'dbt'],
        'source': 'himalayas',
        'source_id': '3003',
        'url': 'https://himalayas.app/jobs/3003',
    },
]


def test_seen_store_url_normalization_and_buckets(tmp_path: Path) -> None:
    store = tmp_path / 'agent_seen.json'

    assert normalize_seen_key('https://hh.kz/vacancy/1001?from=vacancy_search_list#top') == 'https://hh.kz/vacancy/1001'
    assert normalize_seen_key('https://hh.ru/vacancy/999/?query=ml') == 'https://hh.ru/vacancy/999'
    assert (
        normalize_seen_key('https://freehire.me/jobs/2002/?utm_source=cf&ref=1&tab=details#apply')
        == 'https://freehire.me/jobs/2002?tab=details'
    )
    assert normalize_bucket(None) == 'default'
    assert normalize_bucket('ML-KZ') == 'ml-kz'
    with pytest.raises(ValueError, match='Bucket name'):
        normalize_bucket('bad bucket name!')

    added, total = mark_seen(['https://hh.kz/vacancy/1001?from=search'], bucket='ml-kz', path=store)
    assert (added, total) == (1, 1)
    # Duplicate with different query is ignored
    added2, total2 = mark_seen(['https://hh.kz/vacancy/1001'], bucket='ml-kz', path=store)
    assert (added2, total2) == (0, 1)

    mark_seen(['https://freehire.me/jobs/2002'], bucket='ds-ru', path=store)

    # Buckets are independent
    unseen_ml, skipped_ml = filter_unseen(SAMPLE_VACANCIES, bucket='ml-kz', path=store)
    assert skipped_ml == 1
    assert [i['id'] for i in unseen_ml] == ['v2', 'v3']

    unseen_ru, skipped_ru = filter_unseen(SAMPLE_VACANCIES, bucket='ds-ru', path=store)
    assert skipped_ru == 1
    assert [i['id'] for i in unseen_ru] == ['v1', 'v3']

    summary = list_seen_summary(path=store)
    assert summary['total'] == 2
    assert set(summary['buckets'].keys()) == {'ml-kz', 'ds-ru'}

    removed, remaining = unmark_seen(['https://hh.kz/vacancy/1001'], bucket='ml-kz', path=store)
    assert (removed, remaining) == (1, 0)

    cleared = clear_seen(bucket='ds-ru', path=store)
    assert cleared == {'ds-ru': 1}
    assert list_seen_summary(path=store)['total'] == 0


async def test_mcp_seen_toggle_and_buckets_in_search_and_match(tmp_path: Path) -> None:
    store = tmp_path / 'agent_seen.json'

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(SAMPLE_VACANCIES), 'items': SAMPLE_VACANCIES})
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            items = [
                {**SAMPLE_VACANCIES[0], 'matched_skills': ['python', 'sql'], 'missing_skills': []},
                {**SAMPLE_VACANCIES[1], 'matched_skills': ['python', 'sql'], 'missing_skills': ['pytorch']},
                {**SAMPLE_VACANCIES[2], 'matched_skills': ['python', 'sql'], 'missing_skills': ['dbt']},
            ]
            return httpx.Response(200, json={
                'total': 3,
                'offset': 0,
                'counts': {'all': 3, 'exact': 1, 'one': 2, 'almost': 0, 'matched': 3},
                'top_missing': [{'skill': 'pytorch', 'count': 1, 'only_missing': 1}],
                'cities': [],
                'items': items,
            })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        # Agent shows v1 and explicitly marks it seen in bucket "ml"
        marked = await tool_manage_seen(
            action='mark',
            urls=['https://hh.kz/vacancy/1001?from=search'],
            bucket='ml',
            seen_path=store,
        )
        assert marked == {'action': 'mark', 'bucket': 'ml', 'added': 1, 'total_in_bucket': 1}

        # Next search in "ml" skips v1 by default (exclude_seen=True)
        res_filtered = await tool_search_vacancies(client, seen_bucket='ml', seen_path=store)
        assert res_filtered['filters']['seen_skipped'] == 1
        assert res_filtered['filters']['seen_bucket'] == 'ml'
        assert [i['url'] for i in res_filtered['items']] == [
            'https://freehire.me/jobs/2002',
            'https://himalayas.app/jobs/3003',
        ]

        # Turning exclude_seen=False returns everything including v1
        res_all = await tool_search_vacancies(client, exclude_seen=False, seen_bucket='ml', seen_path=store)
        assert res_all['filters']['seen_skipped'] == 0
        assert len(res_all['items']) == 3

        # Different bucket ("other") does not hide v1
        res_other = await tool_search_vacancies(client, seen_bucket='other', seen_path=store)
        assert res_other['filters']['seen_skipped'] == 0
        assert len(res_other['items']) == 3

        # match_skills_to_vacancies respects exclude_seen and supports mark_seen=True
        matched = await tool_match_skills_to_vacancies(
            client,
            skills=['python', 'sql'],
            missing_max=1,
            seen_bucket='ml',
            mark_seen=True,
            seen_path=store,
        )
        assert matched['filters']['seen_skipped'] == 1
        assert matched['filters']['marked_seen'] == 2

        # All 3 are now seen in "ml"
        res_empty = await tool_search_vacancies(client, seen_bucket='ml', seen_path=store)
        assert res_empty['returned'] == 0
        assert res_empty['filters']['seen_skipped'] == 3

        # Clear bucket "ml" restores results
        cleared = await tool_manage_seen(action='clear', bucket='ml', seen_path=store)
        assert cleared == {'action': 'clear', 'cleared': {'ml': 3}, 'total_cleared': 3}
        res_after_clear = await tool_search_vacancies(client, seen_bucket='ml', seen_path=store)
        assert res_after_clear['returned'] == 3


async def test_mcp_track_and_list_applications_with_auth_and_hide_applied(tmp_path: Path) -> None:
    store = tmp_path / 'agent_seen.json'
    apps_db: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(SAMPLE_VACANCIES), 'items': SAMPLE_VACANCIES})
        if path == '/applications/import' and request.method == 'POST':
            body = json.loads(request.content)
            return httpx.Response(200, json={
                'source': 'hh',
                'source_id': '1001',
                'title': 'Senior ML Engineer',
                'company': 'Kaspi',
                'url': body['url'],
                'description': 'Full description never returned by MCP',
            })
        if path == '/applications' and request.method == 'POST':
            body = json.loads(request.content)
            existing = next(
                (a for a in apps_db if a.get('source') == body.get('source') and a.get('source_id') == body.get('source_id')),
                None,
            )
            if existing is not None:
                return httpx.Response(200, json=existing)
            created_item = {
                'id': 'app-1001-full-uuid',
                'source': body.get('source'),
                'source_id': body.get('source_id'),
                'title': body.get('title') or 'Senior ML Engineer',
                'company': body.get('company') or 'Kaspi',
                'url': body.get('url') or 'https://hh.kz/vacancy/1001',
                'status': body.get('status') or 'applied',
                'note': body.get('note'),
                'reason': None,
                'description': 'Should be stripped',
                'updated_at': '2026-12-19T02:00:00Z',
            }
            apps_db.append(created_item)
            return httpx.Response(201, json=created_item)
        if path.startswith('/applications/') and request.method == 'PATCH':
            app_id = path.split('/')[-1]
            body = json.loads(request.content)
            for app in apps_db:
                if app['id'] == app_id:
                    app.update({k: v for k, v in body.items() if v is not None})
                    return httpx.Response(200, json=app)
            return httpx.Response(404)
        if path == '/applications' and request.method == 'GET':
            return httpx.Response(200, json={
                'items': apps_db,
                'summary': {'total': len(apps_db), 'reached': {'interview': 1}, 'answer_rate': 0.5},
            })
        return httpx.Response(404)

    # 1. Unauthenticated client gets clear login error
    anon_client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with anon_client:
        with pytest.raises(ValueError, match='careerflow login'):
            await tool_track_application(anon_client, url='https://hh.kz/vacancy/1001', seen_path=store)
        with pytest.raises(ValueError, match='careerflow login'):
            await tool_list_applications(anon_client)
        with pytest.raises(ValueError, match='careerflow login'):
            await tool_search_vacancies(anon_client, hide_applied=True, seen_path=store)

    # 2. Signed-in client tracks application, marks seen, updates status, and hides applied in search
    auth_client = CareerFlowClient(transport=httpx.MockTransport(handler), token='cf_test_token', retries=0)
    async with auth_client:
        tracked = await tool_track_application(
            auth_client,
            url='https://hh.kz/vacancy/1001',
            status='applied',
            note='sent cv',
            seen_bucket='ml',
            seen_path=store,
        )
        assert tracked['created'] is True
        assert tracked['marked_seen'] is True
        assert tracked['application']['status'] == 'applied'
        assert tracked['application']['note'] == 'sent cv'
        assert 'description' not in tracked['application']

        # Search with exclude_seen=False shows applied_status badge on v1
        shown = await tool_search_vacancies(auth_client, exclude_seen=False, seen_bucket='ml', seen_path=store)
        v1_row = next(i for i in shown['items'] if i['url'] == 'https://hh.kz/vacancy/1001')
        assert v1_row['applied_status'] == 'applied'

        # Search with hide_applied=True omits v1 even when exclude_seen=False
        hidden = await tool_search_vacancies(
            auth_client,
            exclude_seen=False,
            hide_applied=True,
            seen_bucket='ml',
            seen_path=store,
        )
        assert hidden['filters']['applied_skipped'] == 1
        assert all(i['url'] != 'https://hh.kz/vacancy/1001' for i in hidden['items'])

        # Updating status via URL updates the existing application
        updated = await tool_track_application(
            auth_client,
            url='https://hh.kz/vacancy/1001',
            status='interview',
            note='tech screen Monday',
            seen_bucket='ml',
            seen_path=store,
        )
        assert updated['created'] is False
        assert updated['updated'] is True
        assert updated['application']['status'] == 'interview'

        # Updating via ID prefix also works
        rejected = await tool_track_application(
            auth_client,
            application_id='app-1001',
            status='rejected',
            reason='skills',
            seen_bucket='ml',
            seen_path=store,
        )
        assert rejected['updated'] is True
        assert rejected['application']['status'] == 'rejected'
        assert rejected['application']['reason'] == 'skills'

        listed = await tool_list_applications(auth_client, status='rejected')
        assert listed['total'] == 1
        assert listed['items'][0]['id'] == 'app-1001-full-uuid'
        assert 'description' not in listed['items'][0]

    # 3. Verify server registers all 9 tools
    class _StubMCP:
        def __init__(self, name: str, instructions: str = '') -> None:
            self.tools: dict[str, Any] = {}

        def tool(self, *, name: str, description: str = '') -> Any:
            def dec(fn: Any) -> Any:
                self.tools[name] = fn
                return fn
            return dec

    server = create_mcp_server(
        client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
        fastmcp_cls=_StubMCP,
        seen_path=store,
    )
    assert {'manage_seen', 'track_application', 'list_applications'}.issubset(server.tools.keys())
    err = await server.tools['track_application'](url='https://hh.kz/vacancy/1001')
    assert 'error' in err
    assert 'careerflow login' in err['error']


def test_cli_seen_subcommand_and_vacancies_exclude_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = tmp_path / 'agent_seen.json'
    last_path = tmp_path / 'last_vacancies.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.seen_store.seen_store_path', lambda: store)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(SAMPLE_VACANCIES), 'items': SAMPLE_VACANCIES})
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            items = [
                {**SAMPLE_VACANCIES[0], 'matched_skills': ['python', 'sql'], 'missing_skills': []},
                {**SAMPLE_VACANCIES[1], 'matched_skills': ['python', 'sql'], 'missing_skills': ['pytorch']},
                {**SAMPLE_VACANCIES[2], 'matched_skills': ['python', 'sql'], 'missing_skills': ['dbt']},
            ]
            return httpx.Response(200, json={
                'total': 3,
                'offset': 0,
                'counts': {'all': 3, 'exact': 1, 'one': 2, 'almost': 0, 'matched': 3},
                'top_missing': [{'skill': 'pytorch', 'count': 1, 'only_missing': 1}],
                'cities': [],
                'items': items,
            })
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    orig_init = CareerFlowClient.__init__

    def patched_init(self: CareerFlowClient, *args: Any, **kwargs: Any) -> None:
        kwargs['transport'] = transport
        kwargs['retries'] = 0
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(CareerFlowClient, '__init__', patched_init)

    assert main_mod.main(['seen', 'mark', 'https://hh.kz/vacancy/1001', '--bucket', 'ml', '--json']) == 0
    marked = json.loads(capsys.readouterr().out)
    assert marked == {'action': 'mark', 'bucket': 'ml', 'added': 1, 'total_in_bucket': 1}

    assert main_mod.main(['vacancies', '--exclude-seen', '--seen-bucket', 'ml', '--json']) == 0
    vac_payload = json.loads(capsys.readouterr().out)
    assert vac_payload['seen_skipped'] == 1
    assert vac_payload['seen_bucket'] == 'ml'
    assert len(vac_payload['items']) == 2

    # Without --exclude-seen, CLI returns all 3
    assert main_mod.main(['vacancies', '--mark-seen', '--seen-bucket', 'ml', '--json']) == 0
    vac_all = json.loads(capsys.readouterr().out)
    assert len(vac_all['items']) == 3

    assert main_mod.main(['seen', 'list', '--bucket', 'ml', '--json']) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed['count'] == 3

    assert main_mod.main(['seen', 'clear', '--bucket', 'ml', '--json']) == 0
    cleared = json.loads(capsys.readouterr().out)
    assert cleared['total_cleared'] == 3


async def test_track_application_note_does_not_reset_status(tmp_path: Path) -> None:
    store = tmp_path / 'agent_seen.json'
    apps_db: list[dict[str, Any]] = []
    patch_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == '/applications/import' and request.method == 'POST':
            body = json.loads(request.content)
            return httpx.Response(200, json={
                'source': 'hh', 'source_id': '1001', 'title': 'Data Analyst', 'company': 'Kaspi', 'url': body['url'],
            })
        if path == '/applications' and request.method == 'POST':
            body = json.loads(request.content)
            existing = next((a for a in apps_db if a.get('source_id') == body.get('source_id')), None)
            if existing is not None:
                return httpx.Response(200, json=existing)
            item = {
                'id': 'app-1', 'source': body.get('source'), 'source_id': body.get('source_id'),
                'title': 'Data Analyst', 'company': 'Kaspi', 'url': 'https://hh.kz/vacancy/1001',
                'status': body.get('status') or 'applied', 'note': body.get('note'), 'reason': None,
            }
            apps_db.append(item)
            return httpx.Response(201, json=item)
        if path == '/applications/app-1' and request.method == 'PATCH':
            body = json.loads(request.content)
            patch_bodies.append(body)
            apps_db[0].update(body)
            return httpx.Response(200, json=apps_db[0])
        if path == '/applications' and request.method == 'GET':
            return httpx.Response(200, json={'items': apps_db, 'summary': {'total': len(apps_db)}})
        return httpx.Response(404)

    async with CareerFlowClient(token='tok', transport=httpx.MockTransport(handler), retries=0) as client:
        first = await tool_track_application(client, url='https://hh.kz/vacancy/1001', status='interview', seen_path=store)
        assert first['application']['status'] == 'interview'

        second = await tool_track_application(client, url='https://hh.kz/vacancy/1001', note='recruiter called', seen_path=store)
        assert second['application']['status'] == 'interview'
        assert second['application']['note'] == 'recruiter called'
        assert patch_bodies[-1] == {'note': 'recruiter called'}

        third = await tool_track_application(client, application_id='app-1', note='second note', seen_path=store)
        assert third['application']['status'] == 'interview'
        assert third['application']['note'] == 'second note'
        assert patch_bodies[-1] == {'note': 'second note'}

