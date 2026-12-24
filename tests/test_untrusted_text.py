"""Vacancy titles, companies and cities come from other sites: they are text, not terminal commands or Rich markup."""
import io

import httpx
import pytest
from rich.console import Console

from careerflow_cli.api import CareerFlowClient, without_controls
from careerflow_cli.tui_common import _clip
from careerflow_cli.vacancy_table import print_vacancy_rows

HOSTILE = 'Dev [Remote] [/b]'
ITEM = {
    'title': HOSTILE, 'company': 'Acme [/x]', 'url': 'https://x.kz/a[/b]', 'source': 'x[/b]', 'location_city': 'a[/b]',
    'location_country': 'KZ', 'published_at': '2026-12-20T00:00:00+00:00', 'eligibility': '[/x]',
}


def test_answers_lose_escape_sequences_but_keep_their_text():
    raw = {'items': [{'title': 'A\x1b]52;c;aGk=\x07B\x9b31mC\r', 'note': 'one\n\ttwo', 'n': 1, 'x': None}]}
    assert without_controls(raw) == {'items': [{'title': 'A]52;c;aGk=B31mC', 'note': 'one\n\ttwo', 'n': 1, 'x': None}]}


async def test_client_cleans_what_the_server_sends():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'items': [{'title': 'A\x1b[2JB'}], 'total': 1}))
    async with CareerFlowClient('http://test', transport=transport) as client:
        assert (await client.market_vacancies())['items'][0]['title'] == 'A[2JB'


@pytest.mark.parametrize('width', [60, 180])
def test_brackets_in_a_posting_are_printed_as_they_are(width):
    out = io.StringIO()
    print_vacancy_rows(Console(file=out, width=width), [ITEM], title='Jobs [/q]', show_urls=True)
    text = out.getvalue()
    assert HOSTILE in text and 'Acme [/x]' in text and 'Jobs [/q]' in text


def test_table_cells_of_the_app_are_plain_text():
    assert _clip(HOSTILE, 40).plain == HOSTILE
    assert _clip(HOSTILE, 8).plain == 'Dev [Re…'
