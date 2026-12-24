"""Optional local JSON vacancy feeds stored in the user's config directory (never uploaded or sent to remote APIs).

Users can drop standard CareerFlow vacancy JSON files at:
- `<config_dir>/local_vacancies.json`
- `<config_dir>/local_sources/*.json`
- or override via `CAREERFLOW_LOCAL_VACANCIES=/path/to/file.json`

Each file may be either a JSON list of vacancy dicts or an object with an `"items"` list.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from careerflow_cli.api import normalize_city
from careerflow_cli.config import config_path, normalize_country


def local_vacancies_paths() -> list[Path]:
    """Return existing local vacancy JSON feed paths in deterministic order."""
    env_override = os.environ.get('CAREERFLOW_LOCAL_VACANCIES', '').strip()
    if env_override:
        p = Path(env_override)
        return [p] if p.is_file() else []

    base = config_path().parent
    paths: list[Path] = []
    primary = base / 'local_vacancies.json'
    if primary.is_file():
        paths.append(primary)
    extra_dir = base / 'local_sources'
    if extra_dir.is_dir():
        paths.extend(sorted(p for p in extra_dir.glob('*.json') if p.is_file()))
    return paths


def load_local_vacancies(paths: list[Path] | None = None) -> list[dict[str, Any]]:
    """Load and deduplicate local vacancy dicts from disk; silently skips unreadable files."""
    files = local_vacancies_paths() if paths is None else paths
    if not files:
        return []

    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for path in files:
        try:
            raw = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        rows = raw.get('items') if isinstance(raw, dict) else raw
        if not isinstance(rows, list):
            continue
        for entry in rows:
            if not isinstance(entry, dict) or not entry.get('title') or not entry.get('url'):
                continue
            key = str(entry.get('id') or entry.get('url')).strip()
            if key in seen:
                continue
            seen.add(key)
            item = dict(entry)
            item.setdefault('source', 'local')
            items.append(item)
    return items


def filter_local_vacancies(
    items: list[dict[str, Any]],
    *,
    professions: list[str] | None = None,
    place: str | None = None,
    level: str | None = None,
    city: str | None = None,
    work_format: str | None = None,
    eligibility: str | None = None,
    q: str | None = None,
    has_salary: bool = False,
    source: str | None = None,
    country: str = 'kz',
) -> list[dict[str, Any]]:
    """Apply standard server-equivalent filters to local vacancy items."""
    if not items:
        return []
    target_country = normalize_country(country).upper()
    prof_set = {p.lower() for p in (professions or []) if p}
    target_city = normalize_city(city) if city else None
    target_fmt = work_format.strip().lower() if work_format else None
    target_elig = eligibility.strip().lower() if eligibility else None
    target_lvl = level.strip().lower() if level else None
    target_src = source.strip().lower() if source else None
    query = q.strip().lower() if q else None

    out: list[dict[str, Any]] = []
    for item in items:
        item_src = str(item.get('source') or 'local').strip().lower()
        if target_src and item_src != target_src:
            continue

        item_country = str(item.get('location_country') or '').strip().upper()
        item_elig = str(item.get('eligibility') or '').strip().lower()
        is_remote = bool(item.get('is_remote')) or str(item.get('work_format') or '').lower() == 'remote'
        worldwide = bool(item.get('worldwide'))

        # Respect target market country unless item is worldwide or explicitly eligible for this country.
        if (
            item_country
            and item_country != target_country
            and not worldwide
            and item_elig != f'{target_country.lower()}_listed'
        ):
            continue

        if prof_set and str(item.get('profession') or '').strip().lower() not in prof_set:
            continue

        if place == 'country' and item_country != target_country:
            continue
        if place == 'remote' and not is_remote:
            continue

        cities = {normalize_city(str(slug or '')) for slug in (item.get('location_city'), *(item.get('other_cities') or ()))}
        if target_city and target_city not in cities:
            continue

        if target_fmt:
            item_fmt = str(item.get('work_format') or ('remote' if is_remote else '')).strip().lower()
            if item_fmt != target_fmt:
                continue

        if target_elig and item_elig != target_elig:
            continue

        if target_lvl:
            item_lvl = str(item.get('seniority') or '').strip().lower()
            if target_lvl == 'junior-1-3':
                if item_lvl not in {'junior', 'middle'}:
                    continue
            elif item_lvl != target_lvl:
                continue

        if has_salary and not (item.get('salary_min') or item.get('salary_max')):
            continue

        if query:
            hay = ' '.join([
                str(item.get('title') or ''),
                str(item.get('company') or ''),
                ' '.join(str(s) for s in (item.get('skills') or [])),
            ]).lower()
            if query not in hay:
                continue

        out.append(item)
    return out
