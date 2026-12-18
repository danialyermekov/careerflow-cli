"""Saved vacancy searches and seen-vacancy ID tracking (capped at 2000 per search)."""
import json
import re
from pathlib import Path
from typing import Any

from careerflow_cli.config import config_path

MAX_SEEN_PER_SEARCH = 2000
MIN_WATCH_SECONDS = 60
_NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$')


def searches_path() -> Path:
    return config_path().parent / 'searches.json'


def seen_path() -> Path:
    return config_path().parent / 'seen_vacancies.json'


def validate_search_name(name: str) -> str:
    clean = name.strip()
    if not _NAME_RE.match(clean):
        raise ValueError('Search name must start with a letter/digit and use only A-Z, 0-9, ".", "_", "-" (max 48 chars).')
    return clean


def vacancy_id(item: dict[str, Any]) -> str:
    src = str(item.get('source') or '').strip().lower()
    sid = str(item.get('source_id') or '').strip()
    if src and sid:
        return f'{src}:{sid}'
    return str(item.get('url') or item.get('title') or '').strip()


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json_dict(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')


def load_searches(*, path: Path | None = None) -> dict[str, dict[str, Any]]:
    raw = _read_json_dict(path or searches_path())
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def save_search(name: str, spec: dict[str, Any], *, path: Path | None = None) -> dict[str, Any]:
    clean_name = validate_search_name(name)
    target = path or searches_path()
    all_searches = load_searches(path=target)
    cleaned = {k: v for k, v in spec.items() if v not in (None, '', False)}
    all_searches[clean_name] = cleaned
    _write_json_dict(target, all_searches)
    return cleaned


def remove_search(
    name: str,
    *,
    path: Path | None = None,
    seen_file: Path | None = None,
) -> bool:
    target = path or searches_path()
    all_searches = load_searches(path=target)
    if name not in all_searches:
        return False
    del all_searches[name]
    _write_json_dict(target, all_searches)

    s_target = seen_file or seen_path()
    seen_map = _read_json_dict(s_target)
    if name in seen_map:
        del seen_map[name]
        _write_json_dict(s_target, seen_map)
    return True


def load_seen(name: str, *, path: Path | None = None) -> list[str]:
    raw = _read_json_dict(path or seen_path()).get(name)
    if not isinstance(raw, list):
        return []
    return [str(x) for x in raw if str(x)]


def update_seen(
    name: str,
    ids: list[str],
    *,
    path: Path | None = None,
    max_ids: int = MAX_SEEN_PER_SEARCH,
) -> list[str]:
    target = path or seen_path()
    seen_map = _read_json_dict(target)
    existing = [str(x) for x in (seen_map.get(name) or []) if str(x)] if isinstance(seen_map.get(name), list) else []
    existing_set = set(existing)
    for vid in ids:
        if vid and vid not in existing_set:
            existing.append(vid)
            existing_set.add(vid)
    trimmed = existing[-max_ids:] if len(existing) > max_ids else existing
    seen_map[name] = trimmed
    _write_json_dict(target, seen_map)
    return trimmed
