"""The filters are read once and mean the same in a request and over its answer."""
from datetime import UTC, datetime

import pytest

from careerflow_cli.vacancy_filter import VacancyFilter

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)


def test_the_request_carries_every_filter() -> None:
    filters = VacancyFilter.parse('ru', eligibility='worldwide', since='2d', min_salary='200000', exclude=' senior, 1C ')
    assert filters.query(now=NOW) == {
        'country': 'ru',
        'eligibility': 'worldwide',
        'published_after': '2026-12-18T12:00:00+00:00',
        'has_salary': True,
        'min_salary': 200000,
        'exclude': 'senior, 1C',
    }
    assert filters.active


def test_the_answer_is_filtered_the_same_way() -> None:
    filters = VacancyFilter.parse('kz', since='2d', exclude='senior')
    rows = [
        {'title': 'Analyst', 'published_at': '2026-12-19T10:00:00+00:00'},
        {'title': 'Senior Analyst', 'published_at': '2026-12-19T10:00:00+00:00'},
        {'title': 'Old Analyst', 'published_at': '2026-12-10T10:00:00+00:00'},
    ]
    assert [row['title'] for row in filters.apply(rows, now=NOW)] == ['Analyst']


def test_a_saved_search_leaves_out_what_it_cannot_read() -> None:
    with pytest.raises(ValueError):
        VacancyFilter.parse('kz', since='soon')
    filters = VacancyFilter.parse('kz', since='soon', min_salary='lots', lenient=True)
    assert filters.since is None and filters.min_salary_kzt is None
    assert not VacancyFilter.parse('kz', since=' ', min_salary='', exclude=' ').active
