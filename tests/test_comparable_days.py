"""A change is measured from the first comparable day: across a change of the counting rules there is no growth to show."""
import csv
import io
import json
from typing import Any

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.charts import comparable_since
from careerflow_cli.main import main

DAYS = ['2026-12-23', '2026-12-24', '2026-12-25', '2026-12-26']


def _client(compared_from: str) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            answer: dict[str, Any] = {
                'updated': DAYS[-1], 'compared_from': compared_from, 'snapshot': {'open': 700, 'country': 500, 'remote': 200, 'sources': {}},
                'series': [{'day': day, 'open': count, 'new': 1} for day, count in zip(DAYS, (100, 200, 650, 700), strict=True)],
                'professions': [{'profession': 'Data Analyst', 'open': 70, 'change': 0}], 'skills': [],
            }
        elif request.url.path == '/market/skills/history':
            answer = {
                'updated': DAYS[-1], 'compared_from': compared_from, 'dates': DAYS,
                'skills': [{'skill': 'sql', 'open': 50, 'share': 0.5, 'change': 0.0, 'shares': [0.1, 0.2, 0.5, 0.5]}],
            }
        else:
            answer = {'total': 0, 'offset': 0, 'items': [], 'open': 0, 'junior': 0, 'professions': [], 'groups': [], 'with_salary': 0}
        return httpx.Response(200, json=answer)

    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))


def test_where_the_comparable_days_begin() -> None:
    assert comparable_since(DAYS, DAYS[2]) == 2
    assert comparable_since(DAYS, DAYS[-1]) is None  # the last day alone
    assert comparable_since(DAYS, '2026-12-01') == 0 and comparable_since(DAYS, None) == 0
    assert comparable_since([], None) is None


def test_report_counts_the_change_from_the_first_comparable_day(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['report', '--md'], client=_client(DAYS[2])) == 0
    trend = next(line for line in capsys.readouterr().out.splitlines() if '2026-12-26)' in line)
    assert '2026-12-25 -> 2026-12-26' in trend and '(+50)' in trend

    assert main(['report', '--md'], client=_client(DAYS[-1])) == 0
    trend = next(line for line in capsys.readouterr().out.splitlines() if '2026-12-26)' in line)
    assert '2026-12-23 -> 2026-12-26' in trend and '(+' not in trend


def test_no_change_is_shown_until_two_days_compare(capsys: pytest.CaptureFixture[str]) -> None:
    for command, unknown, known in ((['market'], '│ 70 │ —', '│ 70 │ 0'), (['professions'], '│ 70 │ —', '│ 70 │ 0'),
                                    (['skills', '--trend'], '│ 50 │ —', '│ 50 │ 0.0')):
        for compared_from, expected in ((DAYS[-1], unknown), (DAYS[2], known)):
            assert main(command, client=_client(compared_from)) == 0
            assert expected in ' '.join(capsys.readouterr().out.split())

    assert main(['skills', '--trend', '--csv'], client=_client(DAYS[-1])) == 0
    row = next(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert row['change_pp'] == '' and row['trend'] == '—'  # no line across the change of the rules either
    assert main(['skills', '--trend', '--csv'], client=_client(DAYS[2])) == 0
    row = next(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert row['change_pp'] == '+0.0' and len(row['trend']) == 2


def test_unknown_changes_are_null_and_the_html_chart_starts_where_days_compare(capsys: pytest.CaptureFixture[str]) -> None:
    for compared_from, change in ((DAYS[-1], None), (DAYS[2], 0)):
        assert main(['professions', '--json'], client=_client(compared_from)) == 0
        rows = json.loads(capsys.readouterr().out)
        assert [row['change'] for row in rows if row['profession'] == 'Data Analyst'] == [change]

    assert main(['report', '--html'], client=_client(DAYS[2])) == 0
    chart = capsys.readouterr().out.split('class="trend-svg"')[1].split('</svg>')[0]
    assert '2026-12-25' in chart and '2026-12-23' not in chart
