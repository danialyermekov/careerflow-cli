"""Saved vacancy searches and seen-vacancy ID tracking (capped at 2000 per search)."""
import re
from pathlib import Path
from typing import Any

from careerflow_cli.config import config_path
from careerflow_cli.errors import LocalError
from careerflow_cli.storage import file_lock, read_json_dict, write_json

MAX_SEEN_PER_SEARCH = 2000
MIN_WATCH_SECONDS = 60
_NAME_RE = re.compile(r'^[^\W_][\w .·-]{0,79}$')


def searches_path() -> Path:
    return config_path().parent / 'searches.json'


def seen_path() -> Path:
    return config_path().parent / 'seen_vacancies.json'


def validate_search_name(name: str) -> str:
    clean = name.strip()
    if not _NAME_RE.match(clean):
        raise LocalError(
            'Search name must start with a letter or digit and use only letters, digits, spaces, ".", "_", "-" (max 80 chars).',
            'err_search_name',
        )
    return clean


def vacancy_id(item: dict[str, Any]) -> str:
    src = str(item.get('source') or '').strip().lower()
    sid = str(item.get('source_id') or '').strip()
    if src and sid:
        return f'{src}:{sid}'
    return str(item.get('url') or item.get('title') or '').strip()


def load_searches(*, path: Path | None = None) -> dict[str, dict[str, Any]]:
    raw = read_json_dict(path or searches_path())
    return {str(name): {key: _filter_value(key, value) for key, value in spec.items()} for name, spec in raw.items() if isinstance(spec, dict)}


def _filter_value(key: str, value: Any) -> Any:
    """A number typed by hand in place of a name stays readable, so the search says what is wrong instead of failing."""
    if key in {'limit', 'missing_max'}:
        return value if isinstance(value, int) else int(value) if str(value).isdecimal() else None
    if key == 'profession' and isinstance(value, list):
        return [str(item) for item in value]
    return value if isinstance(value, bool | str | None) else str(value)


def store_searches(searches: dict[str, dict[str, Any]], *, path: Path | None = None) -> None:
    write_json(path or searches_path(), searches)


def save_search(name: str, spec: dict[str, Any], *, path: Path | None = None) -> dict[str, Any]:
    clean_name = validate_search_name(name)
    target = path or searches_path()
    cleaned = {k: v for k, v in spec.items() if v is not None and v is not False and v != ''}  # 0 is a value: missing_max=0
    with file_lock(target):
        all_searches = load_searches(path=target)
        existing = all_searches.get(clean_name, {})
        if account_id := existing.get('account_id'):  # `search sync` replaces the account's copy
            cleaned |= {'account_id': account_id, 'account_changed': True}
            if account_owner := existing.get('account_owner'):
                cleaned['account_owner'] = account_owner
        all_searches[clean_name] = cleaned
        write_json(target, all_searches)
    return cleaned


def remove_search(
    name: str,
    *,
    path: Path | None = None,
    seen_file: Path | None = None,
) -> bool:
    target = path or searches_path()
    with file_lock(target):
        all_searches = load_searches(path=target)
        if name not in all_searches:
            return False
        del all_searches[name]
        write_json(target, all_searches)

    s_target = seen_file or seen_path()
    with file_lock(s_target):
        seen_map = read_json_dict(s_target)
        if name in seen_map:
            del seen_map[name]
            write_json(s_target, seen_map)
    return True


def rename_seen(old: str, new: str, *, path: Path | None = None) -> None:
    """Keep what a search has already shown when its name changes."""
    target = path or seen_path()
    with file_lock(target):
        seen_map = read_json_dict(target)
        if old in seen_map:
            seen_map[new] = seen_map.pop(old)
            write_json(target, seen_map)


def load_seen(name: str, *, path: Path | None = None) -> list[str]:
    raw = read_json_dict(path or seen_path()).get(name)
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
    with file_lock(target):
        seen_map = read_json_dict(target)
        stored = seen_map.get(name)
        existing = [str(x) for x in stored if str(x)] if isinstance(stored, list) else []
        trimmed = list(dict.fromkeys([*existing, *filter(None, ids)]))[-max_ids:]
        seen_map[name] = trimmed
        write_json(target, seen_map)
    return trimmed
