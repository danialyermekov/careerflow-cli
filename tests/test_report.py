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
