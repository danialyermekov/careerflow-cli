"""Lightweight CLI entry point that avoids importing TUI/HTTP/keyring libraries for fast paths."""
from __future__ import annotations

import io
import sys

from careerflow_cli import __version__


def _extract_fast_mcp_api_url(argv: list[str]) -> tuple[bool, str | None]:
    """Recognize plain `careerflow mcp` or `careerflow --api-url URL mcp` without importing argparse/main."""
    if argv == ['mcp']:
        return True, None
    if len(argv) == 3 and argv[0] == '--api-url' and argv[2] == 'mcp':
        return True, argv[1]
    if len(argv) == 2 and argv[0].startswith('--api-url=') and argv[1] == 'mcp':
        return True, argv[0].split('=', 1)[1]
    return False, None


def _write_utf8() -> None:
    """Piped or redirected on Windows, the output would be in a code page without Cyrillic or box characters."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            if stream.isatty():
                stream.reconfigure(errors='replace')
            else:
                stream.reconfigure(encoding='utf-8')


def cli(argv: list[str] | None = None) -> int:
    _write_utf8()
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw in (['--version'], ['-V']):
        print(f'careerflow {__version__}')
        return 0

    is_mcp, explicit_api_url = _extract_fast_mcp_api_url(raw)
    if is_mcp:
        from careerflow_cli.config import load_config
        from careerflow_cli.mcp_server import run_mcp_stdio

        api_url = explicit_api_url or load_config().api_url or None
        return run_mcp_stdio(api_url=api_url)

    from careerflow_cli.main import main

    return main(argv)


if __name__ == '__main__':
    raise SystemExit(cli())
