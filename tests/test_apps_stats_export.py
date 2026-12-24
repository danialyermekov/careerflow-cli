"""Tests for `careerflow apps stats` and `careerflow apps export`."""
import csv
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.apps_analytics import compute_applications_stats
from careerflow_cli.config import UserConfig
from careerflow_cli.main import main


def _sample_apps(now: datetime) -> list[dict]:
    stale = (now - timedelta(days=10)).isoformat()
    fresh = (now - timedelta(days=1)).isoformat()
    return [
        {
            'id': '11111111-aaaa',
            'title': 'Junior DS',
            'company': 'Kaspi',
            'status': 'interview',
            'source': 'hh',
            'note': 'Tech screen passed',
            'url': 'https://hh.kz/vacancy/1',
            'created_at': stale,
            'updated_at': fresh,
        },
        {
            'id': '22222222-bbbb',
            'title': 'ML Engineer',
            'company': 'GlobalAI',
            'status': 'offer',
            'source': 'freehire',
            'note': 'Remote offer',
            'url': 'https://freehire.me/jobs/2',
            'created_at': stale,
            'updated_at': fresh,
        },
        {
            'id': '33333333-cccc',
            'title': 'Data Analyst',
            'company': 'BankX',
            'status': 'rejected',
            'reason': 'experience',
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/3',
            'created_at': stale,
            'updated_at': fresh,
        },
        {
            'id': '44444444-dddd',
            'title': 'BI Analyst',
            'company': 'RetailCo',
            'status': 'applied',
            'source': 'hh',
            'url': 'https://hh.kz/vacancy/4',
            'created_at': stale,
            'updated_at': stale,  # stale (>7d)
        },
    ]


def test_compute_applications_stats_funnel_and_sources() -> None:
    now = datetime.now(UTC)
    stats = compute_applications_stats(_sample_apps(now), stale_days=7, now=now)
    assert stats['total'] == 4
    assert stats['by_status'] == {'applied': 1, 'interview': 1, 'offer': 1, 'rejected': 1, 'no_response': 0}
    assert stats['response_rate_pct'] == 75.0
    assert stats['interview_rate_pct'] == 50.0
    assert stats['stale_count'] == 1
    assert stats['rejection_reasons'] == [{'reason': 'experience', 'count': 1}]

    by_src = {s['source']: s for s in stats['sources']}
    assert by_src['hh.kz'] == {'source': 'hh.kz', 'total': 3, 'interviews': 1, 'offers': 0, 'interview_rate_pct': 33.3}
    assert by_src['freehire.me'] == {'source': 'freehire.me', 'total': 1, 'interviews': 1, 'offers': 1, 'interview_rate_pct': 100.0}


def test_cli_apps_stats_and_export(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='ru'))

    now = datetime.now(UTC)
    apps = _sample_apps(now)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/applications':
            return httpx.Response(200, json={'items': apps, 'summary': {'total': len(apps)}})
        return httpx.Response(404)

    # stats --json
    client = CareerFlowClient(token='cf_cli_test', transport=httpx.MockTransport(handler), retries=0)
    assert main(['apps', 'stats', '--json'], client=client) == 0
    stats_json = json.loads(capsys.readouterr().out)
    assert stats_json['total'] == 4
    assert stats_json['interview_rate_pct'] == 50.0

    # stats Rich RU output + MD
    assert main(['--lang', 'ru', 'apps', 'stats'], client=client) == 0
    out_ru = capsys.readouterr().out
    assert 'Воронка и статистика откликов' in out_ru
    assert 'hh.kz' in out_ru
    assert 'experience (1)' in out_ru

    assert main(['apps', 'stats', '--md'], client=client) == 0
    assert '| Источник | Отправлено | Собеседований |' in capsys.readouterr().out

    # export stdout CSV
    assert main(['apps', 'export', '--status', 'interview'], client=client) == 0
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert len(rows) == 1
    assert rows[0]['title'] == 'Junior DS'
    assert rows[0]['source'] == 'hh.kz'

    # export to file (.md and .json)
    md_file = tmp_path / 'apps.md'
    assert main(['apps', 'export', '-o', str(md_file)], client=client) == 0
    assert '[Junior DS](https://hh.kz/vacancy/1)' in md_file.read_text(encoding='utf8')
    capsys.readouterr()

    json_file = tmp_path / 'apps.json'
    assert main(['apps', 'export', '-o', str(json_file)], client=client) == 0
    exported = json.loads(json_file.read_text(encoding='utf8'))
    assert exported['total'] == 4
