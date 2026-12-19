"""Daily PyPI version check with local cache and skipped-version tracking in the config directory."""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from careerflow_cli import __version__
from careerflow_cli.config import config_path
from careerflow_cli.i18n import tr_cli

if TYPE_CHECKING:
    import httpx

PYPI_URL = 'https://pypi.org/pypi/careerflow-cli/json'
CHECK_INTERVAL = 86400.0
CHECK_TIMEOUT = 2.0
STARTUP_CHECK_TIMEOUT = 1.5
NO_UPDATE_ENV = 'CAREERFLOW_NO_UPDATE_CHECK'
_NUMERIC_VERSION_RE = re.compile(r'^\d+(?:\.\d+)*$')


def cache_path() -> Path:
    return config_path().parent / 'update_check.json'


def parse_version(raw: str | None) -> tuple[int, ...] | None:
    if not raw or not isinstance(raw, str):
        return None
    clean = raw.strip()
    if not _NUMERIC_VERSION_RE.match(clean):
        return None
    return tuple(int(part) for part in clean.split('.'))


def is_newer(latest: str | None, current: str = __version__) -> bool:
    latest_parts = parse_version(latest)
    current_parts = parse_version(current)
    if latest_parts is None or current_parts is None:
        return False
    width = max(len(latest_parts), len(current_parts))
    padded_latest = latest_parts + (0,) * (width - len(latest_parts))
    padded_current = current_parts + (0,) * (width - len(current_parts))
    return padded_latest > padded_current


def is_interactive_tty() -> bool:
    try:
        return bool(sys.stdout and sys.stdout.isatty()) and bool(sys.stderr and sys.stderr.isatty())
    except (OSError, ValueError, AttributeError):
        return False


def update_check_disabled() -> bool:
    flag = os.environ.get(NO_UPDATE_ENV, '').strip().lower()
    if flag in {'1', 'true', 'yes'}:
        return True
    return not is_interactive_tty()


def _read_cache_dict(path: Path) -> dict[str, Any]:
    try:
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding='utf8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _read_cache(path: Path) -> tuple[float, str] | None:
    data = _read_cache_dict(path)
    try:
        checked_at = float(data['checked_at'])
        latest = str(data.get('latest') or '').strip()
        if not latest:
            return None
        return checked_at, latest
    except (ValueError, TypeError, KeyError):
        return None


def _write_cache(
    path: Path,
    checked_at: float,
    latest: str,
    *,
    skipped_version: str | None = None,
) -> None:
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = _read_cache_dict(path)
        payload: dict[str, Any] = {'checked_at': checked_at, 'latest': latest}
        kept_skip = skipped_version if skipped_version is not None else existing.get('skipped_version')
        if isinstance(kept_skip, str) and kept_skip.strip():
            payload['skipped_version'] = kept_skip.strip()
        path.write_text(json.dumps(payload), encoding='utf8')


def get_skipped_version(cache_file: Path | None = None) -> str | None:
    data = _read_cache_dict(cache_file or cache_path())
    raw = data.get('skipped_version')
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


def skip_version(version: str, cache_file: Path | None = None) -> None:
    clean = version.strip()
    if not clean:
        return
    target = cache_file or cache_path()
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        data = _read_cache_dict(target)
        data['skipped_version'] = clean
        target.write_text(json.dumps(data), encoding='utf8')


def clear_update_cache(cache_file: Path | None = None) -> None:
    target = cache_file or cache_path()
    with contextlib.suppress(OSError):
        if target.is_file():
            target.unlink()


async def fetch_latest_version(
    *,
    current_version: str = __version__,
    transport: httpx.AsyncBaseTransport | None = None,
    url: str = PYPI_URL,
    timeout: float = CHECK_TIMEOUT,
) -> str | None:
    """Query PyPI directly for the latest published version, returning None on any error."""
    import httpx

    try:
        headers = {'User-Agent': f'careerflow-cli/{current_version}', 'Accept': 'application/json'}
        async with httpx.AsyncClient(timeout=timeout, transport=transport, headers=headers) as client:
            response = await client.get(url)
            response.raise_for_status()
            payload: Any = response.json()
        latest = str(((payload.get('info') or {}) if isinstance(payload, dict) else {}).get('version') or '').strip()
        return latest or None
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError):
        return None


async def check_for_update(
    *,
    current_version: str = __version__,
    cache_file: Path | None = None,
    now: float | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    url: str = PYPI_URL,
    timeout: float = CHECK_TIMEOUT,
    force: bool = False,
    ignore_cache: bool = False,
    respect_skipped: bool = False,
) -> str | None:
    """Return the latest PyPI version if newer than `current_version`, else None.

    Silently ignores all network, timeout, JSON, and filesystem errors.
    """
    try:
        if not force and update_check_disabled():
            return None
        target = cache_file or cache_path()
        ts = time.time() if now is None else now
        skipped = get_skipped_version(target) if respect_skipped else None

        if not ignore_cache:
            cached = _read_cache(target)
            if cached is not None and (ts - cached[0]) < CHECK_INTERVAL:
                latest = cached[1]
                if skipped and not is_newer(latest, skipped):
                    return None
                return latest if is_newer(latest, current_version) else None

        latest = await fetch_latest_version(
            current_version=current_version,
            transport=transport,
            url=url,
            timeout=timeout,
        )
        if not latest:
            return None
        _write_cache(target, ts, latest)
        if skipped and not is_newer(latest, skipped):
            return None
        return latest if is_newer(latest, current_version) else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def format_update_notice(
    latest: str,
    *,
    current: str = __version__,
    lang: str = 'en',
    tui: bool = False,
) -> str:
    key = 'update_available_tui' if tui else 'update_available'
    return tr_cli(lang)[key].format(current=current, latest=latest)
