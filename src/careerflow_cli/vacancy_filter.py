"""One reading of the vacancy filters that both the server and the CLI apply: `vacancies`, `me`, saved searches and the
MCP tools share it, so the same filters give the same vacancies everywhere."""
from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from careerflow_cli.export import (
    filter_by_eligibility,
    filter_exclude,
    filter_min_salary,
    filter_since,
    market_min_salary,
    parse_exclude_terms,
    parse_min_salary,
    parse_since,
)


@dataclass(frozen=True)
class VacancyFilter:
    country: str
    eligibility: str | None = None
    since: timedelta | None = None
    min_salary_kzt: float | None = None
    exclude: str | None = None
    salary_only: bool = False

    @classmethod
    def parse(
        cls,
        country: str,
        *,
        eligibility: str | None = None,
        since: str | None = None,
        min_salary: str | None = None,
        exclude: str | None = None,
        salary_only: bool = False,
        lenient: bool = False,
    ) -> VacancyFilter:
        """Read the filters as they were typed. A saved search is `lenient`: a value it cannot read is left out."""
        unreadable = contextlib.suppress(ValueError) if lenient else contextlib.nullcontext()
        window = threshold = None
        with unreadable:
            window = parse_since(since) if since and since.strip() else None
        with unreadable:
            threshold = (
                parse_min_salary(min_salary, default_country=country) if min_salary and min_salary.strip() else None
            )
        return cls(
            country=country,
            eligibility=eligibility,
            since=window,
            min_salary_kzt=threshold,
            exclude=exclude.strip() or None if exclude else None,
            salary_only=bool(salary_only or (min_salary and min_salary.strip())),
        )

    @property
    def active(self) -> bool:
        return bool(
            self.eligibility or self.since is not None or self.min_salary_kzt is not None or parse_exclude_terms(self.exclude)
        )

    def query(self, *, now: datetime | None = None) -> dict[str, Any]:
        """The filters as parameters of `market_vacancies_all` and `market_vacancies_match_all`."""
        published_after = None
        if self.since is not None:
            published_after = ((now or datetime.now(UTC)).astimezone(UTC) - self.since).isoformat()
        return {
            'country': self.country,
            'eligibility': self.eligibility,
            'published_after': published_after,
            'has_salary': True if self.salary_only else None,
            'min_salary': market_min_salary(self.min_salary_kzt, self.country),
            'exclude': self.exclude,
        }

    def apply(self, items: list[dict[str, Any]], *, now: datetime | None = None) -> list[dict[str, Any]]:
        """The same filters over an answer, for a server that does not know one of them."""
        kept = filter_by_eligibility(items, self.eligibility)
        if self.since is not None:
            kept = filter_since(kept, self.since, now=now)
        if self.min_salary_kzt is not None:
            kept = filter_min_salary(kept, self.min_salary_kzt)
        return filter_exclude(kept, parse_exclude_terms(self.exclude))
