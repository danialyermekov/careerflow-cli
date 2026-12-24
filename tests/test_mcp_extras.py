"""Tests for new MCP tools (`role_brief`, `get_cities_breakdown`, `get_my_profile`, `saved_searches`), profile auto-fill, compact dates, and warm-up lifespan."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig, save_config
from careerflow_cli.mcp_extras import (
    tool_get_cities_breakdown,
    tool_get_my_profile,
    tool_role_brief,
    tool_saved_searches,
)
from careerflow_cli.mcp_server import (
    _compact_vacancy,
    create_mcp_server,
    tool_match_skills_to_vacancies,
)
from careerflow_cli.searches import save_search


async def test_tool_role_brief_aggregates_all_sections_and_omits_juniors_when_filtered() -> None:
    called_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_paths.append(request.url.path)
        if request.url.path == '/market/history':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 85, 'country': 45, 'remote': 40, 'sources': {'hh': 35, 'freehire': 50}},
                    'series': [{'day': f'2026-12-{day}', 'open': 85, 'new': 11 if day == 18 else 0} for day in range(12, 19)],
                    'skills': [{'skill': 'python', 'share': 0.8, 'open': 68}],
                },
            )
        if request.url.path == '/market/salaries':
            return httpx.Response(
                200,
                json={
                    'with_salary': 14,
                    'groups': [{'currency': 'KZT', 'period': 'month', 'p25': 700000, 'median': 1000000, 'p75': 1400000, 'count': 12}],
                },
            )
        if request.url.path == '/market/juniors':
            return httpx.Response(
                200,
                json={'professions': [{'profession': 'Data Scientist', 'junior': 6, 'open': 85, 'share': 0.071}]},
            )
        if request.url.path == '/market/vacancies':
            return httpx.Response(
                200,
                json={'total': 85, 'items': [], 'cities': [{'city': 'almaty', 'count': 28}, {'city': 'astana', 'count': 17}]},
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        # Unfiltered: includes junior_open & junior_share_pct
        res = await tool_role_brief(client, profession='ds', country='KZ')
        assert res['profession'] == 'Data Scientist'
        assert res['open'] == 85
        assert res['new_7d'] == 11
        assert res['junior_open'] == 6
        assert res['salaries'][0]['median'] == 1000000
        assert res['top_skills'][0]['skill'] == 'Python'
        assert res['top_cities'][0] == {'city': 'almaty', 'label': 'Almaty', 'open': 28}
        assert '/market/juniors' in called_paths

        # Filtered by place or level: MUST NOT call /market/juniors or return unfiltered junior_open
        called_paths.clear()
        res_remote = await tool_role_brief(client, profession='ds', country='KZ', place='remote')
        assert '/market/juniors' not in called_paths
        assert 'junior_open' not in res_remote
        assert 'junior_share_pct' not in res_remote

        called_paths.clear()
        res_senior = await tool_role_brief(client, profession='ds', country='KZ', level='senior')
        assert '/market/juniors' not in called_paths
        assert 'junior_open' not in res_senior


async def test_tool_get_cities_breakdown_uses_server_city_counts_and_labels_sample() -> None:
    items = [
        {
            'id': '1',
            'location_country': 'KZ',
            'location_city': 'almaty',
            'work_format': 'hybrid',
            'salary_min': 900000,
            'salary_currency': 'KZT',
            'salary_period': 'month',
            'skills': ['python', 'sql'],
        },
        {
            'id': '2',
            'location_country': 'KZ',
            'location_city': 'almaty',
            'work_format': 'office',
            'skills': ['python', 'docker'],
        },
        {
            'id': '3',
            'is_remote': True,
            'worldwide': True,
            'eligibility': 'worldwide',
            'work_format': 'remote',
            'skills': ['go'],
        },
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            if eligibility := request.url.params.get('eligibility'):
                return httpx.Response(200, json={'total': {'worldwide': 250, 'kz_listed': 8, 'kz': 942}[eligibility], 'items': []})
            return httpx.Response(
                200,
                json={
                    'total': 1200,
                    'cities': [
                        {'city': 'almaty', 'count': 562},
                        {'city': 'astana', 'count': 310},
                        {'city': 'shymkent', 'count': 40},
                    ],
                    'items': items,
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_get_cities_breakdown(client, country='KZ', top=10)

    assert res['total_open'] == 1200
    assert res['sample_size'] == 3
    assert '3 sampled postings' in res['sample_note']

    # Almaty MUST show authoritative server count 562 (not sampled 2!) and sample metadata clearly separated
    almaty = res['locations'][0]
    assert almaty['slug'] == 'almaty'
    assert almaty['open'] == 562
    assert almaty['count_source'] == 'server'
    assert almaty['sampled_open'] == 2
    assert almaty['sample_formats'] == {'office': 1, 'hybrid': 1, 'remote': 0}
    assert almaty['sample_with_salary'] == 1
    assert almaty['sample_hourly'] == 0
    assert 'sample_salaries' not in almaty  # n=1 < MIN_SALARY_SAMPLE (5)
    assert 'Python' in almaty['sample_top_skills']

    # Server cities with 0 items in sample (astana=310, shymkent=40) still appear with server counts!
    by_slug = {r['slug']: r for r in res['locations']}
    assert by_slug['astana']['open'] == 310
    assert by_slug['astana']['sampled_open'] == 0
    assert by_slug['shymkent']['open'] == 40
    # The remote buckets are counted over the market too: 1200 - 912 in cities - 250 - 8 are elsewhere in the country.
    assert by_slug['__worldwide__']['open'] == 250 and by_slug['__worldwide__']['sampled_open'] == 1
    assert by_slug['__kz_listed__']['open'] == 8 and by_slug['__kz_other__']['open'] == 30


async def test_profile_tool_and_match_auto_skills(tmp_path: Path) -> None:
    cfg_file = tmp_path / 'config.toml'
    searches_file = tmp_path / 'searches.json'
    save_config(UserConfig(lang='ru', country='ru', default_place='remote', skills=['Python', 'SQL']), path=cfg_file)
    save_search('moscow-ds', {'country': 'ru', 'profession': 'Data Scientist'}, path=searches_file)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            return httpx.Response(
                200,
                json={
                    'total': 1,
                    'offset': 0,
                    'counts': {'all': 1, 'exact': 0, 'one': 1, 'almost': 0, 'matched': 1},
                    'top_missing': [{'skill': 'Docker', 'count': 1, 'only_missing': 1}],
                    'items': [
                        {
                            'id': 'fh-1',
                            'title': 'Data Scientist',
                            'company': 'Lab',
                            'source': 'freehire',
                            'url': 'https://freehire.me/jobs/1',
                            'published_at': '2026-12-19T14:22:10+00:00',
                            'skills': ['Python', 'SQL', 'Docker'],
                            'matched_skills': ['Python', 'SQL'],
                            'missing_skills': ['Docker'],
                        },
                    ],
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        prof = await tool_get_my_profile(client, config_file=cfg_file, searches_file=searches_file)
        assert prof['country'] == 'RU'
        assert prof['skills'] == ['Python', 'SQL']
        assert prof['skills_source'] == 'config'
        assert prof['saved_searches'] == ['moscow-ds']

        matched = await tool_match_skills_to_vacancies(
            client,
            skills=None,
            country='RU',
            exclude_seen=False,
            config_file=cfg_file,
        )
        assert matched['skills'] == ['Python', 'SQL']
        assert matched['ready_count'] == 1
        assert matched['items'][0]['published_at'] == '2026-12-19'


async def test_tool_saved_searches_mark_seen_marks_only_shown_and_reports_remaining(tmp_path: Path) -> None:
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    save_search('daily-kz', {'country': 'kz', 'profession': 'Data Scientist', 'city': 'astana'}, path=searches_file)

    all_five = [
        {
            'source': 'hh',
            'source_id': str(i),
            'title': f'DS #{i}',
            'company': 'Bank',
            'url': f'https://hh.kz/vacancy/{i}',
            'salary_min': 1000000,
            'description': 'MUST NOT APPEAR',
        }
        for i in range(1, 6)
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 5, 'items': all_five})
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        # Show limit=2 with mark_seen=True -> MUST mark ONLY the 2 shown items and report remaining_new=3!
        page1 = await tool_saved_searches(
            client,
            action='check_new',
            name='daily-kz',
            mark_seen=True,
            limit=2,
            compact_fn=_compact_vacancy,
            searches_file=searches_file,
            seen_file=seen_file,
        )
        assert page1['total_new'] == 5
        assert page1['total_shown'] == 2
        assert page1['total_remaining_new'] == 3
        rep1 = page1['reports'][0]
        assert rep1['remaining_new'] == 3
        assert len(rep1['items']) == 2
        assert 'description' not in rep1['items'][0]
        assert rep1['items'][0]['salary']

        # Next call sees the remaining 3 unseen vacancies!
        page2 = await tool_saved_searches(
            client,
            action='check_new',
            name='daily-kz',
            mark_seen=True,
            limit=10,
            compact_fn=_compact_vacancy,
            searches_file=searches_file,
            seen_file=seen_file,
        )
        assert page2['total_new'] == 3
        assert page2['total_shown'] == 3
        assert page2['total_remaining_new'] == 0
        assert [i['title'] for i in page2['reports'][0]['items']] == ['DS #3', 'DS #4', 'DS #5']


async def test_mcp_lifespan_background_warmup_uses_valid_days_ge_7() -> None:
    warmed_days: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            days = int(request.url.params.get('days', 0))
            warmed_days.append(days)
            if days < 7:
                return httpx.Response(422, json={'detail': 'days must be >= 7'})
            return httpx.Response(200, json={'snapshot': {'open': 10}, 'series': []})
        return httpx.Response(404)

    class LifespanFakeMCP:
        def __init__(self, name: str, instructions: str = '', lifespan: Any = None) -> None:
            self.name = name
            self.lifespan = lifespan
            self.tools: dict[str, Any] = {}

        def tool(self, *, name: str, description: str) -> Any:
            def dec(fn: Any) -> Any:
                self.tools[name] = fn
                return fn
            return dec

    server = create_mcp_server(
        client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
        fastmcp_cls=LifespanFakeMCP,
        warmup=True,
    )
    assert server.lifespan is not None
    async with server.lifespan(server):
        await asyncio.sleep(0.05)
    assert warmed_days == [7]


@pytest.mark.parametrize('bad_action', ['delete', 'unknown'])
async def test_saved_searches_invalid_action(bad_action: str, tmp_path: Path) -> None:
    async with CareerFlowClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={}))) as client:
        with pytest.raises(ValueError, match='Invalid action'):
            await tool_saved_searches(client, action=bad_action, compact_fn=_compact_vacancy, searches_file=tmp_path / 's.json')
