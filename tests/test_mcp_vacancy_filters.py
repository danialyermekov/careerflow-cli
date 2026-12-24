"""TDD tests for MCP vacancy filters: `since`, `min_salary`, `exclude`, and `dedupe`."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.mcp_server import (
    create_mcp_server,
    tool_match_skills_to_vacancies,
    tool_search_vacancies,
)


def _posting(
    idx: int,
    *,
    title: str = 'ML Engineer',
    company: str = 'Kaspi',
    source: str = 'hh',
    city: str = 'almaty',
    work_format: str = 'office',
    salary_min: int | None = None,
    salary_max: int | None = None,
    currency: str | None = None,
    days_ago: int = 1,
    skills: list[str] | None = None,
    matched: list[str] | None = None,
    missing: list[str] | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    url = f'https://hh.kz/vacancy/{idx}' if source == 'hh' else f'https://freehire.me/jobs/{idx}'
    return {
        'id': f'v-{idx}',
        'source': source,
        'source_id': str(idx),
        'title': title,
        'company': company,
        'url': url,
        'location_country': 'KZ',
        'location_city': city,
        'work_format': work_format,
        'eligibility': 'kz',
        'salary_min': salary_min,
        'salary_max': salary_max,
        'salary_currency': currency,
        'salary_period': 'month' if (salary_min or salary_max) else None,
        'published_at': (now - timedelta(days=days_ago)).isoformat(),
        'skills': skills if skills is not None else ['python', 'sql'],
        **({'matched_skills': matched} if matched is not None else {}),
        **({'missing_skills': missing} if missing is not None else {}),
    }


async def test_mcp_search_vacancies_supports_since_min_salary_exclude_and_dedupe(tmp_path: Path) -> None:
    store = tmp_path / 'seen.json'
    reqs: list[httpx.Request] = []
    items = [
        _posting(1, title='Senior ML Engineer', company='Kaspi', source='hh', salary_min=1_200_000, currency='KZT', days_ago=1),
        # Cross-board duplicate of #1 on freehire (same title, company, city, format)
        _posting(2, title='Senior ML Engineer', company='Kaspi', source='freehire', salary_min=1_200_000, currency='KZT', days_ago=1),
        # Excluded keyword ("1c")
        _posting(3, title='1C Developer', company='Corp', source='hh', salary_min=1_000_000, currency='KZT', days_ago=1),
        # Too old (10 days ago vs since="3d")
        _posting(4, title='ML Engineer', company='OldCo', source='hh', salary_min=1_500_000, currency='KZT', days_ago=10),
        # Salary too low (400k KZT vs min_salary="800k")
        _posting(5, title='Junior ML Engineer', company='SmallCo', source='hh', salary_min=400_000, currency='KZT', days_ago=1),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        reqs.append(request)
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'total': len(items),
                'sources': {'hh': 4, 'freehire': 1},
                'with_salary': 5,
                'items': items,
            },
        )

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_search_vacancies(
            client,
            since='3d',
            min_salary='800k',
            exclude='1c',
            dedupe=True,
            exclude_seen=False,
            seen_path=store,
        )

    # Server receives published_after and has_salary=true
    assert reqs[0].url.params.get('published_after')
    assert reqs[0].url.params.get('has_salary') == 'true'
    # Only the deduplicated Kaspi Senior ML Engineer survives all 4 filters
    assert res['returned'] == 1
    assert res['items'][0]['title'] == 'Senior ML Engineer'
    assert res['filters']['deduped_skipped'] == 1
    # Client-side post-filters narrowed the pool -> server root sources/with_salary MUST NOT mislead in aggregates
    assert 'sources' not in res['aggregates']
    assert 'with_salary' not in res['aggregates']

    # Invalid `since` or `min_salary` raises ValueError cleanly
    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        with pytest.raises(ValueError, match='--since'):
            await tool_search_vacancies(client, since='bad', exclude_seen=False, seen_path=store)
        with pytest.raises(ValueError, match='--min-salary'):
            await tool_search_vacancies(client, min_salary='nope', exclude_seen=False, seen_path=store)


async def test_mcp_match_forwards_since_min_salary_exclude_and_supports_dedupe(tmp_path: Path) -> None:
    store = tmp_path / 'seen.json'
    bodies: list[dict[str, Any]] = []
    items = [
        _posting(
            10,
            title='ML Engineer',
            company='Yandex',
            source='hh',
            city='moscow',
            salary_min=300_000,
            currency='RUB',
            days_ago=2,
            matched=['python', 'sql'],
            missing=['docker'],
        ),
        _posting(
            11,
            title='ML Engineer',
            company='Yandex',
            source='freehire',
            city='moscow',
            salary_min=300_000,
            currency='RUB',
            days_ago=2,
            matched=['python', 'sql'],
            missing=['docker'],
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            bodies.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 2,
                    'offset': 0,
                    'sources': {'hh': 1, 'freehire': 1},
                    'with_salary': 2,
                    'counts': {'all': 10, 'exact': 0, 'one': 2, 'almost': 3, 'matched': 5},
                    'top_missing': [{'skill': 'docker', 'count': 2, 'only_missing': 2}],
                    'items': items,
                },
            )
        return httpx.Response(404)

    async with CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) as client:
        res = await tool_match_skills_to_vacancies(
            client,
            skills=['python', 'sql'],
            country='RU',
            city='moscow',
            since='7d',
            min_salary='200k',
            exclude='1c, php',
            dedupe=True,
            exclude_seen=False,
            seen_path=store,
        )

    assert len(bodies) == 1
    body = bodies[0]
    assert body.get('published_after')
    assert body.get('has_salary') is True
    assert body.get('min_salary') == 200_000  # roubles: the server compares in the market's currency
    assert body.get('exclude') == '1c, php'

    assert len(res['items']) == 1
    assert res['filters']['deduped_skipped'] == 1
    assert res['aggregates']['top_missing_skills'] == [{'skill': 'Docker', 'count': 2, 'only_missing': 2}]
    assert 'sources' not in res['aggregates']


def test_mcp_server_registers_new_filter_params_within_schema_budget() -> None:
    pytest.importorskip('mcp')
    srv = create_mcp_server(warmup=False)
    tools = {t.name: t for t in srv._tool_manager.list_tools()}

    for name in ('search_vacancies', 'match_skills_to_vacancies'):
        props = tools[name].parameters['properties']
        for param in ('since', 'min_salary', 'exclude', 'dedupe'):
            assert param in props, f'{name} missing {param}'

    total_desc = sum(len(t.description or '') for t in tools.values())
    assert total_desc < 3200
