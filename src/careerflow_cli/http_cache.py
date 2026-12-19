"""Cross-process disk cache for public read-only `/market/*` HTTP responses.

Strictly allow-lists `/market/` paths so authenticated or personal data
(`/applications`, `/me`, `/auth`, `/recommendations`) is never written to disk.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import Any

from careerflow_cli.config import config_path

DEFAULT_DISK_CACHE_TTL = 600.0
MAX_DISK_CACHE_ENTRIES = 200
_CACHE_SCHEMA_VERSION = 1


def disk_cache_disabled() -> bool:
    """Return True when the user explicitly disables disk caching via env."""
    val = (os.environ.get('CAREERFLOW_NO_CACHE') or '').strip().lower()
    return val in {'1', 'true', 'yes', 'on'}


def default_cache_dir() -> Path:
    if sys.platform == 'win32' and os.environ.get('LOCALAPPDATA'):
        base = Path(os.environ['LOCALAPPDATA'])
    elif os.environ.get('XDG_CACHE_HOME'):
        base = Path(os.environ['XDG_CACHE_HOME'])
    elif sys.platform != 'win32':
        base = Path.home() / '.cache'
    else:
        return config_path().parent / 'http-cache'
    return base / 'careerflow' / 'http-cache'


def is_public_cacheable_path(path: str) -> bool:
    """Allow-list only public market read endpoints."""
    normalized = '/' + path.lstrip('/')
    return normalized.startswith('/market/')


def make_cache_key(base_url: str, method: str, path: str, payload: Any) -> str:
    canonical = json.dumps(
        {
            'v': _CACHE_SCHEMA_VERSION,
            'base_url': base_url.rstrip('/'),
            'method': method.upper(),
            'path': '/' + path.lstrip('/'),
            'payload': payload,
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(',', ':'),
    )
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class DiskCache:
    """Bounded, TTL-expiring JSON file cache for public market endpoints."""

    def __init__(
        self,
        directory: Path | None = None,
        *,
        ttl: float = DEFAULT_DISK_CACHE_TTL,
        max_entries: int = MAX_DISK_CACHE_ENTRIES,
    ) -> None:
        self.directory = directory or default_cache_dir()
        self.ttl = max(0.0, float(ttl))
        self.max_entries = max(1, int(max_entries))

    def _entry_path(self, key: str) -> Path:
        return self.directory / f'{key}.json'

    def get(self, base_url: str, method: str, path: str, payload: Any) -> tuple[bool, Any]:
        if self.ttl <= 0 or not is_public_cacheable_path(path):
            return False, None
        target = self._entry_path(make_cache_key(base_url, method, path, payload))
        if not target.is_file():
            return False, None
        try:
            raw = json.loads(target.read_text(encoding='utf-8'))
            if not isinstance(raw, dict):
                return False, None
            expires_at = float(raw.get('expires_at', 0.0))
            if expires_at <= time.time():
                with contextlib.suppress(OSError):
                    target.unlink()
                return False, None
            if 'data' not in raw:
                return False, None
            return True, raw['data']
        except (OSError, ValueError, TypeError):
            with contextlib.suppress(OSError):
                target.unlink()
            return False, None

    def set(self, base_url: str, method: str, path: str, payload: Any, data: Any) -> None:
        if self.ttl <= 0 or not is_public_cacheable_path(path):
            return
        key = make_cache_key(base_url, method, path, payload)
        target = self._entry_path(key)
        envelope = {
            'v': _CACHE_SCHEMA_VERSION,
            'expires_at': time.time() + self.ttl,
            'data': data,
        }
        tmp = self.directory / f'.{key}.{secrets.token_hex(4)}.tmp'
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps(envelope, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
            os.replace(tmp, target)
            self._prune()
        except (OSError, TypeError, ValueError):
            with contextlib.suppress(OSError):
                tmp.unlink()

    def _prune(self) -> None:
        try:
            entries = [p for p in self.directory.iterdir() if p.is_file() and p.suffix == '.json']
        except OSError:
            return
        overflow = len(entries) - self.max_entries
        if overflow <= 0:
            return
        entries.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0.0)
        for old in entries[:overflow]:
            with contextlib.suppress(OSError):
                old.unlink()

    def clear(self) -> int:
        if not self.directory.is_dir():
            return 0
        removed = 0
        for p in list(self.directory.iterdir()):
            if p.is_file() and p.suffix == '.json':
                with contextlib.suppress(OSError):
                    p.unlink()
                    removed += 1
        return removed
