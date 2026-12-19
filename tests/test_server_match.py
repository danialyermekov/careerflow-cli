"""Tests for server-side `POST /market/vacancies/match` across MCP and CLI (`vacancies --fit`, `me`, `roi`)."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.mcp_server import tool_match_skills_to_vacancies
from careerflow_cli.seen_store import mark_seen


def _make_item(
    idx: int,
    *,
    source: str = 'freehire',
    matched: list[str] | None = None,
    missing: list[str] | None = None,
    salary_min: int | None = None,
    salary_max: int | None = None,
    currency: str | None = None,
    days_ago: int = 1,
    profession: str = 'Backend Developer',
) -> dict[str, Any]:
    now = datetime.now(UTC)
    matched_list = matched if matched is not None else ['python', 'sql']
    missing_list = missing if missing is not None else ['docker']
    url = f'https://hh.kz/vacancy/{1000 + idx}' if source == 'hh' else f'https://freehire.me/jobs/{1000 + idx}'
    return {
        'id': f'id-{idx}',
        'title': f'Engineer #{idx}',
        'company': f'Company {idx}',
        'profession': profession,
        'source': source,
        'source_id': str(1000 + idx),
        'url': url,
        'location_country': 'KZ' if source == 'hh' else None,
        'location_city': 'almaty' if source == 'hh' else None,
        'work_format': 'office' if source == 'hh' else 'remote',
        'is_remote': source != 'hh',
        'worldwide': source != 'hh',
        'eligibility': 'kz' if source == 'hh' else 'worldwide',
        'salary_min': salary_min,
        'salary_max': salary_max,
        'salary_currency': currency,
        'salary_period': 'month' if salary_min else None,
        'published_at': (now - timedelta(days=days_ago)).isoformat(),
        'skills': [*matched_list, *missing_list],
        'matched_skills': matched_list,
        'missing_skills': missing_list,
        'matchable': True,
    }


async def test_mcp_match_uses_server_counts_top_missing_and_hh_fit(tmp_path: Path) -> None:
    seen_reqs: list[httpx.Request] = []
    store = tmp_path / 'seen.json'

    def handler(request: httpx.Request) -> httpx.Response:
        seen_reqs.append(request)
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            assert body['skills'] == ['python', 'sql', 'docker', 'git', 'postgresql']
            assert body['missing_max'] == 1
            assert body['sort'] == 'fit'
            assert 'country' not in body  # KZ omitted by default
            return httpx.Response(200, json={
                'total': 52,
                'offset': 0,
                'counts': {'all': 1837, 'exact': 5, 'one': 47, 'almost': 419, 'matched': 471},
                'top_missing': [
                    {'skill': 'linux', 'count': 59, 'only_missing': 3},
                    {'skill': 'kubernetes', 'count': 42, 'only_missing': 6},
                ],
                'cities': [{'city': 'almaty', 'count': 30}],
                'items': [
                    _make_item(1, source='hh', matched=['python', 'sql'], missing=[]),
                    _make_item(2, source='freehire', matched=['python', 'sql'], missing=['linux']),
                ],
            })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        res = await tool_match_skills_to_vacancies(
            client,
            skills=['python', 'sql', 'docker', 'git', 'postgresql'],
            missing_max=1,
            limit=20,
            seen_path=store,
        )

    assert len(seen_reqs) == 1
    assert seen_reqs[0].url.path == '/market/vacancies/match'
    assert res['total_open'] == 1837
    assert res['ready_count'] == 52
    assert res['matched_count'] == 52
    assert res['counts'] == {'all': 1837, 'missing_0': 5, 'missing_1': 47, 'missing_2_3': 419}
    assert res['missing_max'] == 1
    assert 'scanned' not in res
    assert res['aggregates']['top_missing_skills'] == [
        {'skill': 'Linux', 'count': 59, 'only_missing': 3},
        {'skill': 'Kubernetes', 'count': 42, 'only_missing': 6},
    ]

    hh_row = next(i for i in res['items'] if i['source'] == 'hh')
    fh_row = next(i for i in res['items'] if i['source'] == 'freehire')
    assert hh_row['fit'] == {'matched': 2, 'total': 2, 'missing': []}
    assert hh_row['skills'] == ['Python', 'SQL']
    assert fh_row['fit'] == {'matched': 2, 'total': 3, 'missing': ['Linux']}


async def test_mcp_match_multi_profession_sums_counts_and_top_missing(tmp_path: Path) -> None:
    profs_requested: list[str | None] = []
    store = tmp_path / 'seen.json'
    shared_item = _make_item(99, source='freehire', matched=['python', 'sql'], missing=['airflow'])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            prof = body.get('profession')
            profs_requested.append(prof)
            if prof == 'Data Scientist':
                return httpx.Response(200, json={
                    'total': 12,
                    'offset': 0,
                    'counts': {'all': 80, 'exact': 2, 'one': 10, 'almost': 20, 'matched': 32},
                    'top_missing': [
                        {'skill': 'pytorch', 'count': 15, 'only_missing': 4},
                        {'skill': 'airflow', 'count': 7, 'only_missing': 2},
                    ],
                    'items': [shared_item, _make_item(1, source='freehire', matched=['python'], missing=['pytorch'])],
                })
            if prof == 'Machine Learning Engineer':
                return httpx.Response(200, json={
                    'total': 8,
                    'offset': 0,
                    'counts': {'all': 50, 'exact': 1, 'one': 7, 'almost': 15, 'matched': 23},
                    'top_missing': [
                        {'skill': 'pytorch', 'count': 10, 'only_missing': 3},
                        {'skill': 'kubernetes', 'count': 9, 'only_missing': 1},
                    ],
                    'items': [shared_item, _make_item(2, source='freehire', matched=['python', 'sql'], missing=[])],
                })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        res = await tool_match_skills_to_vacancies(
            client,
            skills=['python', 'sql'],
            profession='ds, ml',
            missing_max=1,
            limit=10,
            seen_path=store,
        )

    assert set(profs_requested) == {'Data Scientist', 'Machine Learning Engineer'}
    assert res['counts'] == {'all': 130, 'missing_0': 3, 'missing_1': 17, 'missing_2_3': 35}
    assert res['ready_count'] == 20
    assert res['matched_count'] == 20
    assert res['total_open'] == 130
    assert res['aggregates']['top_missing_skills'] == [
        {'skill': 'PyTorch', 'count': 25, 'only_missing': 7},
        {'skill': 'Kubernetes', 'count': 9, 'only_missing': 1},
        {'skill': 'Airflow', 'count': 7, 'only_missing': 2},
    ]
    # Deduplicated across professions (3 unique items, not 4)
    assert len(res['items']) == 3


async def test_mcp_match_missing_max_gt_3_and_none_do_not_send_invalid_param(tmp_path: Path) -> None:
    bodies: list[dict[str, Any]] = []
    store = tmp_path / 'seen.json'
    items = [
        _make_item(1, matched=['python'], missing=['a', 'b', 'c', 'd']),        # 4 missing -> kept for missing_max=4
        _make_item(2, matched=['python'], missing=['a', 'b', 'c', 'd', 'e']),   # 5 missing -> excluded for missing_max=4
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            bodies.append(body)
            return httpx.Response(200, json={
                'total': len(items),
                'offset': 0,
                'counts': {'all': 100, 'exact': 0, 'one': 0, 'almost': 5, 'matched': 5},
                'top_missing': [],
                'items': items,
            })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        res_four = await tool_match_skills_to_vacancies(
            client, skills=['python'], missing_max=4, limit=10, seen_path=store,
        )
        res_none = await tool_match_skills_to_vacancies(
            client, skills=['python'], missing_max=None, limit=10, seen_path=store,
        )

    assert all('missing_max' not in b for b in bodies)
    assert len(res_four['items']) == 1
    assert res_four['items'][0]['title'] == 'Engineer #1'
    assert res_four['matched_count'] == 1
    assert len(res_none['items']) == 2


async def test_mcp_match_paginates_via_offset_when_seen_or_applied_consume_page(tmp_path: Path) -> None:
    store = tmp_path / 'seen.json'
    # Page 1 has 50 items, all marked seen except 0; Page 2 has 3 fresh items.
    page1 = [_make_item(i, source='freehire', matched=['python', 'sql'], missing=[]) for i in range(1, 51)]
    page2 = [_make_item(i, source='freehire', matched=['python', 'sql'], missing=['docker']) for i in range(51, 54)]
    mark_seen([i['url'] for i in page1], bucket='default', path=store)

    offsets_seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            off = int(body.get('offset') or 0)
            offsets_seen.append(off)
            chunk = page1 if off == 0 else (page2 if off == 50 else [])
            return httpx.Response(200, json={
                'total': 53,
                'offset': off,
                'counts': {'all': 200, 'exact': 50, 'one': 3, 'almost': 10, 'matched': 63},
                'top_missing': [{'skill': 'docker', 'count': 3, 'only_missing': 3}],
                'items': chunk,
            })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        res = await tool_match_skills_to_vacancies(
            client, skills=['python', 'sql'], missing_max=1, limit=5, exclude_seen=True, seen_path=store,
        )

    assert offsets_seen == [0, 50]
    assert res['filters']['seen_skipped'] == 50
    assert [i['title'] for i in res['items']] == ['Engineer #51', 'Engineer #52', 'Engineer #53']


def test_cli_vacancies_fit_me_and_roi_use_server_match_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg_path = tmp_path / 'config.toml'
    last_path = tmp_path / 'last_vacancies.json'
    seen_path = tmp_path / 'agent_seen.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.config.config_path', lambda: cfg_path)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.seen_store.seen_store_path', lambda: seen_path)

    paths_called: list[tuple[str, str]] = []
    match_items = [
        _make_item(1, source='freehire', matched=['python', 'sql'], missing=[], salary_min=800000, salary_max=1000000, currency='KZT', days_ago=1),
        _make_item(2, source='freehire', matched=['python', 'sql'], missing=['docker'], salary_min=600000, salary_max=800000, currency='KZT', days_ago=2),
        _make_item(3, source='freehire', matched=['python'], missing=['docker', 'kubernetes'], salary_min=700000, salary_max=900000, currency='KZT', days_ago=3),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        paths_called.append((request.method, request.url.path))
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            is_recent = bool(body.get('published_after'))
            mmax = body.get('missing_max')
            if mmax == 1:
                total = 9 if is_recent else 52
                items = match_items[:2]
            else:
                total = 120
                items = match_items
            return httpx.Response(200, json={
                'total': total,
                'offset': 0,
                'counts': {'all': 1837, 'exact': 5, 'one': 47, 'almost': 419, 'matched': 471},
                'top_missing': [
                    {'skill': 'docker', 'count': 59, 'only_missing': 12},
                    {'skill': 'kubernetes', 'count': 42, 'only_missing': 6},
                ],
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

    # 1. vacancies --fit --missing-max 1
    assert main_mod.main(['vacancies', '--fit', '--missing-max', '1', '--json']) == 0
    vac_out = json.loads(capsys.readouterr().out)
    assert vac_out['total'] == 52
    assert vac_out['counts']['all'] == 1837
    assert vac_out['top_missing'][0] == {'skill': 'Docker', 'count': 59, 'only_missing': 12}

    # 2. me --json
    assert main_mod.main(['me', '--json']) == 0
    me_out = json.loads(capsys.readouterr().out)
    assert me_out['total_open'] == 1837
    assert me_out['matching_now'] == 52
    assert me_out['new_matching'] == 9
    assert me_out['matching_before'] == 43
    assert me_out['top_missing'][0]['skill'] == 'Docker'

    # 3. roi --json
    assert main_mod.main(['roi', '--json']) == 0
    roi_out = json.loads(capsys.readouterr().out)
    assert roi_out['total_open'] == 1837
    assert roi_out['exact_now'] == 5
    assert roi_out['ready_now'] == 52
    docker_row = next(s for s in roi_out['skills'] if s['skill'] == 'Docker')
    assert docker_row['unlocks_ready'] == 1
    assert docker_row['unlocks_exact'] == 12
    assert docker_row['demand'] == 59

    # None of the 3 commands fell back to GET /market/vacancies
    assert all(path == '/market/vacancies/match' for _, path in paths_called)


def test_roi_one_of_two_and_sample_labeling_in_roi_and_me(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from careerflow_cli.api import merge_top_missing
    from careerflow_cli.roi import compute_skill_roi

    # 1. merge_top_missing preserves and sums one_of_two when provided
    merged = merge_top_missing([
        [{'skill': 'docker', 'count': 30, 'only_missing': 5, 'one_of_two': 14}],
        [{'skill': 'docker', 'count': 20, 'only_missing': 3, 'one_of_two': 9}],
    ])
    assert merged[0]['one_of_two'] == 23

    sample_items = [
        _make_item(1, source='freehire', matched=['python', 'sql'], missing=['docker'], salary_min=800000, currency='KZT'),
        _make_item(2, source='freehire', matched=['python'], missing=['docker', 'k8s'], salary_min=900000, currency='KZT'),
    ]
    counts = {'all': 1837, 'exact': 5, 'one': 47, 'almost': 419, 'matched': 471}

    # 2. Without one_of_two: scanned must reflect sample size (2), NOT full market (1837)
    res_sample = compute_skill_roi(
        sample_items,
        ['python', 'sql'],
        counts=counts,
        server_top_missing=[{'skill': 'docker', 'count': 59, 'only_missing': 12}],
    )
    assert res_sample['unlocks_ready_source'] == 'sample'
    assert res_sample['scanned'] == 2
    assert res_sample['sampled'] == 2
    assert res_sample['salary_sample_size'] == 2
    assert res_sample['market_total'] == 1837
    docker_s = next(r for r in res_sample['skills'] if r['skill'] == 'Docker')
    assert docker_s['unlocks_ready'] == 1

    # 3. With one_of_two: unlocks_ready comes from server one_of_two (full market)
    res_market = compute_skill_roi(
        sample_items,
        ['python', 'sql'],
        counts=counts,
        server_top_missing=[{'skill': 'docker', 'count': 59, 'only_missing': 12, 'one_of_two': 38}],
    )
    assert res_market['unlocks_ready_source'] == 'market'
    assert res_market['scanned'] == 1837
    assert res_market['salary_sample_size'] == 2
    docker_m = next(r for r in res_market['skills'] if r['skill'] == 'Docker')
    assert docker_m['unlocks_ready'] == 38
    # k8s is only in the two sampled postings, so it is not ranked next to whole-market counts.
    assert [r['skill'] for r in res_market['skills']] == ['Docker']

    # 4. Terminal & Markdown output for `roi` and `me` explicitly label sample sizes
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en', skills=['python', 'sql']))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match':
            return httpx.Response(200, json={
                'total': 52,
                'offset': 0,
                'counts': counts,
                'top_missing': [{'skill': 'docker', 'count': 59, 'only_missing': 12}],
                'cities': [],
                'items': sample_items,
            })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main_mod.main(['--no-color', 'roi'], client=client) == 0
    roi_text = capsys.readouterr().out
    assert 'sample 2' in roi_text.lower()
    assert '(of 1 837 postings)' in roi_text.replace('\xa0', ' ')

    assert main_mod.main(['--no-color', 'me'], client=client) == 0
    me_text = capsys.readouterr().out
    assert 'sample of 2' in me_text.lower()

    assert main_mod.main(['me', '--md'], client=client) == 0
    me_md = capsys.readouterr().out
    assert '[sample of 2]' in me_md
