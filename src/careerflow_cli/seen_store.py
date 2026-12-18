"""Bucketed local store for vacancies already shown/seen by an agent or CLI user."""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from careerflow_cli.config import config_path

DEFAULT_SEEN_BUCKET = 'default'
MAX_SEEN_PER_BUCKET = 2000
_BUCKET_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$')
_TRACKING_PARAMS = frozenset({'ref', 'fbclid', 'gclid', 'mc_cid', 'mc_eid'})


def seen_store_path() -> Path:
    return config_path().parent / 'agent_seen.json'


def normalize_bucket(bucket: str | None = None) -> str:
    if bucket is None or not str(bucket).strip():
        return DEFAULT_SEEN_BUCKET
    clean = str(bucket).strip().lower()
    if not _BUCKET_RE.match(clean):
        raise ValueError(
            'Bucket name must start with a letter/digit and use only A-Z, 0-9, ".", "_", "-" (max 48 chars).'
        )
    return clean


def _normalize_url(raw_url: str) -> str:
    parsed = urlsplit(raw_url.strip())
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip('/')
    host = netloc.split(':', 1)[0]
    if host in {'hh.kz', 'hh.ru'} or host.endswith(('.hh.kz', '.hh.ru')):
        query = ''
    elif parsed.query:
        kept = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith('utm_') and k.lower() not in _TRACKING_PARAMS
        ]
        kept.sort()
        query = urlencode(kept)
    else:
        query = ''
    return urlunsplit((scheme, netloc, path, query, ''))


def normalize_seen_key(value: str | dict[str, Any]) -> str:
    """Normalize a vacancy dict or URL/ID string into a stable deduplication key."""
    if isinstance(value, dict):
        raw_url = str(value.get('url') or '').strip()
        if raw_url:
            return _normalize_url(raw_url) if raw_url.startswith(('http://', 'https://')) else raw_url.lower()
        src = str(value.get('source') or '').strip().lower()
        sid = str(value.get('source_id') or '').strip()
        if src and sid:
            return f'{src}:{sid}'
        return str(value.get('title') or '').strip().lower()
    raw = str(value or '').strip()
    if not raw:
        return ''
    if raw.startswith(('http://', 'https://')):
        return _normalize_url(raw)
    return raw.lower()


def load_seen_buckets(path: Path | None = None) -> dict[str, list[dict[str, str]]]:
    target = path or seen_store_path()
    if not target.is_file():
        return {}
    try:
        raw = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, list[dict[str, str]]] = {}
    for bucket_name, entries in raw.items():
        if not isinstance(bucket_name, str) or not isinstance(entries, list):
            continue
        cleaned: list[dict[str, str]] = []
        seen_in_bucket: set[str] = set()
        for entry in entries:
            if isinstance(entry, str):
                key = normalize_seen_key(entry)
                seen_at = ''
            elif isinstance(entry, dict):
                key = normalize_seen_key(str(entry.get('key') or entry.get('url') or ''))
                seen_at = str(entry.get('seen_at') or '')
            else:
                continue
            if key and key not in seen_in_bucket:
                seen_in_bucket.add(key)
                cleaned.append({'key': key, 'seen_at': seen_at})
        if cleaned:
            out[bucket_name] = cleaned[-MAX_SEEN_PER_BUCKET:]
    return out


def save_seen_buckets(data: dict[str, list[dict[str, str]]], path: Path | None = None) -> Path:
    target = path or seen_store_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    pruned = {
        k: v[-MAX_SEEN_PER_BUCKET:]
        for k, v in data.items()
        if isinstance(k, str) and v
    }
    target.write_text(json.dumps(pruned, ensure_ascii=False, indent=2), encoding='utf-8')
    return target


def get_seen_keys(bucket: str = DEFAULT_SEEN_BUCKET, *, path: Path | None = None) -> set[str]:
    norm = normalize_bucket(bucket)
    buckets = load_seen_buckets(path)
    return {entry['key'] for entry in buckets.get(norm, []) if entry.get('key')}


def filter_unseen(
    items: list[dict[str, Any]],
    *,
    bucket: str = DEFAULT_SEEN_BUCKET,
    path: Path | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Filter out vacancies already recorded in `bucket`; returns `(unseen_items, skipped_count)`."""
    seen = get_seen_keys(bucket, path=path)
    if not seen:
        return list(items), 0
    kept: list[dict[str, Any]] = []
    skipped = 0
    for item in items:
        key = normalize_seen_key(item)
        if key and key in seen:
            skipped += 1
        else:
            kept.append(item)
    return kept, skipped


def mark_seen(
    values: Sequence[str | dict[str, Any]],
    *,
    bucket: str = DEFAULT_SEEN_BUCKET,
    path: Path | None = None,
) -> tuple[int, int]:
    """Add URLs/items to `bucket`; returns `(newly_added_count, total_in_bucket)`."""
    norm = normalize_bucket(bucket)
    buckets = load_seen_buckets(path)
    entries = list(buckets.get(norm, []))
    existing = {e['key'] for e in entries}
    now_iso = datetime.now(UTC).isoformat(timespec='seconds')
    added = 0
    for raw in values:
        key = normalize_seen_key(raw)
        if not key or key in existing:
            continue
        existing.add(key)
        entries.append({'key': key, 'seen_at': now_iso})
        added += 1
    if added or entries:
        buckets[norm] = entries[-MAX_SEEN_PER_BUCKET:]
        save_seen_buckets(buckets, path)
    return added, len(buckets.get(norm, []))


def unmark_seen(
    values: Sequence[str | dict[str, Any]],
    *,
    bucket: str = DEFAULT_SEEN_BUCKET,
    path: Path | None = None,
) -> tuple[int, int]:
    """Remove specific URLs/items from `bucket`; returns `(removed_count, remaining_in_bucket)`."""
    norm = normalize_bucket(bucket)
    to_remove = {normalize_seen_key(v) for v in values}
    to_remove.discard('')
    buckets = load_seen_buckets(path)
    entries = list(buckets.get(norm, []))
    if not entries or not to_remove:
        return 0, len(entries)
    kept = [e for e in entries if e['key'] not in to_remove]
    removed = len(entries) - len(kept)
    if removed:
        if kept:
            buckets[norm] = kept
        else:
            buckets.pop(norm, None)
        save_seen_buckets(buckets, path)
    return removed, len(kept)


def clear_seen(*, bucket: str | None = None, path: Path | None = None) -> dict[str, int]:
    """Clear one bucket or all buckets (`bucket=None` or `bucket='*'`); returns `{bucket: cleared_count}`."""
    buckets = load_seen_buckets(path)
    if not buckets:
        return {}
    if bucket is None or str(bucket).strip() in {'', '*', 'all'}:
        cleared = {name: len(entries) for name, entries in buckets.items()}
        save_seen_buckets({}, path)
        return cleared
    norm = normalize_bucket(bucket)
    removed = len(buckets.pop(norm, []))
    if removed:
        save_seen_buckets(buckets, path)
    return {norm: removed}


def list_seen_summary(
    *,
    bucket: str | None = None,
    limit: int = 50,
    path: Path | None = None,
) -> dict[str, Any]:
    """Return a compact summary of buckets and recent seen entries."""
    buckets = load_seen_buckets(path)
    clamped = max(1, min(int(limit), 200))
    if bucket is not None and str(bucket).strip() and str(bucket).strip() not in {'*', 'all'}:
        norm = normalize_bucket(bucket)
        entries = list(buckets.get(norm, []))
        return {
            'bucket': norm,
            'count': len(entries),
            'items': list(reversed(entries[-clamped:])),
        }
    return {
        'total': sum(len(v) for v in buckets.values()),
        'buckets': {
            name: {
                'count': len(entries),
                'last_seen_at': entries[-1]['seen_at'] if entries else None,
                'recent': list(reversed(entries[-min(clamped, 10):])),
            }
            for name, entries in sorted(buckets.items())
        },
    }
