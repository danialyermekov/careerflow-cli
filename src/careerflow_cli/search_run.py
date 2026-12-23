"""Fetch the vacancies of a saved search. `search run`, `new`, `digest` and the MCP `saved_searches` tool share it, so a
saved search finds what the same `careerflow vacancies` command does: the server filters the whole market, and the
filters it does not know (applied, duplicates, more than 3 missing skills) run on its answer."""
import contextlib
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from careerflow_cli.api import MAX_VACANCIES_LIMIT, ApiError, CareerFlowClient
from careerflow_cli.config import normalize_country
from careerflow_cli.export import (
    applied_status_for,
    dedupe_vacancies,
    filter_by_eligibility,
    filter_exclude,
    filter_min_salary,
    filter_since,
    market_min_salary,
    parse_exclude_terms,
    parse_min_salary,
    parse_since,
    salary_sort_key,
    since_to_published_after,
)
from careerflow_cli.fit import VacancyFit, apply_fit_and_filter, fit_from_match_item, fit_sort_key
from careerflow_cli.searches import vacancy_id

DEFAULT_LIMIT = 50


@dataclass(frozen=True)
class SearchResult:
    items: list[dict[str, Any]]
    fits: list[VacancyFit] | None
    total: int


def _since_last_check(items: list[dict[str, Any]], seen: Collection[str], limit: int) -> list[dict[str, Any]]:
    """The newest `limit` postings, and past them everything down to the oldest one already seen. What is older still was
    open before the first check, so it is not new."""
    last_seen = max((i for i, item in enumerate(items) if vacancy_id(item) in seen), default=len(items) - 1)
    return items[: max(limit, last_seen + 1)]


async def fetch_saved_search(
    client: CareerFlowClient,
    spec: dict[str, Any],
    *,
    user_skills: list[str],
    seen: Collection[str] | None = None,
    applied_map: dict[str, str] | None = None,
    fresh: bool = False,
    now: datetime | None = None,
) -> SearchResult:
    """Run a saved search. With `seen` (the ids of earlier checks) it reads as far back as the oldest of them, so a day
    with more new vacancies than the search's `limit` loses none (up to 200)."""
    country = normalize_country(spec.get('country') or 'kz')
    limit = int(spec.get('limit') or DEFAULT_LIMIT)
    sort_mode = str(spec.get('sort') or ('fit' if spec.get('fit') else 'date'))
    missing_max = spec.get('missing_max')
    published_after = since = min_salary = None
    if spec.get('since'):
        with contextlib.suppress(ValueError):
            since = parse_since(str(spec['since']))
            published_after = since_to_published_after(str(spec['since']), now=now)
    if spec.get('min_salary'):
        with contextlib.suppress(ValueError):
            min_salary = parse_min_salary(str(spec['min_salary']), default_country=country)
    exclude = str(spec['exclude']) if spec.get('exclude') else None
    query: dict[str, Any] = {
        'profession': spec.get('profession'),
        'place': spec.get('place'),
        'level': spec.get('level'),
        'city': spec.get('city'),
        'work_format': spec.get('work_format'),
        'eligibility': spec.get('eligibility'),
        'published_after': published_after,
        'q': spec.get('query'),
        'has_salary': True if (spec.get('salary_only') or spec.get('min_salary')) else None,
        'min_salary': market_min_salary(min_salary, country),
        'exclude': exclude,
        'source': spec.get('source'),
        'country': country,
        'limit': MAX_VACANCIES_LIMIT if seen else limit,
        'fresh': fresh,
    }
    exclude_terms = parse_exclude_terms(exclude)
    hidden = applied_map if spec.get('hide_applied') else None

    def keep(item: dict[str, Any]) -> bool:
        kept = filter_by_eligibility([item], spec.get('eligibility'))
        if since is not None:
            kept = filter_since(kept, since, now=now)
        if min_salary is not None:
            kept = filter_min_salary(kept, min_salary)
        kept = filter_exclude(kept, exclude_terms)
        return bool(kept) and not (hidden and applied_status_for(item, hidden))

    by_fit = bool(spec.get('skills') or spec.get('fit') or sort_mode == 'fit' or missing_max is not None)
    data: dict[str, Any] | None = None
    if by_fit and user_skills:
        # Newest first when looking for new ones: how far back to read is decided by date.
        server_sort = 'newest' if seen is not None else {'date': 'newest', 'salary': 'salary'}.get(sort_mode, 'fit')
        try:
            data = await client.market_vacancies_match_all(
                skills=user_skills, sort=server_sort, missing_max=missing_max, item_filter=keep, **query,
            )
        except ApiError as error:
            if error.status_code not in {404, 405}:  # a server without the match endpoint
                raise
    matched = data is not None
    if data is None:
        data = await client.market_vacancies_all(**query)
    items = [item for item in data.get('items') or [] if keep(item)]
    if seen:
        items = _since_last_check(items, seen, limit)
    if spec.get('dedupe'):
        items, _ = dedupe_vacancies(items, country=country)
    total = int(data.get('total') or 0)

    fits: list[VacancyFit] | None = None
    if user_skills:
        if matched:
            paired = [(item, fit_from_match_item(item, user_skills)) for item in items]
            if sort_mode == 'fit':
                paired.sort(key=lambda pair: fit_sort_key(pair[1]), reverse=True)
        else:
            paired = apply_fit_and_filter(items, user_skills, sort_by_fit=sort_mode == 'fit', missing_max=missing_max)
        if sort_mode == 'salary':
            paired.sort(key=lambda pair: salary_sort_key(pair[0]), reverse=True)
        items, fits = [item for item, _ in paired], [fit for _, fit in paired]
    elif sort_mode == 'salary':
        items.sort(key=salary_sort_key, reverse=True)
    return SearchResult(items, fits, total)
