"""Tests for cross-process HTTP disk caching on public `/market/*` endpoints."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.http_cache import DiskCache, disk_cache_disabled, is_public_cacheable_path
from careerflow_cli.main import build_parser


def test_only_market_paths_are_cacheable() -> None:
    assert is_public_cacheable_path('/market/history') is True
    assert is_public_cacheable_path('/market/vacancies') is True
    assert is_public_cacheable_path('/market/salaries') is True
    assert is_public_cacheable_path('/applications') is False
    assert is_public_cacheable_path('/me') is False
    assert is_public_cacheable_path('/auth/cli/start') is False
    assert is_public_cacheable_path('/recommendation/learning-path') is False


def test_disk_cache_shared_across_clients_and_never_caches_private(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'snapshot': {'open': 123}, 'series': [], 'skills': []})
        if request.url.path == '/applications':
            return httpx.Response(200, json={'items': [{'id': 'a1'}], 'summary': {'total': 1}})
        return httpx.Response(404)

    cache = DiskCache(tmp_path, ttl=600.0)

    async def scenario() -> None:
        async with CareerFlowClient(
            base_url='https://careerflow.live',
            token='cf_cli_secret',
            transport=httpx.MockTransport(handler),
            disk_cache=cache,
        ) as c1:
            d1 = await c1.market_history(days=7)
            assert d1['snapshot']['open'] == 123
            await c1.list_applications()

        # Second brand-new client (simulates a new CLI process)
        async with CareerFlowClient(
            base_url='https://careerflow.live',
            token='cf_cli_secret',
            transport=httpx.MockTransport(handler),
            disk_cache=cache,
        ) as c2:
            d2 = await c2.market_history(days=7)
            assert d2['snapshot']['open'] == 123
            # Private endpoint must still hit network
            await c2.list_applications()
            # fresh=True bypasses disk cache
            await c2.market_history(days=7, fresh=True)

    asyncio.run(scenario())
    assert calls.count('/market/history') == 2  # initial + fresh=True (middle call served from disk)
    assert calls.count('/applications') == 2  # never cached on disk


def test_disk_cache_expiry_corrupt_and_pruning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache = DiskCache(tmp_path, ttl=60, max_entries=2)
    cache.set('https://careerflow.live', 'GET', '/market/history', {'days': '7'}, {'v': 1})
    hit, data = cache.get('https://careerflow.live', 'GET', '/market/history', {'days': '7'})
    assert hit is True
    assert data == {'v': 1}

    with monkeypatch.context() as later:  # not a sleep: a slow disk took longer than any short lifetime
        now = time.time()
        later.setattr('careerflow_cli.http_cache.time.time', lambda: now + 61)
        hit_after, _ = cache.get('https://careerflow.live', 'GET', '/market/history', {'days': '7'})
    assert hit_after is False

    # Pruning to max_entries=2
    cache2 = DiskCache(tmp_path, ttl=600.0, max_entries=2)
    for i in range(4):
        cache2.set('https://careerflow.live', 'GET', '/market/vacancies', {'offset': str(i)}, {'i': i})
        time.sleep(0.01)
    files = [p for p in tmp_path.iterdir() if p.suffix == '.json']
    assert len(files) == 2

    # Corrupt file is handled silently and deleted
    corrupt_dir = tmp_path / 'corrupt'
    corrupt_cache = DiskCache(corrupt_dir, ttl=600.0)
    corrupt_cache.set('https://careerflow.live', 'GET', '/market/juniors', {'country': 'KZ'}, {'ok': True})
    corrupt_files = [p for p in corrupt_dir.iterdir() if p.suffix == '.json']
    assert len(corrupt_files) == 1
    corrupt_files[0].write_text('{not valid json', encoding='utf-8')
    hit_bad, _ = corrupt_cache.get('https://careerflow.live', 'GET', '/market/juniors', {'country': 'KZ'})
    assert hit_bad is False
    assert not corrupt_files[0].exists()
    assert cache2.clear() == 2


def test_disk_cache_env_and_cli_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('CAREERFLOW_NO_CACHE', raising=False)
    assert disk_cache_disabled() is False
    monkeypatch.setenv('CAREERFLOW_NO_CACHE', '1')
    assert disk_cache_disabled() is True

    parser = build_parser()
    args = parser.parse_args(['--no-cache', 'market'])
    assert args.no_cache is True
