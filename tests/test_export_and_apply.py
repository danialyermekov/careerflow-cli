"""Tests for vacancy file export (`-o`/`--append`), `--since`, `--sort`, `--hide-applied`, and `apply <N>`."""
import csv
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.export import (
    export_vacancies_to_file,
    filter_since,
    format_vacancy_age,
    format_vacancy_place,
    format_vacancy_salary,
    parse_since,
)
from careerflow_cli.main import main
from careerflow_cli.searches import save_search


def _sample_items(now: datetime) -> list[dict[str, Any]]:
    return [
        {
            'title': 'Senior Data Engineer',
            'company': 'Kaspi.kz',
            'profession': 'Data Engineer',
            'url': 'https://hh.kz/vacancy/101',
            'source': 'hh',
            'source_id': '101',
            'location_country': 'KZ',
            'is_remote': False,
            'worldwide': False,
            'salary_min': 900000,
            'salary_max': 1200000,
            'salary_currency': 'KZT',
            'published_at': (now - timedelta(hours=4)).isoformat(),
            'skills': ['python', 'sql', 'airflow'],
        },
        {
            'title': 'Remote ML Engineer',
            'company': 'Global AI',
            'profession': 'Machine Learning Engineer',
            'url': 'https://himalayas.app/jobs/202',
            'source': 'himalayas',
            'source_id': '202',
            'location_country': None,
            'is_remote': True,
            'worldwide': True,
            'salary_min': 4700,
            'salary_max': 8200,
            'salary_currency': 'USD',
            'published_at': (now - timedelta(days=2)).isoformat(),
            'skills': ['python', 'pytorch', 'docker'],
        },
        {
            'title': 'Legacy Analyst',
            'company': 'OldCorp',
            'profession': 'Data Analyst',
            'url': 'https://hh.kz/vacancy/303',
            'source': 'hh',
            'source_id': '303',
            'location_country': 'KZ',
            'is_remote': True,
            'worldwide': False,
            'salary_min': 350000,
            'salary_max': 500000,
            'salary_currency': 'KZT',
            'published_at': (now - timedelta(days=14)).isoformat(),
            'skills': ['sql', 'excel'],
        },
    ]


def test_formatters_place_salary_age_and_since() -> None:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
    assert format_vacancy_place({'is_remote': False, 'worldwide': False, 'location_country': 'KZ'}) == 'KZ'
    assert format_vacancy_place({'is_remote': True, 'worldwide': False, 'location_country': 'KZ'}) == 'Remote'
    two = {'location_country': 'KZ', 'location_city': 'almaty', 'other_cities': ['astana'], 'work_format': 'office'}
    assert format_vacancy_place(two) == 'Almaty +1 · Office' and format_vacancy_place({**two, 'location_city': None}) == 'Astana · Office'
    assert format_vacancy_place({'is_remote': True, 'worldwide': True, 'location_country': None}) == 'Worldwide'

    assert format_vacancy_salary({'salary_min': 350000, 'salary_max': 500000, 'salary_currency': 'KZT'}) == '350–500k KZT'
    assert format_vacancy_salary({'salary_min': 900000, 'salary_max': 1200000, 'salary_currency': 'KZT'}) == '900k–1.2M KZT'
    assert format_vacancy_salary({'salary_min': 4700, 'salary_max': 8200, 'salary_currency': 'USD'}) == '$4.7–8.2k'
    assert format_vacancy_salary({'salary_min': 800000, 'salary_currency': 'KZT'}) == '800k+ KZT'
    assert format_vacancy_salary({'salary_max': 500000, 'salary_currency': 'KZT'}) == '≤500k KZT'
    assert format_vacancy_salary({'salary_min': 60, 'salary_max': 110, 'salary_currency': 'USD', 'salary_period': 'hourly'}) == '$60–110/hr'
    assert format_vacancy_salary({'salary_min': 35, 'salary_max': 35, 'salary_currency': 'EUR', 'salary_period': 'hour'}) == '€35/hr'
    assert format_vacancy_salary({'salary_min': 60000, 'salary_max': 125000, 'salary_currency': 'EUR', 'salary_period': 'year'}) == '€60–125k/yr'
    assert format_vacancy_salary({'salary_min': 500000, 'salary_max': 700000, 'salary_currency': 'KZT', 'salary_period': 'month'}) == '500–700k KZT'
    assert format_vacancy_salary({}) == '—'

    assert format_vacancy_age(now.isoformat(), 'en', now=now) == 'today'
    assert format_vacancy_age(now.isoformat(), 'ru', now=now) == 'сегодня'
    assert format_vacancy_age(now.isoformat(), 'kk', now=now) == 'бүгін'
    assert format_vacancy_age((now - timedelta(days=5)).isoformat(), 'en', now=now) == '5d'
    assert format_vacancy_age((now - timedelta(days=5)).isoformat(), 'ru', now=now) == '5д'
    assert format_vacancy_age((now - timedelta(days=5)).isoformat(), 'kk', now=now) == '5к'
    assert format_vacancy_age((now - timedelta(days=45)).isoformat(), 'en', now=now) == '1mo'

    assert parse_since('24h') == timedelta(hours=24)
    assert parse_since('7d') == timedelta(days=7)
    assert parse_since('2w') == timedelta(weeks=2)
    with pytest.raises(ValueError):
        parse_since('0d')
    with pytest.raises(ValueError):
        parse_since('yesterday')

    items = _sample_items(now)
    recent = filter_since(items, parse_since('3d'), now=now)
    assert [i['source_id'] for i in recent] == ['101', '202']


@pytest.mark.parametrize('ext', ['.csv', '.json', '.jsonl', '.md'])
def test_export_and_append_deduplicates_all_formats(tmp_path: Path, ext: str) -> None:
    now = datetime.now(UTC)
    batch1 = _sample_items(now)[:2]
    # Batch 2 overlaps on item #2 (himalayas:202) and adds item #3 (hh:303).
    batch2 = _sample_items(now)[1:]
    out_file = tmp_path / f'jobs{ext}'

    added1, skipped1, total1 = export_vacancies_to_file(out_file, batch1, append=False)
    assert (added1, skipped1, total1) == (2, 0, 2)

    added2, skipped2, total2 = export_vacancies_to_file(out_file, batch2, append=True)
    assert (added2, skipped2, total2) == (1, 1, 3)

    if ext == '.csv':
        with out_file.open('r', encoding='utf8', newline='') as fh:
            rows = list(csv.DictReader(fh))
        assert [r['id'] for r in rows] == ['hh:101', 'himalayas:202', 'hh:303']
        assert rows[1]['place'] == 'Worldwide'
    elif ext == '.json':
        data = json.loads(out_file.read_text(encoding='utf8'))
        assert [d['source_id'] for d in data] == ['101', '202', '303']
    elif ext == '.jsonl':
        lines = [json.loads(line) for line in out_file.read_text(encoding='utf8').splitlines() if line.strip()]
        assert [d['source_id'] for d in lines] == ['101', '202', '303']
    else:
        text = out_file.read_text(encoding='utf8')
        assert text.count('https://himalayas.app/jobs/202') == 1
        assert 'https://hh.kz/vacancy/303' in text
        assert '| 3 |' in text


def test_vacancies_cli_sort_since_hide_applied_md_and_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    now = datetime.now(UTC)
    items = _sample_items(now)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})
        if request.url.path == '/applications':
            return httpx.Response(200, json={
                'items': [{'id': 'app-1', 'source': 'hh', 'source_id': '101', 'url': 'https://hh.kz/vacancy/101', 'status': 'interview'}],
                'summary': {'total': 1},
            })
        return httpx.Response(404)

    # 1. --sort salary puts USD $4.7-8.2k (~3.2M KZT eq) ahead of 900k-1.2M KZT and 350-500k KZT.
    anon = CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))
    assert main(['vacancies', '--sort', 'salary', '--json'], client=anon) == 0
    sorted_items = json.loads(capsys.readouterr().out)['items']
    assert [i['source_id'] for i in sorted_items] == ['202', '101', '303']

    # 2. --since 3d drops the 14-day-old posting; --md prints Markdown table.
    assert main(['vacancies', '--since', '3d', '--md'], client=anon) == 0
    md_out = capsys.readouterr().out
    assert '| # | Title | Company | Place | Salary | Age | Source |' in md_out
    assert 'Senior Data Engineer' in md_out and 'Worldwide' in md_out
    assert 'Legacy Analyst' not in md_out

    # 3. Signed-in table marks applied vacancy with [interview]; --hide-applied filters it out.
    authed = CareerFlowClient('https://careerflow.live', token='tok', retries=0, transport=httpx.MockTransport(handler))
    assert main(['vacancies'], client=authed) == 0
    tbl_out = ' '.join(capsys.readouterr().out.split())
    assert '[interview]' in tbl_out
    assert '900k–1.2M KZT' in tbl_out
    assert 'careerflow apply <N>' in tbl_out

    assert main(['vacancies', '--hide-applied', '--json'], client=authed) == 0
    visible = json.loads(capsys.readouterr().out)['items']
    assert [i['source_id'] for i in visible] == ['202', '303']

    # 4. --hide-applied while logged out returns exit 2 with clear guidance.
    assert main(['vacancies', '--hide-applied'], client=anon) == 2
    assert 'careerflow login' in capsys.readouterr().err

    # 5. Export to CSV and append from a second run.
    csv_path = tmp_path / 'out' / 'shortlist.csv'
    assert main(['vacancies', '--since', '1d', '-o', str(csv_path)], client=anon) == 0
    assert 'Exported 1 vacancies' in capsys.readouterr().out
    assert main(['vacancies', '--since', '3d', '-o', str(csv_path), '--append'], client=anon) == 0
    append_out = capsys.readouterr().out
    assert 'Appended 1 new vacancies' in append_out and '1 duplicates skipped' in append_out

    # 6. --append without -o fails with exit 2.
    assert main(['vacancies', '--append'], client=anon) == 2
    assert '--append' in capsys.readouterr().err


def test_apply_by_index_and_new_export_append(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    now = datetime.now(UTC)
    items = _sample_items(now)
    last_file = tmp_path / 'last_vacancies.json'
    searches_file = tmp_path / 'searches.json'
    seen_file = tmp_path / 'seen.json'
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_file)
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_file)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_file)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')

    posted_payloads: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items})
        if request.url.path == '/applications' and request.method == 'GET':
            return httpx.Response(200, json={'items': [], 'summary': {'total': 0}})
        if request.url.path == '/applications' and request.method == 'POST':
            body = json.loads(request.content.decode('utf8'))
            posted_payloads.append(body)
            return httpx.Response(201, json={
                'id': 'app-99991111',
                'title': 'Remote ML Engineer',
                'company': 'Global AI',
                'status': body.get('status', 'applied'),
            })
        return httpx.Response(404)

    authed = CareerFlowClient('https://careerflow.live', token='tok', retries=0, transport=httpx.MockTransport(handler))

    # Empty cache -> exit 2.
    assert main(['apply', '1'], client=authed) == 2
    assert 'Run `careerflow vacancies` first' in capsys.readouterr().err

    # Populate cache via `vacancies`, then `apply 2 --note "sent cv"`.
    assert main(['vacancies'], client=authed) == 0
    capsys.readouterr()
    assert main(['apply', '2', '--note', 'sent cv'], client=authed) == 0
    apply_out = capsys.readouterr().out
    assert 'Tracked' in apply_out and 'Remote ML Engineer' in apply_out
    assert posted_payloads[-1] == {
        'source': 'himalayas',
        'source_id': '202',
        'status': 'applied',
        'note': 'sent cv',
    }

    # Out-of-range and invalid target -> exit 2.
    assert main(['apply', '99'], client=authed) == 2
    assert 'out of range' in capsys.readouterr().err
    assert main(['apply', 'not-a-url'], client=authed) == 2
    assert 'careerflow apply 2' in capsys.readouterr().err

    # `careerflow new` supports `-o ... --append`.
    save_search('de-all', {'limit': 20}, path=searches_file)
    export_file = tmp_path / 'feed.jsonl'
    assert main(['new', 'de-all', '-o', str(export_file), '--append'], client=authed) == 0
    assert 'Appended 3 new vacancies' in capsys.readouterr().out
    lines = [json.loads(line) for line in export_file.read_text(encoding='utf8').splitlines() if line.strip()]
    assert len(lines) == 3


def test_csv_append_handles_semicolon_excel_and_refuses_bad_header(tmp_path: Path) -> None:
    import csv

    from careerflow_cli.export import export_vacancies_to_file

    now = datetime.now(UTC)
    items = _sample_items(now)
    csv_file = tmp_path / 'excel.csv'
    export_vacancies_to_file(csv_file, items[:1])
    # Re-save with semicolon delimiter as Russian Excel does
    with csv_file.open('r', encoding='utf-8', newline='') as fh:
        rows = list(csv.reader(fh))
    with csv_file.open('w', encoding='utf-8-sig', newline='') as fh:
        csv.writer(fh, delimiter=';').writerows(rows)

    added, skipped, total = export_vacancies_to_file(csv_file, items[:2], append=True)
    assert (added, skipped, total) == (1, 1, 2)
    with csv_file.open('r', encoding='utf-8', newline='') as fh:
        result_rows = list(csv.DictReader(fh, delimiter=';'))
    assert len(result_rows) == 2
    assert result_rows[0]['url'] == items[0]['url']
    assert result_rows[1]['url'] == items[1]['url']

    bad_csv = tmp_path / 'bad.csv'
    original = 'name;city\nAlice;Almaty\n'
    bad_csv.write_text(original, encoding='utf-8')
    with pytest.raises(ValueError, match='id.*url'):
        export_vacancies_to_file(bad_csv, items[:1], append=True)
    assert bad_csv.read_text(encoding='utf-8') == original


def test_csv_escapes_spreadsheet_formulas(tmp_path: Path) -> None:
    import csv

    from careerflow_cli.export import export_vacancies_to_file, format_vacancies_csv

    evil = {
        'id': 'evil:1',
        'title': '=HYPERLINK("https://evil.example","Click")',
        'company': '+SUM(1,2)',
        'skills': ['@cmd', '-dash'],
        'source': 'freehire',
        'url': 'https://example.com/1',
    }
    raw_csv = format_vacancies_csv([evil])
    row = next(csv.DictReader(raw_csv.splitlines()))
    assert row['title'].startswith("'=HYPERLINK")
    assert row['company'].startswith("'+SUM")
    assert row['skills'].startswith("'@cmd")

    out = tmp_path / 'safe.csv'
    export_vacancies_to_file(out, [evil])
    saved_row = next(csv.DictReader(out.open(encoding='utf-8', newline='')))
    assert saved_row['title'].startswith("'=HYPERLINK")

