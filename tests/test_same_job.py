"""A job published again under a new id is shown as one already applied to, and is never hidden for that."""
import io

import pytest
from rich.console import Console

from careerflow_cli.export import applied_status_for, applied_to_same_job, build_applied_map
from careerflow_cli.mcp_server import _compact_vacancy
from careerflow_cli.vacancy_table import print_vacancy_rows

APPLIED = {'source': 'hh', 'source_id': '1', 'url': 'https://hh.kz/vacancy/1', 'title': 'Программист 1С',
           'company': 'ТОО «Kaspi Bank»', 'status': 'interview'}


def _posting(**changes: object) -> dict[str, object]:
    return {**APPLIED, 'source_id': '2', 'url': 'https://hh.kz/vacancy/2', 'status': None, **changes}


@pytest.mark.parametrize('changes', [
    {},
    {'title': 'программист 1C'},  # Latin C
    {'company': 'Kaspi Bank. ИТ Департамент'},
    {'source': 'enbek', 'company': 'KASPI BANK (Алматы)'},
])
def test_another_posting_of_the_job_is_recognised(changes: dict[str, object]) -> None:
    applied = build_applied_map([APPLIED])
    assert applied_status_for(_posting(**changes), applied) is None, '--hide-applied keeps it'
    assert applied_to_same_job(_posting(**changes), applied) == 'interview'


@pytest.mark.parametrize('changes', [{'title': 'Программист 1С junior'}, {'company': 'Halyk Bank'}, {'company': None}, {'title': ''}])
def test_another_job_is_not(changes: dict[str, object]) -> None:
    assert applied_to_same_job(_posting(**changes), build_applied_map([APPLIED])) is None


def test_a_title_without_a_company_matches_nothing() -> None:
    applied = build_applied_map([{**APPLIED, 'company': ''}])
    assert applied_to_same_job(_posting(company=''), applied) is None


def test_the_posting_applied_to_has_its_own_status_only() -> None:
    applied = build_applied_map([APPLIED])
    assert applied_status_for(APPLIED, applied) == 'interview'
    assert applied_to_same_job(APPLIED, applied) is None


def test_the_list_and_mcp_say_so() -> None:
    applied = build_applied_map([APPLIED])
    out = io.StringIO()
    print_vacancy_rows(Console(file=out, width=160), [_posting()], title='Вакансии', lang='ru', applied_map=applied)
    assert 'такая же: интервью' in ' '.join(out.getvalue().lower().split())
    item = _compact_vacancy(_posting(), applied_map=applied)
    assert item['applied_to_same_job'] == 'interview'
    assert 'applied_status' not in item
