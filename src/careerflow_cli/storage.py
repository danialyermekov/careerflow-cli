"""Reading and writing the small files in the config directory without losing them: a file is replaced only by a complete
new one, and a file that cannot be read is copied to `<name>.bak` before anything writes over it."""
import contextlib
import json
import os
import secrets
import shutil
import sys
from pathlib import Path
from typing import Any


def write_text_atomic(path: Path, text: str) -> None:
    """Write through a temporary file next to `path`: an interrupted write, or two programs writing at once (the CLI and
    the MCP server), never leave half a file. A symlink stays one, and an existing file keeps its permissions."""
    target = path.resolve() if path.is_symlink() else path
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f'.{target.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp')
    try:
        tmp.write_text(text, encoding='utf-8')
        if target.exists():
            shutil.copymode(target, tmp)
        os.replace(tmp, target)
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


def keep_broken(path: Path, error: Exception) -> None:
    """Copy a file that cannot be parsed to `<name>.bak` and say so on stderr: the next save writes over the original."""
    backup = path.with_name(path.name + '.bak')
    try:
        shutil.copy2(path, backup)
    except OSError:
        sys.stderr.write(f'Warning: cannot read {path} ({error}).\n')
        return
    sys.stderr.write(f'Warning: {path} is damaged ({error}); it is ignored, and a copy is kept in {backup}.\n')


def read_json_dict(path: Path) -> dict[str, Any]:
    """The JSON object in `path`; {} for a missing file, and for a damaged one after keep_broken()."""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError('not a JSON object')  # noqa: TRY004 - handled with the parse errors below
    except (OSError, ValueError) as error:
        keep_broken(path, error)
        return {}
    return data


def write_json(path: Path, data: Any) -> None:
    write_text_atomic(path, json.dumps(data, ensure_ascii=False, indent=2))
