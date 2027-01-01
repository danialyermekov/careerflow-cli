"""Which professions ask for the same skills as this one, and what is left to learn for each."""
from typing import Any

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.professions import LANGUAGES

LANGUAGE_PROFESSIONS = ('Backend Developer', 'Software Engineer', 'Embedded Engineer')  # a language is a part of these: that they are alike says nothing
AT_LEAST = 3
LISTED = 3


def related_professions(overview: dict[str, Any], profession: str) -> list[dict[str, Any]]:
    """The closest professions first, as on the profession's page of careerflow.live. Compared are the skills named most often in
    the vacancies of each (`skills` of GET /market/professions, most frequent first)."""
    rows = [row for row in overview.get('items') or [] if isinstance(row, dict)]
    languages = [row for row in overview.get('languages') or [] if isinstance(row, dict)]
    own = set(next((row.get('skills') or [] for row in rows + languages if row.get('profession') == profession), []))
    skip = {profession, *(LANGUAGE_PROFESSIONS if profession in LANGUAGES else ())}
    found: list[tuple[tuple[int, int, int], dict[str, Any]]] = []
    for row in rows:
        skills = [str(skill) for skill in row.get('skills') or []]
        shared = [skill for skill in skills if skill in own]
        if row.get('profession') in skip or len(shared) < AT_LEAST:
            continue
        # Of two with as many skills in common, the one where they are asked for more often is closer.
        weight = sum(len(skills) - rank for rank, skill in enumerate(skills) if skill in own)
        open_count = int(row.get('open') or 0)
        found.append(((-len(shared), -weight, -open_count), {
            'profession': row.get('profession'), 'open': open_count,
            'shared': shared, 'to_learn': [skill for skill in skills if skill not in own],
        }))
    return [entry for _, entry in sorted(found, key=lambda pair: pair[0])[:LISTED]]


async def fetch_related(client: CareerFlowClient, profession: str, country: str) -> list[dict[str, Any]]:
    """Nothing when the server cannot say: it only adds to an answer that is complete without it."""
    try:
        return related_professions(await client.market_professions(country=country), profession)
    except ApiError:
        return []
