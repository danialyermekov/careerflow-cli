import io
import re
from typing import Any

import httpx
import pytest
from rich.console import Console

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import LANGS
from careerflow_cli.fit import compute_fit
from careerflow_cli.main import main
from careerflow_cli.vacancy_table import print_vacancy_rows

ITEMS: list[dict[str, Any]] = [
    {
        'title': 'Senior Machine Learning Engineer', 'company': 'Kaspi', 'location_city': 'almaty', 'location_country': 'KZ',
        'work_format': 'hybrid', 'seniority': 'senior', 'salary_min': 900000, 'salary_max': 1300000, 'salary_currency': 'KZT',
        'skills': ['python', 'sql', 'docker', 'aws'], 'source': 'hh', 'url': 'https://hh.kz/vacancy/1', 'eligibility': 'kz',
        'published_at': '2026-12-20T00:00:00+00:00',
    },
]


def render(width: int, **options: Any) -> list[str]:
    console = Console(file=io.StringIO(), width=width, color_system=None)
    fits = [compute_fit(item['skills'], ['python', 'sql']) for item in ITEMS]
    print_vacancy_rows(console, ITEMS, title='Open', fits=fits, **options)
    assert isinstance(console.file, io.StringIO)
    return console.file.getvalue().splitlines()


@pytest.mark.parametrize('width', [40, 60, 72, 80, 100, 120, 160, 200])
@pytest.mark.parametrize('lang', LANGS)
def test_the_list_fits_the_window_and_keeps_what_matters(width: int, lang: str):
    lines = render(width, lang=lang)
    assert all(len(line) <= width for line in lines)
    text = ' '.join(' '.join(lines).split())
    assert 'Machine' in text and '…' not in text
    assert '900k–1.3M KZT' in text and '2/4' in text and 'Kaspi' in text


def test_wider_windows_show_more_columns():
    head = {width: ' '.join(render(width)[:4]) for width in (80, 100, 160)}
    assert 'Place' in head[80] and 'Source' not in head[80] and 'Missing' not in head[80]
    assert 'Source' in head[100] and 'Missing' not in head[100]
    assert all(name in head[160] for name in ('Age', 'Missing', 'Lvl', 'Access', 'Source'))


def test_the_skills_to_learn_are_shown_in_80_columns_and_once():
    for width in (80, 100, 160):
        text = ' '.join(' '.join(render(width)).split())
        assert text.count('Docker') == 1 and text.count('AWS') == 1, width
    assert 'Missing: Docker, AWS' in ' '.join(render(80))


def test_a_long_company_name_takes_two_lines_at_most(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setitem(ITEMS[0], 'company', 'Страховая компания Freedom Insurance с очень длинным названием')
    lines = render(80)
    row = next(index for index, line in enumerate(lines) if 'Senior' in line)
    assert 'Страховая' in lines[row] and '…' in lines[row + 1] and len([line for line in lines[row:] if line.strip()]) <= 3


def test_links_get_their_own_line_in_a_narrow_window():
    assert any(line.strip() == ITEMS[0]['url'] for line in render(60, show_urls=True))


def client(items: list[dict[str, Any]]) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(items), 'offset': 0, 'items': items, 'updated': '2026-12-20'})
        return httpx.Response(404)

    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize('lang', ['ru', 'kk'])
def test_the_table_has_no_english_headers_in_other_languages(lang: str, capsys, monkeypatch):
    monkeypatch.setenv('COLUMNS', '200')
    # The language is accepted after the command too.
    assert main(['vacancies', '--lang', lang], client=client(ITEMS)) == 0
    out = capsys.readouterr().out
    assert not re.search(r'\b(Open|Title|Company|Place|Salary|Age|Source|Access|total)\b', out)
    assert main(['--lang', lang, 'vacancies', '--md'], client=client(ITEMS)) == 0
    assert not re.search(r'\b(Title|Company|Place|Salary|Age|Source)\b', capsys.readouterr().out)


def test_nothing_found_names_the_filters_and_a_similar_city(capsys, monkeypatch):
    monkeypatch.setenv('COLUMNS', '200')
    assert main(['vacancies', '--city', 'almty', '--level', 'junior', '--salary-only'], client=client([])) == 0
    out = capsys.readouterr().out
    assert 'city=almty' in out and 'level=junior' in out and 'salary-only' in out and 'Did you mean Almaty?' in out
    assert main(['vacancies', '--city', 'moscow'], client=client([])) == 0
    assert 'add --country ru' in capsys.readouterr().out  # a city of the other market is not misspelt
    assert main(['vacancies', '--city', 'almaty'], client=client([])) == 0
    assert 'Did you mean' not in capsys.readouterr().out
    assert main(['vacancies'], client=client([])) == 0
    assert 'No open vacancies right now.' in capsys.readouterr().out
