"""TDD tests for `careerflow report`: Markdown, self-contained HTML (+ SVG chart), and JSON reports."""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig


def _mock_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    params = dict(request.url.params)
    if path == '/market/history':
        prof = params.get('profession')
        if prof:
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {
                        'open': 112,
                        'country': 74,
                        'remote': 38,
                        'sources': {'hh': 78, 'freehire': 22, 'himalayas': 12},
                    },
                    'series': [
                        {'day': '2026-12-15', 'open': 95, 'new': 11},
                        {'day': '2026-12-17', 'open': 104, 'new': 14},
                        {'day': '2026-12-19', 'open': 112, 'new': 16},
                    ],
                    'skills': [
                        {'skill': 'python', 'share': 0.89},
                        {'skill': 'sql', 'share': 0.72},
                        {'skill': 'pytorch', 'share': 0.41},
                        {'skill': 'mlops', 'share': 0.25},
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'snapshot': {
                    'open': 2035,
                    'country': 1520,
                    'remote': 515,
                    'sources': {'hh': 1600, 'freehire': 280, 'himalayas': 155},
                },
                'series': [
                    *({'day': f'2026-12-{day}', 'open': 1890, 'new': 0} for day in range(11, 15)),
                    {'day': '2026-12-15', 'open': 1900, 'new': 85},
                    {'day': '2026-12-17', 'open': 1980, 'new': 92},
                    {'day': '2026-12-19', 'open': 2035, 'new': 101},
                ],
                'professions': [
                    {'profession': 'Backend Developer', 'open': 480, 'change': 24},
                    {'profession': 'Data Scientist', 'open': 112, 'change': 17},
                    {'profession': 'QA Engineer', 'open': 220, 'change': -5},
                ],
                'skills': [
                    {'skill': 'sql', 'share': 0.42},
                    {'skill': 'python', 'share': 0.36},
                    {'skill': 'docker', 'share': 0.28},
                ],
            },
        )
    if path == '/market/salaries':
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'profession': params.get('profession'),
                'with_salary': 22,
                'groups': [
                    {'currency': 'RUB', 'count': 16, 'p25': 210000, 'median': 300000, 'p75': 420000},
                ],
            },
        )
    if path == '/market/juniors':
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'open': 2035,
                'junior': 310,
                'professions': [
                    {'profession': 'Data Scientist', 'junior': 14, 'open': 112, 'share': 0.125},
                    {'profession': 'Backend Developer', 'junior': 62, 'open': 480, 'share': 0.129},
                ],
            },
        )
    if path == '/market/vacancies':
        return httpx.Response(
            200,
            json={
                'updated': '2026-12-19',
                'total': 112 if params.get('profession') else 2035,
                'with_salary': 25 if params.get('profession') else 610,
                'sources': {'hh': 78, 'freehire': 22, 'himalayas': 12},
                'cities': [
                    {'city': 'almaty', 'count': 562},
                    {'city': 'astana', 'count': 310},
                    {'city': '<script>xss</script>', 'count': 7},
                ],
                'items': [],
            },
        )
    return httpx.Response(404)


def test_report_whole_market_markdown_and_file_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    client = CareerFlowClient(transport=httpx.MockTransport(_mock_handler), retries=0)
    assert main_mod.main(['report', '--country', 'kz'], client=client) == 0
    md = capsys.readouterr().out
    assert '# ' in md
    assert 'Kazakhstan' in md
    assert '2 035' in md or '2,035' in md
    assert '+278' in md
    assert '310 (15.2%)' in md
    assert 'Backend Developer' in md
    assert 'SQL' in md and 'Python' in md
    assert 'Almaty' in md and '562' in md
    assert 'Employer city; may include remote jobs based abroad that accept this country.' in md
    assert '2026-12-19' in md

    out_md = tmp_path / 'kz-market.md'
    client2 = CareerFlowClient(transport=httpx.MockTransport(_mock_handler), retries=0)
    assert main_mod.main(['report', '--country', 'kz', '-o', str(out_md)], client=client2) == 0
    assert out_md.is_file()
    written = out_md.read_text(encoding='utf-8')
    assert 'Backend Developer' in written
    assert 'hh.kz' in written


def test_report_single_role_html_self_contained_svg_and_xss_safe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    out_html = tmp_path / 'ru-ds.html'
    client = CareerFlowClient(transport=httpx.MockTransport(_mock_handler), retries=0)
    assert main_mod.main(['report', 'ds', '--country', 'ru', '-o', str(out_html)], client=client) == 0
    msg = capsys.readouterr().out
    assert 'ru-ds.html' in msg
    assert out_html.is_file()

    html_text = out_html.read_text(encoding='utf-8')
    assert '<!DOCTYPE html>' in html_text
    assert '<svg' in html_text and '<polyline' in html_text
    assert 'Data Scientist' in html_text
    assert 'Russia' in html_text
    assert 'MLOps' in html_text and 'PyTorch' in html_text
    assert '300' in html_text and 'n=16' in html_text or '16' in html_text
    assert 'min_sample' in html_text or '5' in html_text
    assert 'hh.ru' in html_text
    # Zero external CDN scripts/stylesheets
    assert '<script' not in html_text.lower()
    assert '<link ' not in html_text.lower()
    # Dynamic city value must be HTML-escaped (no raw script injection)
    assert '&lt;script&gt;xss&lt;/script&gt;' in html_text


def test_report_json_and_filtered_hides_unfiltered_juniors(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    client = CareerFlowClient(transport=httpx.MockTransport(_mock_handler), retries=0)
    assert main_mod.main(['report', 'ds', '--country', 'ru', '--place', 'remote', '--json'], client=client) == 0
    data = json.loads(capsys.readouterr().out)
    assert data['country'] == 'RU'
    assert data['profession'] == 'Data Scientist'
    assert data['updated'] == '2026-12-19'
    assert data['open'] == 112
    # Junior count from /market/juniors is unfiltered by place/level, so omit when filtered
    assert data['juniors'] is None
    assert data['salaries']['min_sample_per_currency'] == 5
    assert data['top_cities_note'].startswith('Employer city')


def test_report_single_role_header_no_double_parens_and_hides_zero_change_col(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    # Single role MD header must not wrap `Kazakhstan (KZ)` in extra parens.
    client_role = CareerFlowClient(transport=httpx.MockTransport(_mock_handler), retries=0)
    assert main_mod.main(['report', 'ds', '--country', 'kz', '--md'], client=client_role) == 0
    role_md = capsys.readouterr().out
    assert '((KZ))' not in role_md
    assert '(Kazakhstan (KZ))' not in role_md
    assert 'Data Scientist · IT Market Report · Kazakhstan (KZ)' in role_md

    # When every profession has change == 0, omit the Change column in MD and HTML.
    def zero_change_handler(request: httpx.Request) -> httpx.Response:
        resp = _mock_handler(request)
        if request.url.path == '/market/history' and not request.url.params.get('profession'):
            body = resp.json()
            for row in body.get('professions') or []:
                row['change'] = 0
            return httpx.Response(200, json=body)
        return resp

    c_md = CareerFlowClient(transport=httpx.MockTransport(zero_change_handler), retries=0)
    assert main_mod.main(['report', '--country', 'kz', '--md'], client=c_md) == 0
    md_zero = capsys.readouterr().out
    assert '| Profession | Open |' in md_zero
    assert '| Profession | Open | Change |' not in md_zero

    c_html = CareerFlowClient(transport=httpx.MockTransport(zero_change_handler), retries=0)
    assert main_mod.main(['report', '--country', 'kz', '--html'], client=c_html) == 0
    html_zero = capsys.readouterr().out
    assert '<th>Profession</th><th class="num">Open</th></tr>' in html_zero
    assert '<th>Change</th>' not in html_zero


def test_report_multi_profession_markdown_html_and_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    def multi_handler(request: httpx.Request) -> httpx.Response:
        prof = request.url.params.get('profession')
        if request.url.path == '/market/history' and prof == 'Machine Learning Engineer':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 135, 'country': 30, 'remote': 105, 'sources': {'freehire': 53, 'hh': 30}},
                    'series': [
                        {'day': '2026-12-15', 'open': 120, 'new': 12},
                        {'day': '2026-12-19', 'open': 135, 'new': 25},
                    ],
                    'skills': [{'skill': 'python', 'share': 0.62}, {'skill': 'llm', 'share': 0.50}],
                },
            )
        if request.url.path == '/market/salaries' and prof == 'Machine Learning Engineer':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'profession': prof,
                    'with_salary': 17,
                    'groups': [{'currency': 'KZT', 'count': 8, 'p25': 537500, 'median': 700000, 'p75': 912500}],
                },
            )
        if request.url.path == '/market/juniors':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'open': 2035,
                    'junior': 117,
                    'professions': [
                        {'profession': 'Data Scientist', 'junior': 1, 'open': 28, 'share': 0.036},
                        {'profession': 'Machine Learning Engineer', 'junior': 7, 'open': 135, 'share': 0.052},
                    ],
                },
            )
        return _mock_handler(request)

    # 1. Markdown multi-role report
    c_md = CareerFlowClient(transport=httpx.MockTransport(multi_handler), retries=0)
    assert main_mod.main(['report', 'ds', 'ml', '--country', 'kz', '--md'], client=c_md) == 0
    md = capsys.readouterr().out
    assert 'Data Scientist' in md and 'Machine Learning Engineer' in md
    assert '## Comparison' in md
    assert '700 000 KZT' in md
    assert 'LLM' in md
    assert 'Employer city; may include remote jobs based abroad that accept this country.' in md

    # 2. Self-contained HTML multi-role report with unique SVG gradient IDs
    out_html = tmp_path / 'kz-ds-ml.html'
    c_html = CareerFlowClient(transport=httpx.MockTransport(multi_handler), retries=0)
    assert main_mod.main(['report', 'ds', 'ml', '--country', 'kz', '-o', str(out_html)], client=c_html) == 0
    capsys.readouterr()
    html_text = out_html.read_text(encoding='utf-8')
    assert '<!DOCTYPE html>' in html_text
    assert html_text.count('<svg') == 2
    assert 'id="cfArea-0"' in html_text and 'id="cfArea-1"' in html_text
    assert 'Data Scientist' in html_text and 'Machine Learning Engineer' in html_text
    assert '<script' not in html_text.lower()

    # 3. JSON multi-role report
    c_json = CareerFlowClient(transport=httpx.MockTransport(multi_handler), retries=0)
    assert main_mod.main(['report', 'ds', 'ml', '--country', 'kz', '--json'], client=c_json) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['mode'] == 'multi'
    assert payload['professions'] == ['Data Scientist', 'Machine Learning Engineer']
    assert len(payload['reports']) == 2


def test_report_markets_kz_vs_ru_markdown_html_json_and_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    opened_urls: list[str] = []
    monkeypatch.setattr('webbrowser.open', lambda url: opened_urls.append(url) or True)

    def markets_handler(request: httpx.Request) -> httpx.Response:
        ctry = (request.url.params.get('country') or 'KZ').upper()
        if request.url.path == '/market/history':
            if ctry == 'RU':
                return httpx.Response(
                    200,
                    json={
                        'updated': '2026-12-19',
                        'snapshot': {'open': 420, 'country': 380, 'remote': 40, 'sources': {'hh': 390, 'freehire': 30}},
                        'series': [
                            {'day': '2026-12-15', 'open': 390, 'new': 30},
                            {'day': '2026-12-19', 'open': 420, 'new': 45},
                        ],
                        'skills': [
                            {'skill': 'python', 'share': 0.85},
                            {'skill': 'clickhouse', 'share': 0.34},
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'snapshot': {'open': 28, 'country': 13, 'remote': 15, 'sources': {'hh': 8, 'himalayas': 11, 'freehire': 9}},
                    'series': [
                        {'day': '2026-12-15', 'open': 24, 'new': 5},
                        {'day': '2026-12-19', 'open': 28, 'new': 9},
                    ],
                    'skills': [
                        {'skill': 'python', 'share': 0.75},
                        {'skill': 'airflow', 'share': 0.18},
                    ],
                },
            )
        if request.url.path == '/market/salaries':
            if ctry == 'RU':
                return httpx.Response(
                    200,
                    json={
                        'updated': '2026-12-19',
                        'profession': 'Data Scientist',
                        'with_salary': 45,
                        'groups': [{'currency': 'RUB', 'count': 40, 'p25': 220000, 'median': 310000, 'p75': 430000}],
                    },
                )
            return httpx.Response(
                200,
                json={'updated': '2026-12-19', 'profession': 'Data Scientist', 'with_salary': 5, 'groups': []},
            )
        if request.url.path == '/market/juniors':
            if ctry == 'RU':
                return httpx.Response(
                    200,
                    json={
                        'updated': '2026-12-19',
                        'open': 5000,
                        'junior': 600,
                        'professions': [{'profession': 'Data Scientist', 'junior': 35, 'open': 420, 'share': 0.083}],
                    },
                )
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'open': 2035,
                    'junior': 117,
                    'professions': [{'profession': 'Data Scientist', 'junior': 1, 'open': 28, 'share': 0.036}],
                },
            )
        return _mock_handler(request)

    # 1. Markdown KZ vs RU comparison
    c_md = CareerFlowClient(transport=httpx.MockTransport(markets_handler), retries=0)
    assert main_mod.main(['report', 'ds', '--country', 'kz,ru', '--md'], client=c_md) == 0
    md = capsys.readouterr().out
    assert 'Kazakhstan (KZ) vs Russia (RU)' in md
    assert '## Market Comparison' in md
    assert 'ClickHouse' in md and 'Airflow' in md
    assert '310 000' in md

    # 2. HTML KZ vs RU + --open
    out_html = tmp_path / 'kz-vs-ru-ds.html'
    c_html = CareerFlowClient(transport=httpx.MockTransport(markets_handler), retries=0)
    assert main_mod.main(['report', 'ds', '--country', 'all', '-o', str(out_html), '--open'], client=c_html) == 0
    capsys.readouterr()
    html_text = out_html.read_text(encoding='utf-8')
    assert '<!DOCTYPE html>' in html_text
    assert html_text.count('<svg') == 2
    assert 'id="cfArea-0"' in html_text and 'id="cfArea-1"' in html_text
    assert 'Market comparison' in html_text
    assert len(opened_urls) == 1 and opened_urls[0].startswith('file://')

    # 3. JSON KZ vs RU
    c_json = CareerFlowClient(transport=httpx.MockTransport(markets_handler), retries=0)
    assert main_mod.main(['report', 'ds', '--country', 'kz,ru', '--json'], client=c_json) == 0
    data = json.loads(capsys.readouterr().out)
    assert data['mode'] == 'markets'
    assert data['countries'] == ['KZ', 'RU']
    assert data['profession'] == 'Data Scientist'
    assert len(data['reports']) == 2


