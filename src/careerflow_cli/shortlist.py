"""Local vacancy shortlist (`careerflow save` and `careerflow saved`) — works offline without login."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from rich.console import Console
from rich.markup import escape as markup_escape
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import source_name
from careerflow_cli.charts import GREEN, TEXT_MUTED
from careerflow_cli.config import config_path
from careerflow_cli.export import (
    export_vacancies_to_file,
    format_vacancies_csv,
    format_vacancies_markdown,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
)
from careerflow_cli.i18n import tr_cli
from careerflow_cli.vacancies_store import load_last_vacancies, save_last_vacancies


def shortlist_path() -> Path:
    return config_path().parent / 'shortlist.json'


def _item_key(item: dict[str, Any]) -> str:
    src = str(item.get('source') or '').strip().lower()
    sid = str(item.get('source_id') or '').strip()
    if src and sid:
        return f'{src}:{sid}'
    url = str(item.get('url') or '').strip().rstrip('/').lower()
    if url:
        return f'url:{url}'
    title = str(item.get('title') or '').strip().lower()
    comp = str(item.get('company') or '').strip().lower()
    return f'txt:{comp}:{title}'


def load_shortlist() -> list[dict[str, Any]]:
    path = shortlist_path()
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [entry for entry in raw if isinstance(entry, dict)]


def save_shortlist(items: list[dict[str, Any]]) -> Path:
    path = shortlist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            json.dump(items, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return path


def _parse_index_tokens(tokens: Sequence[str], *, max_index: int) -> list[int]:
    """Parse 1-based indices and ranges like `1`, `1-3`, `1,3` into deduplicated 1-based ints."""
    out: list[int] = []
    seen: set[int] = set()
    for raw in tokens:
        for chunk in str(raw).split(','):
            part = chunk.strip()
            if not part:
                continue
            if '-' in part and not part.startswith('-'):
                lo_s, hi_s = part.split('-', 1)
                if lo_s.isdigit() and hi_s.isdigit():
                    lo, hi = int(lo_s), int(hi_s)
                    if lo < 1 or hi < lo or hi > max_index:
                        raise ValueError(f'Range "{part}" is out of bounds (valid: 1..{max_index}).')
                    for idx in range(lo, hi + 1):
                        if idx not in seen:
                            seen.add(idx)
                            out.append(idx)
                    continue
            if not part.isdigit():
                raise ValueError(f'Invalid item reference "{part}". Pass numbers (e.g. 1 2 4-6) or a URL.')
            idx = int(part)
            if idx < 1 or idx > max_index:
                raise ValueError(f'Index #{idx} is out of bounds (valid: 1..{max_index}).')
            if idx not in seen:
                seen.add(idx)
                out.append(idx)
    return out


def _is_url(token: str) -> bool:
    parsed = urlparse(token.strip())
    return parsed.scheme in {'http', 'https'} and bool(parsed.netloc)


def _url_to_vacancy_record(url: str) -> dict[str, Any]:
    clean = url.strip()
    host = urlparse(clean).netloc.lower()
    src = 'hh' if ('hh.kz' in host or 'hh.ru' in host) else ('freehire' if 'freehire' in host else host)
    return {
        'title': clean,
        'company': '',
        'url': clean,
        'source': src,
    }


def run_save(args: argparse.Namespace, console: Console, lang: str) -> int:
    """Execute `careerflow save <refs...>` (numbers, ranges, or URLs)."""
    cli = tr_cli(lang)
    raw_targets: list[str] = list(getattr(args, 'targets', None) or [])
    if not raw_targets:
        console.print(f"[bold #EF4444]{cli['error']}:[/] Pass vacancy numbers (e.g. `careerflow save 1 3`) or a URL.")
        return 2

    note = str(getattr(args, 'note', None) or '').strip()
    numeric_tokens: list[str] = []
    url_tokens: list[str] = []
    for tok in raw_targets:
        if _is_url(tok):
            url_tokens.append(tok.strip())
        else:
            numeric_tokens.append(tok)

    candidates: list[dict[str, Any]] = []
    if numeric_tokens:
        cached = load_last_vacancies()
        if not cached:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {cli['open_no_cache']}")
            return 2
        try:
            indices = _parse_index_tokens(numeric_tokens, max_index=len(cached))
        except ValueError as err:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {markup_escape(str(err))}")
            return 2
        for idx in indices:
            candidates.append(dict(cached[idx - 1]))

    for url in url_tokens:
        candidates.append(_url_to_vacancy_record(url))

    existing = load_shortlist()
    index_by_key = {_item_key(item): pos for pos, item in enumerate(existing)}
    today = datetime.now(UTC).date().isoformat()

    added = 0
    updated = 0
    skipped = 0
    for item in candidates:
        key = _item_key(item)
        if key in index_by_key:
            if note:
                existing[index_by_key[key]]['note'] = note
                updated += 1
            else:
                skipped += 1
            continue
        entry = dict(item)
        entry['saved_at'] = today
        if note:
            entry['note'] = note
        index_by_key[key] = len(existing)
        existing.append(entry)
        added += 1

    path = save_shortlist(existing)
    if getattr(args, 'as_json', False):
        print(
            json.dumps(
                {
                    'path': str(path),
                    'added': added,
                    'updated': updated,
                    'skipped': skipped,
                    'total': len(existing),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    parts = [f'Saved {added}']
    if updated:
        parts.append(f'updated {updated}')
    if skipped:
        parts.append(f'skipped {skipped} duplicate(s)')
    console.print(f"[bold {GREEN}]{', '.join(parts)}[/] · total in shortlist: {len(existing)}")
    console.print(f'[{TEXT_MUTED}]View shortlist: careerflow saved · Export: careerflow saved -o shortlist.md[/]')
    return 0


def run_saved(args: argparse.Namespace, console: Console, lang: str) -> int:
    """Execute `careerflow saved [list | rm <refs...> | clear]`."""
    cli = tr_cli(lang)
    action = getattr(args, 'saved_action', None) or 'list'
    items = load_shortlist()

    if action == 'clear':
        cleared = len(items)
        save_shortlist([])
        if getattr(args, 'as_json', False):
            print(json.dumps({'cleared': cleared, 'remaining': 0}, ensure_ascii=False, indent=2))
            return 0
        console.print(f'[bold {GREEN}]Cleared {cleared} saved vacancies.[/]')
        return 0

    if action == 'rm':
        refs = list(getattr(args, 'targets', None) or [])
        if not refs:
            console.print(f"[bold #EF4444]{cli['error']}:[/] Pass shortlist numbers to remove, e.g. `careerflow saved rm 1 2`.")
            return 2
        if not items:
            console.print(f'[{TEXT_MUTED}]Shortlist is already empty.[/]')
            return 0
        try:
            to_drop = set(_parse_index_tokens(refs, max_index=len(items)))
        except ValueError as err:
            console.print(f"[bold #EF4444]{cli['error']}:[/] {markup_escape(str(err))}")
            return 2
        kept = [item for idx, item in enumerate(items, start=1) if idx not in to_drop]
        save_shortlist(kept)
        if getattr(args, 'as_json', False):
            print(json.dumps({'removed': len(to_drop), 'remaining': len(kept)}, ensure_ascii=False, indent=2))
            return 0
        console.print(f'[bold {GREEN}]Removed {len(to_drop)} from shortlist[/] · remaining: {len(kept)}')
        return 0

    # Default: `list` / export
    out_raw = getattr(args, 'output', None)
    if out_raw:
        out_path = Path(str(out_raw))
        explicit_fmt = (
            'csv'
            if getattr(args, 'as_csv', False)
            else ('json' if getattr(args, 'as_json', False) else ('md' if getattr(args, 'as_md', False) else None))
        )
        added, skipped, total = export_vacancies_to_file(
            out_path,
            items,
            fmt=explicit_fmt,
            append=bool(getattr(args, 'append', False)),
            lang=lang,
        )
        console.print(f'[bold {GREEN}]Exported {added} saved vacancies to {out_path}[/] (skipped {skipped}, total {total})')
        return 0

    if getattr(args, 'as_json', False):
        print(json.dumps({'total': len(items), 'items': items}, ensure_ascii=False, indent=2))
        return 0
    if getattr(args, 'as_csv', False):
        sys.stdout.write(format_vacancies_csv(items))
        return 0
    if getattr(args, 'as_md', False):
        sys.stdout.write(format_vacancies_markdown(items, lang=lang))
        return 0

    if not items:
        console.print(f'[{TEXT_MUTED}]Shortlist is empty. Save vacancies from any search with `careerflow save 1 3`.[/]')
        return 0

    # Sync to last_vacancies.json so `careerflow open <N>`, `show <N>`, `apply <N>` work directly on shortlist numbers.
    save_last_vacancies(items)

    show_urls = bool(getattr(args, 'urls', False))
    has_notes = any(bool(str(it.get('note') or '').strip()) for it in items)
    tbl = Table(
        title=f'Saved vacancies ({len(items)})',
        border_style='#27272A',
        header_style='bold #A1A1AA',
    )
    tbl.add_column('#', justify='right', style=TEXT_MUTED)
    tbl.add_column('Title', max_width=38)
    tbl.add_column('Company', max_width=20)
    tbl.add_column('Lvl', style=TEXT_MUTED)
    tbl.add_column('Place')
    tbl.add_column('Salary', justify='right')
    if has_notes:
        tbl.add_column('Note', max_width=24, style=TEXT_MUTED)
    tbl.add_column('Saved', justify='right', style=TEXT_MUTED)
    tbl.add_column('Source')
    if show_urls:
        tbl.add_column('URL', overflow='fold', style=TEXT_MUTED)

    for idx, item in enumerate(items, start=1):
        url = str(item.get('url') or '')
        title_str = str(item.get('title') or '')
        tcell = Text(title_str, style=f'link {url}') if (url and not show_urls) else Text(title_str)
        sal_str = format_vacancy_salary(item)
        scell = Text(sal_str, style=GREEN if sal_str != '—' else TEXT_MUTED)
        row: list[Any] = [
            str(idx),
            tcell,
            Text(str(item.get('company') or '—')),
            format_vacancy_level(item),
            format_vacancy_place(item, lang=lang),
            scell,
        ]
        if has_notes:
            row.append(Text(str(item.get('note') or '—')))
        row.append(str(item.get('saved_at') or '—'))
        row.append(source_name(item.get('source'), url=url, country=item.get('location_country')))
        if show_urls:
            row.append(Text(url))
        tbl.add_row(*row)

    console.print(tbl)
    console.print(f"[{TEXT_MUTED}]{cli['vac_open_hint']} · Remove: careerflow saved rm <N>[/]")
    return 0
