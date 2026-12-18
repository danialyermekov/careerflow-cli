"""Local cache of the last listed vacancies for `careerflow open <N>`."""
import contextlib
import json
from pathlib import Path
from typing import Any

from careerflow_cli.config import config_path


def last_vacancies_path() -> Path:
    return config_path().parent / 'last_vacancies.json'


DISPLAY_FIELDS = (
    'profession', 'seniority', 'location_country', 'location_city', 'work_format', 'is_remote', 'worldwide',
    'eligibility', 'salary_min', 'salary_max', 'salary_currency', 'salary_period', 'matched_skills', 'missing_skills',
)


def save_last_vacancies(items: list[dict[str, Any]], *, path: Path | None = None) -> None:
    target = path or last_vacancies_path()
    compact = [
        {
            'title': str(item.get('title') or ''),
            'company': str(item.get('company') or ''),
            'url': str(item.get('url') or ''),
            'source': str(item.get('source') or ''),
            'source_id': str(item.get('source_id') or ''),
            'published_at': str(item.get('published_at') or ''),
            'skills': list(item.get('skills') or []) if isinstance(item.get('skills'), list) else [],
            # Kept so `careerflow last` shows the same place, level, access and salary as the original listing.
            **{key: item.get(key) for key in DISPLAY_FIELDS if item.get(key) is not None},
        }
        for item in items
    ]
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(compact, ensure_ascii=False, indent=2), encoding='utf8')


def load_last_vacancies(*, path: Path | None = None) -> list[dict[str, Any]]:
    target = path or last_vacancies_path()
    if not target.is_file():
        return []
    try:
        data = json.loads(target.read_text(encoding='utf8'))
    except (OSError, ValueError):
        return []
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []
