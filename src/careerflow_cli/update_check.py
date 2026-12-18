"""Daily PyPI version check with local cache in the config directory."""
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import httpx

from careerflow_cli import __version__
from careerflow_cli.config import config_path
from careerflow_cli.i18n import tr_cli

PYPI_URL = 'https://pypi.org/pypi/careerflow-cli/json'
CHECK_INTERVAL = 86400.0
CHECK_TIMEOUT = 2.0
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


def _read_cache(path: Path) -> tuple[float, str] | None:
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding='utf8'))
        if not isinstance(data, dict):
            return None
        checked_at = float(data['checked_at'])
        latest = str(data.get('latest') or '').strip()
        if not latest:
            return None
        return checked_at, latest
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _write_cache(path: Path, checked_at: float, latest: str) -> None:
    with contextlib.suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({'checked_at': checked_at, 'latest': latest})
        path.write_text(payload, encoding='utf8')


async def check_for_update(
    *,
    current_version: str = __version__,
    cache_file: Path | None = None,
    now: float | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    url: str = PYPI_URL,
    timeout: float = CHECK_TIMEOUT,
    force: bool = False,
) -> str | None:
    """Return the latest PyPI version if newer than `current_version`, else None.

    Silently ignores all network, timeout, JSON, and filesystem errors.
    """
    try:
        if not force and update_check_disabled():
            return None
        target = cache_file or cache_path()
        ts = time.time() if now is None else now
        cached = _read_cache(target)
        if cached is not None and (ts - cached[0]) < CHECK_INTERVAL:
            latest = cached[1]
            return latest if is_newer(latest, current_version) else None

        headers = {'User-Agent': f'careerflow-cli/{current_version}', 'Accept': 'application/json'}
        async with httpx.AsyncClient(timeout=timeout, transport=transport, headers=headers) as client:
            response = await client.get(url)
            response.raise_for_status()
            payload: Any = response.json()
        latest = str(((payload.get('info') or {}) if isinstance(payload, dict) else {}).get('version') or '').strip()
        if not latest:
            return None
        _write_cache(target, ts, latest)
        return latest if is_newer(latest, current_version) else None
    except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError):
        return None


def format_update_notice(latest: str, *, current: str = __version__, lang: str = 'en') -> str:
    return tr_cli(lang)['update_available'].format(current=current, latest=latest)
