"""Personal authenticated subcommands: login, logout, whoami, applications, apply, history, roadmap, courses, ask, telegram."""
import argparse
import asyncio
import contextlib
import json
import math
import os
import platform
import re
import time
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.markup import escape as markup_escape
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.auth_store import clear_token, credentials_path, get_token, save_token
from careerflow_cli.charts import AMBER, GREEN, RED, TEXT_MUTED, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.console import print_error
from careerflow_cli.errors import LocalError
from careerflow_cli.i18n import (
    country_market_label,
    fmt_app_status,
    fmt_course_price,
    fmt_short_day,
    fmt_vacancies_gain,
    format_api_error,
    tr,
    tr_cli,
)
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import local_profession, resolve_profession
from careerflow_cli.vacancies_store import load_last_vacancies

APPLICATION_STATUSES = ('applied', 'interview', 'offer', 'rejected', 'no_response')
MAX_RESUME_BYTES = 8 * 1024 * 1024  # what the site accepts
REJECTION_REASONS = ('skills', 'experience', 'english', 'other', 'unknown')
STATUS_STYLES = {
    'applied': '#A1A1AA',
    'interview': '#3B82F6',
    'offer': GREEN,
    'rejected': RED,
    'no_response': AMBER,
}


def default_device_name() -> str:
    host = platform.node() or 'terminal'
    system = platform.system() or 'CLI'
    return f'{host} ({system})'[:120]


def resolve_llm_env(provider_arg: str | None) -> tuple[str, str] | None:
    """Read AI provider credentials strictly from environment variables; never from disk."""
    gemini_key = (os.environ.get('GEMINI_API_KEY') or os.environ.get('GOOGLE_API_KEY') or '').strip()
    anthropic_key = (os.environ.get('ANTHROPIC_API_KEY') or '').strip()

    if provider_arg == 'gemini':
        return ('gemini', gemini_key) if gemini_key else None
    if provider_arg == 'anthropic':
        return ('anthropic', anthropic_key) if anthropic_key else None
    if gemini_key:
        return ('gemini', gemini_key)
    if anthropic_key:
        return ('anthropic', anthropic_key)
    return None


def _match_id_prefix(items: list[dict[str, Any]], query: str, lang: str = 'en') -> dict[str, Any]:
    cli = tr_cli(lang)
    needle = query.strip().lower()
    exact = [item for item in items if str(item.get('id', '')).lower() == needle]
    if exact:
        return exact[0]
    matches = [item for item in items if str(item.get('id', '')).lower().startswith(needle)]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(cli['id_ambiguous'].format(query=query))
    raise ValueError(cli['id_not_found'].format(query=query))


def _find_roadmap_key(roadmap: dict[str, Any], skill_query: str) -> str | None:
    needle = skill_query.strip().lower()
    if '::' in needle:
        target_cat, target_skill = needle.split('::', 1)
    else:
        target_cat, target_skill = None, needle
    for category, entries in roadmap.items():
        if target_cat and category.lower() != target_cat:
            continue
        names = list(entries.keys()) if isinstance(entries, dict) else list(entries or [])
        for name in names:
            if str(name).lower() == target_skill or skill_label(str(name)).lower() == target_skill:
                return f'{category}::{name}'
    return None


async def extract_profile_skills(client: CareerFlowClient) -> list[str]:
    """Read skills from the signed-in user's most recent saved recommendation."""
    history = await client.recommendation_history(limit=1, fresh=True)
    items = history.get('items') or []
    if not items:
        return []
    results = items[0].get('results') or {}
    form_data = results.get('_formData') or {}
    raw = form_data.get('skills') or []
    return [str(s).strip() for s in raw if str(s).strip()]


async def resume_skills(client: CareerFlowClient, path: str) -> tuple[list[str], str | None]:
    """The skills in a resume file and the profession it names, as the site reads them."""
    file = Path(path).expanduser()
    try:
        if file.stat().st_size > MAX_RESUME_BYTES:
            raise LocalError(f'{file.name} is larger than 8 MB.', 'resume_too_large', name=file.name)
        content = file.read_bytes()
    except OSError as error:
        raise LocalError(f'Cannot open {path}: {error.strerror or error}', 'resume_not_opened', path=path) from error
    try:
        parsed = await client.parse_resume(file.name, content)
    except ApiError as error:
        if error.status_code not in {400, 413}:
            raise
        raise LocalError(f'Cannot read {file.name}. It has to be a PDF, DOCX or TXT without a password.', 'resume_unreadable', name=file.name) from error
    skills = [str(skill) for skill in parsed.get('skills') or []]
    if not skills:
        raise LocalError(f'No skills found in {file.name}. A scan has no text: name them in the command.', 'resume_no_skills', name=file.name)
    return skills, str(parsed.get('role') or '') or None


async def run_login(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str = 'en',
    *,
    poll_sleep: Any = asyncio.sleep,
) -> int:
    cli = tr_cli(lang)
    device_name = args.device_name or default_device_name()
    started = await client.cli_auth_start(device_name)
    user_code = str(started['user_code'])
    device_code = str(started['device_code'])
    url = str(started.get('verification_uri_complete') or f'{client.base_url}/cli?code={user_code}')
    interval = max(1, int(started.get('interval') or 5))
    expires_in = max(30, int(started.get('expires_in') or 600))

    console.print(Panel(
        f"{cli['login_code']}: [bold #FAFAFA]{user_code}[/]\n"
        f"{cli['login_link']}: [underline #16A34A link={url}]{url}[/]\n"
        f"[{TEXT_MUTED}]{cli['login_wait'].format(minutes=expires_in // 60)}[/]",
        title=cli['login_title'],
        border_style='#3F3F46',
    ))

    if not args.no_browser:
        with contextlib.suppress(webbrowser.Error, OSError):
            webbrowser.open(url)

    deadline = time.monotonic() + expires_in
    token: str | None = None
    try:
        while time.monotonic() < deadline:
            await poll_sleep(interval)
            polled = await client.cli_auth_poll(device_code)
            status = polled.get('status')
            if status == 'pending':
                continue
            if status == 'approved' and polled.get('token'):
                token = str(polled['token'])
                break
            if status == 'denied':
                console.print(f"[bold {RED}]{cli['login_denied']}[/]")
                return 1
            console.print(f"[bold {RED}]{cli['login_expired']}[/]")
            return 1
    except KeyboardInterrupt:
        console.print(f"[{TEXT_MUTED}]{cli['login_cancelled']}[/]")
        return 130

    if not token:
        console.print(f"[bold {RED}]{cli['login_timeout']}[/]")
        return 1

    storage = save_token(token, client.base_url)
    client.set_token(token)
    display_name = cli['login_user']
    try:
        acct = await client.account()
        display_name = str(acct.get('display_name') or display_name)
    except ApiError:
        pass
    where = cli['login_keyring'] if storage == 'keyring' else cli['login_file']
    as_who = cli['login_as'].format(name=f'[bold #FAFAFA]{markup_escape(display_name)}[/]', where=where)
    console.print(f"[bold {GREEN}]{cli['login_done']}[/] {as_who}")
    return 0


async def run_logout(console: Console, client: CareerFlowClient, lang: str = 'en') -> int:
    cli = tr_cli(lang)
    unreached: ApiError | None = None
    if not client.is_authenticated:
        console.print(f"[{TEXT_MUTED}]{cli['whoami_not_signed_in']}[/]")
        return 0
    try:
        await client.cli_auth_logout()
    except ApiError as error:
        if error.status_code != 401:
            unreached = error
    clear_token(client.base_url)  # on this computer in any case
    client.set_token(None)
    if get_token(client.base_url):
        print_error(console, cli, cli['logout_kept'].format(path=credentials_path()))
        return 1
    if unreached is not None:
        reason = format_api_error(unreached, lang, default_url=client.base_url)
        print_error(console, cli, f"{reason} {cli['logout_offline']}")
        return 1
    rest = cli['logout_rest']
    console.print(f"[bold {GREEN}]{cli['logout_done']}[/]{'' if rest.startswith(',') else ' '}{rest}")
    return 0


async def run_whoami(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str = 'en',
    *,
    cfg: UserConfig | None = None,
    country: str | None = None,
) -> int:
    cli = tr_cli(lang)
    eff_country = normalize_country(country or (cfg.country if cfg else None))
    if not client.is_authenticated:
        if args.as_json:
            print(json.dumps({
                'authenticated': False,
                'country': eff_country.upper(),
                'skills': list(cfg.skills) if cfg else [],
                'skills_source': 'config' if (cfg and cfg.skills) else None,
            }, indent=2))
            return 1
        console.print(f"[{TEXT_MUTED}]{cli['whoami_not_signed_in']}[/] {cli['whoami_run_login']}")
        console.print(f"  {cli['whoami_market']}:   {country_market_label(eff_country, lang)}")
        if cfg and cfg.skills:
            skills_str = ', '.join(skill_label(s) for s in cfg.skills)
            console.print(f"  {cli['whoami_skills']}:   {skills_str} [{TEXT_MUTED}]({cli['whoami_skills_config']})[/]")
        return 1
    acct = await client.account()
    tg: dict[str, Any] = {'linked': False, 'available': False}
    try:
        tg = await client.telegram_link_status(fresh=True)
    except ApiError:
        pass
    profile_skills: list[str] = []
    with contextlib.suppress(ApiError):
        profile_skills = await extract_profile_skills(client)
    if profile_skills:
        active_skills = profile_skills
        skills_source: str | None = 'account'
    elif cfg and cfg.skills:
        active_skills = list(cfg.skills)
        skills_source = 'config'
    else:
        active_skills = []
        skills_source = None

    payload = {
        'authenticated': True,
        'country': eff_country.upper(),
        'account': acct,
        'telegram': tg,
        'skills': active_skills,
        'skills_source': skills_source,
    }
    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    tg_text = f"[bold {GREEN}]{cli['whoami_linked']}[/]" if tg.get('linked') else f"[{TEXT_MUTED}]{cli['whoami_not_linked']}[/]"
    if active_skills:
        src_lbl = cli['whoami_skills_account'] if skills_source == 'account' else cli['whoami_skills_config']
        skills_text = f"{', '.join(skill_label(s) for s in active_skills)} [{TEXT_MUTED}]({src_lbl})[/]"
    else:
        skills_text = f"[{TEXT_MUTED}](none)[/]"
    console.print(
        f"[bold #FAFAFA]{markup_escape(str(acct.get('display_name') or cli['default_user']))}[/]  "
        f"[{TEXT_MUTED}]({str(acct.get('id', ''))[:8]})[/]\n"
        f"  {cli['whoami_api']}:      {client.base_url}\n"
        f"  {cli['whoami_market']}:   {country_market_label(eff_country, lang)}\n"
        f"  {cli['whoami_telegram']}: {tg_text}\n"
        f"  {cli['whoami_skills']}:   {skills_text}"
    )
    return 0


async def run_applications(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    cli = tr_cli(lang)
    action = getattr(args, 'apps_action', None) or 'list'
    if action in {'update', 'delete'}:
        data = await client.list_applications(fresh=True)
        items = data.get('items') or []
        try:
            target = _match_id_prefix(items, args.id, lang)
        except ValueError as error:
            print_error(console, cli, error)
            return 2

        if action == 'delete':
            await client.delete_application(target['id'])
            console.print(
                f"[bold {GREEN}]{cli['apps_deleted']}[/] {markup_escape(str(target.get('title') or ''))} ({target['id'][:8]})."
            )
            return 0

        changes: dict[str, Any] = {}
        if args.status is not None:
            changes['status'] = args.status
        if args.reason is not None:
            changes['reason'] = args.reason
        if args.note is not None:
            changes['note'] = args.note
        if not changes:
            print_error(console, cli, cli['apps_update_empty'])
            return 2
        updated = await client.update_application(target['id'], changes)
        if args.as_json:
            print(json.dumps(updated, ensure_ascii=False, indent=2))
            return 0
        raw_status = str(updated.get('status') or '')
        console.print(
            f"[bold {GREEN}]{cli['apps_updated']}[/] {markup_escape(str(updated.get('title') or ''))} -> "
            f"[{STATUS_STYLES.get(raw_status, '#FAFAFA')}]{fmt_app_status(raw_status, lang)}[/]"
            + (f" ({markup_escape(str(updated['note']))})" if updated.get('note') else '')
        )
        return 0

    data = await client.list_applications(fresh=True)
    items = list(data.get('items') or [])
    if getattr(args, 'status_filter', None):
        items = [item for item in items if item.get('status') == args.status_filter]
    summary = data.get('summary') or {}
    if args.as_json:
        print(json.dumps({'items': items, 'summary': summary}, ensure_ascii=False, indent=2))
        return 0

    total = int(summary.get('total', len(items)))
    reached = summary.get('reached') or {}
    ans = summary.get('answer_rate')
    ans_str = f'{round(float(ans) * 100)}%' if isinstance(ans, (int, float)) else '—'
    console.print(
        f"[bold #FAFAFA]{cli['apps_header']}[/] · {cli['apps_total_lbl']}: [bold]{total}[/] · "
        f"{cli['apps_interviews_lbl']}: [bold #3B82F6]{reached.get('interview', 0)}[/] · "
        f"{cli['apps_offers_lbl']}: [bold {GREEN}]{reached.get('offer', 0)}[/] · "
        f"{cli['apps_answer_rate_lbl']}: {ans_str}"
    )
    if not items:
        console.print(f"[{TEXT_MUTED}]{cli['apps_empty']}[/]")
        return 0

    tbl = Table(border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['apps_col_id'], style=TEXT_MUTED)
    tbl.add_column(cli['apps_col_title'], max_width=38)
    tbl.add_column(cli['apps_col_company'], max_width=22)
    tbl.add_column(cli['apps_col_status'])
    tbl.add_column(cli['apps_col_note'], max_width=32, style=TEXT_MUTED)
    tbl.add_column(cli['apps_col_updated'], style=TEXT_MUTED)
    for item in items:
        st = str(item.get('status') or '')
        title = str(item.get('title') or '')
        url = str(item.get('url') or '')
        title_cell = Text(title, style=f'link {url}') if url else Text(title)
        detail = ' · '.join(p for p in (item.get('reason'), item.get('note')) if p)
        tbl.add_row(
            str(item.get('id', ''))[:8],
            title_cell,
            Text(str(item.get('company') or '—')),
            Text(fmt_app_status(st, lang), style=STATUS_STYLES.get(st, '#FAFAFA')),
            Text(detail or '—'),
            fmt_short_day(str(item.get('updated_at') or ''), lang) or '—',
        )
    console.print(tbl)

    missing = (summary.get('missing_in_rejections') or [])[:5]
    if missing:
        gaps = ', '.join(f"{markup_escape(skill_label(m['skill']))} ({m['rejections']})" for m in missing)
        console.print(f"[{AMBER}]{cli['apps_missing_rejections']}[/] {gaps}")
    return 0


MAX_APPLY_BATCH = 10


def _expand_apply_targets(raw_targets: list[str], *, lang: str) -> list[str | int]:
    """Expand positional targets into URLs and 1-based cache indices (supports `1 3`, `1-4`, `2,5`)."""
    cli = tr_cli(lang)
    expanded: list[str | int] = []
    seen_indices: set[int] = set()
    for raw_item in raw_targets:
        piece = str(raw_item).strip()
        if not piece:
            continue
        if piece.startswith(('http://', 'https://')):
            expanded.append(piece)
            continue
        tokens = [t.strip() for t in piece.split(',') if t.strip()]
        for tok in tokens:
            if '-' in tok and not tok.startswith('-'):
                left, right = tok.split('-', 1)
                if not (left.isdecimal() and right.isdecimal()):
                    raise ValueError(cli['apply_invalid_target'])
                start, end = int(left), int(right)
                if start < 1 or end < start:
                    raise ValueError(cli['apply_invalid_target'])
                if end - start + 1 > MAX_APPLY_BATCH:
                    raise LocalError(f'Too many vacancies at once (max {MAX_APPLY_BATCH}).', 'err_too_many', count=MAX_APPLY_BATCH)
                for idx in range(start, end + 1):
                    if idx not in seen_indices:
                        seen_indices.add(idx)
                        expanded.append(idx)
            elif tok.lstrip('-').isdecimal():
                idx = int(tok)
                if idx not in seen_indices:
                    seen_indices.add(idx)
                    expanded.append(idx)
            else:
                raise ValueError(cli['apply_invalid_target'])
    if not expanded:
        raise ValueError(cli['apply_invalid_target'])
    if len(expanded) > MAX_APPLY_BATCH:
        raise LocalError(f'Too many vacancies at once (max {MAX_APPLY_BATCH}).', 'err_too_many', count=MAX_APPLY_BATCH)
    return expanded


async def run_apply(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str = 'en',
) -> int:
    cli = tr_cli(lang)
    raw_targets = getattr(args, 'targets', None)
    if not raw_targets:
        single = str(getattr(args, 'target', None) or getattr(args, 'url', '') or '').strip()
        raw_targets = [single] if single else []

    try:
        targets = _expand_apply_targets(list(raw_targets), lang=lang)
    except ValueError as error:
        print_error(console, cli, error)
        return 2

    cached: list[dict[str, Any]] | None = None
    if any(isinstance(t, int) for t in targets):
        cached = load_last_vacancies()
        if not cached:
            print_error(console, cli, cli['open_empty_cache'])
            return 2
        for t in targets:
            if isinstance(t, int) and (t < 1 or t > len(cached)):
                print_error(console, cli, cli['open_out_of_range'].format(index=t, total=len(cached)))
                return 2

    is_batch = len(targets) > 1
    outcomes: list[dict[str, Any]] = []
    stopped_early = False

    requested_status = getattr(args, 'status', None)
    eff_status = requested_status or 'applied'

    for target in targets:
        try:
            if isinstance(target, int):
                assert cached is not None
                chosen = cached[target - 1]
                if chosen.get('source') and chosen.get('source_id'):
                    payload: dict[str, Any] = {
                        'source': chosen['source'],
                        'source_id': chosen['source_id'],
                        'status': eff_status,
                        **({'note': args.note} if args.note else {}),
                    }
                    try:
                        item, created = await client.add_application(payload)
                    except ApiError as error:
                        if error.status_code != 404:
                            raise
                        fallback: dict[str, Any] = {
                            'title': chosen.get('title') or '',
                            'company': chosen.get('company') or None,
                            'url': chosen.get('url') or '',
                            'status': eff_status,
                            **({'note': args.note} if args.note else {}),
                            **({'published_at': chosen['published_at']} if chosen.get('published_at') else {}),
                            **({'skills': chosen['skills']} if chosen.get('skills') else {}),
                        }
                        item, created = await client.add_application(fallback)
                elif chosen.get('url'):
                    url = str(chosen['url']).strip()
                    imported = await client.import_application(url)
                    item, created = await _submit_imported_application(client, imported, url, eff_status, args.note)
                else:
                    msg = cli['open_no_url'].format(index=target)
                    if not is_batch:
                        print_error(console, cli, msg)
                        return 2
                    outcomes.append({'target': target, 'ok': False, 'error': msg})
                    continue
            else:
                url = target
                imported = await client.import_application(url)
                item, created = await _submit_imported_application(client, imported, url, eff_status, args.note)
            updated = False
            if not created and item.get('id'):
                changes: dict[str, Any] = {}
                if requested_status is not None and requested_status != item.get('status'):
                    changes['status'] = requested_status
                if args.note is not None and args.note != item.get('note'):
                    changes['note'] = args.note
                if changes:
                    item = await client.update_application(str(item['id']), changes)
                    updated = True
            outcomes.append({
                'target': target,
                'ok': True,
                'created': created,
                **({'updated': True} if updated else {}),
                'application': item,
            })
        except ApiError as error:
            if not is_batch:
                raise
            is_fatal = error.status_code in {401, 429} or error.kind in {'auth', 'rate_limit'}
            outcomes.append({
                'target': target,
                'ok': False,
                'error': str(error),
                **({'status_code': error.status_code} if error.status_code is not None else {}),
                **({'stopped': True} if is_fatal else {}),
            })
            if is_fatal:
                stopped_early = True
                break

    any_failed = any(not o['ok'] for o in outcomes)

    if args.as_json:
        if not is_batch and outcomes and outcomes[0]['ok']:
            first = outcomes[0]
            out_obj: dict[str, Any] = {'created': first['created'], 'application': first['application']}
            if first.get('updated'):
                out_obj['updated'] = True
            print(json.dumps(out_obj, ensure_ascii=False, indent=2))
        else:
            print(
                json.dumps(
                    {
                        'ok': not any_failed,
                        'stopped_early': stopped_early,
                        'results': outcomes,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        return 1 if any_failed else 0

    for entry in outcomes:
        if entry['ok']:
            item = entry['application']
            if entry['created']:
                verb = cli['apply_tracked']
            elif entry.get('updated'):
                verb = cli.get('apps_updated') or 'Updated'
            else:
                verb = cli['apply_already_tracked']
            raw_status = str(item.get('status') or '')
            console.print(
                f"[bold {GREEN}]{verb}[/] [{TEXT_MUTED}]{markup_escape(str(item.get('id', ''))[:8])}[/] "
                f"[bold #FAFAFA]{markup_escape(str(item.get('title') or ''))}[/] · "
                f"{markup_escape(str(item.get('company') or '—'))} "
                f"({fmt_app_status(raw_status, lang)})"
            )
        else:
            tgt = f"#{entry['target']}" if isinstance(entry['target'], int) else str(entry['target'])
            console.print(
                f"[bold {RED}]{cli['error']}[/] [{TEXT_MUTED}]{markup_escape(tgt)}[/]: "
                f"{markup_escape(str(entry['error']))}"
            )
    if stopped_early:
        saved_count = sum(1 for o in outcomes if o['ok'])
        console.print(
            f"[bold {AMBER}]Stopped early due to authentication or rate limit[/] "
            f"[{TEXT_MUTED}]({saved_count} saved before stopping).[/]"
        )
    return 1 if any_failed else 0


async def _submit_imported_application(
    client: CareerFlowClient,
    imported: dict[str, Any],
    url: str,
    status: str,
    note: str | None,
) -> tuple[dict[str, Any], bool]:
    payload: dict[str, Any]
    if imported.get('source') and imported.get('source_id'):
        payload = {
            'source': imported['source'],
            'source_id': imported['source_id'],
            'status': status,
            **({'note': note} if note else {}),
            **({'description': imported['description']} if imported.get('description') else {}),
        }
        try:
            return await client.add_application(payload)
        except ApiError as error:
            if error.status_code != 404:
                raise
    payload = {
        'title': imported['title'],
        'company': imported.get('company'),
        'url': imported.get('url') or url,
        'status': status,
        **({'note': note} if note else {}),
        **({'description': imported['description']} if imported.get('description') else {}),
        **({'published_at': imported['published_at']} if imported.get('published_at') else {}),
        **({'skills': imported['skills']} if imported.get('skills') else {}),
    }
    return await client.add_application(payload)


async def run_history(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    cli = tr_cli(lang)
    data = await client.recommendation_history(limit=args.limit, fresh=True)
    items = data.get('items') or []
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if not items:
        console.print(f"[{TEXT_MUTED}]{cli['history_empty']}[/]")
        return 0
    tbl = Table(title=cli['history_title'], border_style='#27272A', header_style='bold #A1A1AA')
    tbl.add_column(cli['history_col_id'], style=TEXT_MUTED)
    tbl.add_column(cli['history_col_date'], style=TEXT_MUTED)
    tbl.add_column(cli['history_col_profession'])
    tbl.add_column(cli['history_col_score'], justify='right')
    tbl.add_column(cli['history_col_done'], justify='right')
    tbl.add_column(cli['history_col_skills'], max_width=36, style=TEXT_MUTED)
    for item in items:
        results = item.get('results') or {}
        prof = item.get('selectedProfession') or item.get('top_profession') or results.get('top_profession') or ''
        score = (results.get('final_scores') or {}).get(prof)
        score_str = f'{round(float(score) * 100)}%' if isinstance(score, (int, float)) else '—'
        done = len((item.get('progress') or {}).get('done') or [])
        skills = (results.get('_formData') or {}).get('skills') or []
        tbl.add_row(
            str(item.get('id', ''))[:8],
            fmt_short_day(str(item.get('createdAt') or ''), lang) or '—',
            local_profession(str(prof), lang),
            score_str,
            str(done),
            Text(', '.join(str(s) for s in skills[:6]) + ('…' if len(skills) > 6 else '')),
        )
    console.print(tbl)
    return 0


async def run_roadmap(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    strings = tr(lang)
    cli = tr_cli(lang)
    history = await client.recommendation_history(limit=20, fresh=True)
    items = history.get('items') or []
    if not items:
        if getattr(args, 'as_json', False):
            print(json.dumps({'error': cli['roadmap_empty'], 'items': []}, ensure_ascii=False, indent=2))
        else:
            console.print(f"[{TEXT_MUTED}]{cli['roadmap_empty']}[/]")
        return 1

    if args.session_id:
        try:
            chosen = _match_id_prefix(items, args.session_id, lang)
        except ValueError as error:
            print_error(console, cli, error)
            return 2
        session_id = str(chosen['id'])
    else:
        session_id = str(items[0]['id'])

    state = await client.recommendation_state(session_id, fresh=True)
    results = state.get('results') or {}
    progress = dict(state.get('progress') or {})
    profession = (
        resolve_profession(args.profession)
        if args.profession
        else progress.get('selectedProfession') or results.get('top_profession') or ''
    )
    roadmap = extract_roadmap(results, str(profession))

    done_skills: list[str] = list(progress.get('doneSkills') or [])
    changed = False
    for raw_skill in (args.done or []):
        key = _find_roadmap_key(roadmap, raw_skill)
        if not key:
            print_error(console, cli, cli['roadmap_skill_missing'].format(skill=raw_skill, profession=local_profession(str(profession), lang)))
            return 2
        if key not in done_skills:
            done_skills.append(key)
            changed = True
    for raw_skill in (args.undone or []):
        key = _find_roadmap_key(roadmap, raw_skill)
        if not key:
            print_error(console, cli, cli['roadmap_skill_missing'].format(skill=raw_skill, profession=local_profession(str(profession), lang)))
            return 2
        if key in done_skills:
            done_skills.remove(key)
            changed = True

    pace = getattr(args, 'pace', None)
    remind = getattr(args, 'remind', None)
    payload: dict[str, Any] = {
        'doneSkills': done_skills,
        'categoryOrder': list(progress.get('categoryOrder') or list(roadmap.keys())),
        'skillOrders': dict(progress.get('skillOrders') or {}),
        'selectedProfession': profession,
    }
    # Plan settings go out only when asked to change: the server keeps the stored ones otherwise.
    if pace is not None:
        payload['weeklyHours'] = pace or None
    if remind is not None:
        payload['remindWeekly'] = remind
    if changed or pace is not None or remind is not None or (args.profession and progress.get('selectedProfession') != profession):
        saved = await client.save_roadmap_progress(session_id, payload)
        progress = saved.get('progress') or progress

    skills = [str(s) for s in ((results.get('_formData') or {}).get('skills') or [])]
    market = result_country(results)
    path: dict[str, Any] | None = None
    with contextlib.suppress(ApiError):
        path = await client.learning_path(str(profession), skills, lang=lang, country=market)
    if path is not None and path.get('profession') != profession:
        path = None
    impact: dict[str, Any] | None = None
    if changed and done_skills:
        with contextlib.suppress(ApiError):
            impact = await client.progress_impact(str(profession), skills, done_skills, country=market)

    steps = order_steps(roadmap, (path or {}).get('steps') or [], list(progress.get('priority') or []))
    done_set = set(done_skills)
    open_steps = [step for step in steps if step['key'] not in done_set]
    weekly = progress.get('weeklyHours') if isinstance(progress.get('weeklyHours'), int) else None
    dates = step_dates(open_steps, weekly)

    if args.as_json:
        print(json.dumps({
            'session_id': session_id,
            'profession': profession,
            'done_skills': done_skills,
            'roadmap': roadmap,
            'path': path,
            'order': [step['key'] for step in steps],
            'weekly_hours': weekly,
            'remind_weekly': bool(progress.get('remindWeekly')),
            'impact': impact,
        }, ensure_ascii=False, indent=2))
        return 0

    total_steps = len(steps)
    done_count = total_steps - len(open_steps)
    lines: list[str] = [
        (
            f'[bold #FAFAFA]{local_profession(str(profession), lang)}[/]  ·  '
            f"[bold {GREEN}]{done_count}/{total_steps}[/] {cli['roadmap_completed']}  "
            f"[{TEXT_MUTED}]({cli['roadmap_session']} {session_id[:8]})[/]"
        )
    ]
    if path and path.get('steps'):
        hours = sum(int(step['path'].get('hours') or 0) for step in open_steps if step['path'])
        after = path['steps'][-1].get('ready_after')
        lines.append(
            cli['roadmap_summary'].format(
                muted=TEXT_MUTED,
                before=path.get('ready_before', 0),
                total=path.get('total', 0),
                after=after,
                hours=hours,
            )
        )
    elif path is None:
        lines.append(f"[{TEXT_MUTED}]{cli['roadmap_fallback']}[/]")
    if impact and impact.get('ready_vacancies_after') is not None:
        before, after = impact.get('ready_vacancies_before'), impact['ready_vacancies_after']
        lines.append(f"[bold {GREEN}]{cli['roadmap_impact'].format(before=before, after=after)}[/]")
    if weekly and dates:
        lines.append(
            cli['roadmap_pace_end'].format(
                muted=TEXT_MUTED,
                weekly=weekly,
                day=fmt_short_day(dates[open_steps[-1]['key']], lang),
            )
        )

    def meta(step: dict[str, Any]) -> str:
        parts = []
        info = step['path'] or {}
        if info.get('gain'):
            parts.append(fmt_vacancies_gain(int(info['gain']), lang))
        elif info.get('share'):
            parts.append(str(strings['plan_asked_in']).format(pct=round(info['share'] * 100)))
        if info.get('unlocks'):
            parts.append(cli['roadmap_only_missing'].format(n=info['unlocks']))
        if info.get('hours'):
            parts.append(str(strings['plan_hours']).format(h=info['hours']))
        if step['key'] in dates:
            parts.append(str(strings['plan_by_date']).format(day=fmt_short_day(dates[step['key']], lang)))
        return f'  [{TEXT_MUTED}]{" · ".join(parts)}[/]' if parts else ''

    if open_steps:
        first = open_steps[0]
        lines.append(f"\n[bold {GREEN}]{str(strings['plan_next_step']).format(total=len(open_steps))}[/]")
        lines.append(f'  [bold #FAFAFA]{markup_escape(skill_label(first["skill"]))}[/]{meta(first)}')
        course = main_course(first['info'])
        if course:
            title = markup_escape(str(course.get('title') or '')[:60])
            url = str(course.get('course_url') or '').replace('[', '%5B').replace(']', '%5D')
            platform_name = markup_escape(str(course.get('platform') or ''))
            link = f'[underline #A1A1AA link={url}]{title}[/]' if url else title
            lines.append(f'  [{TEXT_MUTED}]→[/] {link} [{TEXT_MUTED}]{platform_name}[/]')
        else:
            lines.append(f"  [{TEXT_MUTED}]{cli['roadmap_no_free_course']}[/]")
        if len(open_steps) > 1:
            lines.append(f"\n[bold #A1A1AA]{strings['plan_then']}[/]")
            for number, step in enumerate(open_steps[1:], start=2):
                lines.append(f'  [{TEXT_MUTED}]{number:>2}.[/] {markup_escape(skill_label(step["skill"]))}{meta(step)}')
    elif total_steps:
        lines.append(
            f"\n[bold {GREEN}]{cli['roadmap_all_done_head']}[/] "
            f"[{TEXT_MUTED}]{cli['roadmap_all_done_tail']}[/]"
        )
    learned = [step for step in steps if step['key'] in done_set]
    if learned:
        lines.append(
            f"\n[bold #A1A1AA]{strings['plan_learned']}[/]  "
            + ', '.join(f'[{GREEN}]✓[/] {markup_escape(skill_label(step["skill"]))}' for step in learned)
        )
    reminder = cli['roadmap_remind_on'] if progress.get('remindWeekly') else cli['roadmap_remind_off']
    pace_str = cli['roadmap_pace_val'].format(weekly=weekly) if weekly else cli['roadmap_pace_unset']
    lines.append(f"\n[{TEXT_MUTED}]{cli['roadmap_settings'].format(pace=pace_str, reminder=reminder)}[/]")
    lines.append(f'[{TEXT_MUTED}]careerflow roadmap --done <skill> | --undone <skill> | --pace 3|5|10|0 | --remind / --no-remind[/]')
    console.print(Panel('\n'.join(lines), title=cli['roadmap_panel_title'], border_style='#27272A'))
    if remind:
        console.print(f"[{TEXT_MUTED}]{cli['roadmap_remind_hint']}[/]")
    return 0


def result_country(results: dict[str, Any] | None) -> str:
    """The market a recommendation was made for, kept with it."""
    return normalize_country(((results or {}).get('_formData') or {}).get('country') or 'kz')


def match_notes(results: dict[str, Any], skills: list[str], lang: str) -> tuple[list[str], bool]:
    """What to say about the skills of a match, and whether its ranking is only about the number of vacancies."""
    cli = tr_cli(lang)
    unknown = [str(name) for name in results.get('unrecognized_skills') or []]
    meant = results.get('skill_suggestions') or {}
    named = [cli['match_perhaps'].format(name=name, meant=skill_label(meant[name])) if meant.get(name) else name for name in unknown]
    notes = [cli['match_unrecognized'].format(names=', '.join(named))] if unknown else []
    fits = list((results.get('skill_scores') or {}).values())
    if unknown and len(unknown) >= len(skills):
        return [*notes, cli['match_none_recognized']], True
    if fits and not any(fits):
        return [*notes, cli['match_no_fit']], True
    return notes, False


def extract_roadmap(results: dict[str, Any], profession: str) -> dict[str, Any]:
    """Return the profession's roadmap_with_courses map, falling back to gap/full skill groups."""
    by_prof = (results.get('roadmaps_by_profession') or {}).get(profession) or {}
    roadmap = by_prof.get('roadmap_with_courses') or {}
    if not roadmap and (not results.get('top_profession') or profession == results.get('top_profession')):
        roadmap = results.get('roadmap_with_courses') or {}
    if not roadmap:
        full_map = by_prof.get('gap') or by_prof.get('full') or results.get('full_roadmap') or {}
        roadmap = {cat: {s: {'courses': []} for s in (skills or [])} for cat, skills in full_map.items()}
    return roadmap


def order_steps(roadmap: dict[str, Any], path_steps: list[dict[str, Any]], priority: list[str]) -> list[dict[str, Any]]:
    """The roadmap's steps in the order the site shows them: skills asked first, then the learning path's order,
    then the rest in roadmap order."""
    def key_of(name: str) -> str:
        return ''.join(ch for ch in str(name).lower() if ch not in ' ._-')
    first = {key_of(skill): index for index, skill in enumerate(priority)}
    position = {key_of(step.get('skill', '')): index for index, step in enumerate(path_steps)}
    by_skill = {key_of(step.get('skill', '')): step for step in path_steps}
    steps = []
    for category, entries in roadmap.items():
        for skill, info in (entries or {}).items():
            steps.append({'key': f'{category}::{skill}', 'skill': str(skill), 'info': info if isinstance(info, dict) else {},
                          'path': by_skill.get(key_of(skill)), 'index': len(steps)})
    infinity = float('inf')
    steps.sort(key=lambda step: (first.get(key_of(step['skill']), infinity), position.get(key_of(step['skill']), infinity), step['index']))
    return steps


def step_dates(open_steps: list[dict[str, Any]], weekly_hours: int | None, today: date | None = None) -> dict[str, str]:
    """The day each open step should be done by at `weekly_hours` a week; empty when any step's hours are unknown."""
    if not weekly_hours or not open_steps or any(not (step['path'] or {}).get('hours') for step in open_steps):
        return {}
    start = today or date.today()
    hours = 0
    dates = {}
    for step in open_steps:
        hours += int(step['path']['hours'])
        dates[step['key']] = (start + timedelta(days=math.ceil(hours / weekly_hours * 7))).isoformat()
    return dates


def main_course(info: dict[str, Any]) -> dict[str, Any] | None:
    """The first course that is not paid: the site leaves paid courses out of the plan."""
    return next((course for course in info.get('courses') or [] if course.get('price_type') != 'paid' and course.get('title')), None)


def course_lines(courses: list[dict[str, Any]], lang: str) -> list[Text]:
    """Every course in three lines: its name, what it is like, and its address in full, because a hidden link is lost in a
    file and in terminals without links."""
    cli = tr_cli(lang)
    lines = []
    for number, course in enumerate(courses, 1):
        price = cli['price_audit'] if course.get('access') == 'audit' else fmt_course_price(course.get('price_type'), lang)
        facts = [course.get('platform'), course.get('language'), cli['courses_hours'].format(hours=course['hours']) if course.get('hours') else None,
                 price, f"★ {float(course['rating']):.1f}" if course.get('rating') else None]
        lines += [Text(f"\n{number:>2}  {course.get('title') or ''}"), Text('    ' + ' · '.join(str(fact) for fact in facts if fact), style=TEXT_MUTED)]
        if url := str(course.get('course_url') or ''):
            lines.append(Text(f'    {url}', style=f'{TEXT_MUTED} link {url}'))
        else:
            lines.append(Text(f"    {cli['courses_no_url']}", style=TEXT_MUTED))
    return lines


async def run_courses(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    cli = tr_cli(lang)
    skill = args.skill.strip()
    if not skill:
        print_error(console, cli, cli['courses_missing_skill'])
        return 2
    filters = {'price_types': ['free']} if args.free else {}
    # The server takes a phrase for one skill: "python and sql" would find the courses of one of them only.
    names = list(dict.fromkeys(name.strip() for name in re.split(r',|\s(?:and|и|және)\s', skill) if name.strip())) or [skill]
    data = await client.filter_courses(names, lang=lang, filters=filters)
    by_skill = data.get('courses_by_skills') or {}
    found = {name: by_skill.get(name) or by_skill.get(name.lower()) or [] for name in names}
    if len(names) == 1 and not found[names[0]]:
        found[names[0]] = next(iter(by_skill.values()), [])
    if args.as_json:
        courses = found[names[0]] if len(names) == 1 else [{'skill': name, **course} for name in names for course in found[name]]
        print(json.dumps({'skill': skill, 'courses': courses}, ensure_ascii=False, indent=2))
        return 0
    for name, courses in found.items():
        if not courses:
            console.print(f"[{TEXT_MUTED}]{cli['courses_empty'].format(skill=markup_escape(name))}[/]")
            continue
        console.print(f"[bold #FAFAFA]{cli['courses_title'].format(skill=markup_escape(skill_label(name)))}[/]")
        for line in course_lines(courses, lang):
            console.print(line, soft_wrap=True)
    return 0


async def run_ask(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
) -> int:
    question = args.question.strip()
    if not question:
        print_error(console, tr_cli(lang), phrases(lang)('Provide a career question, e.g. `careerflow ask "What should I learn next?"`.'))
        return 2
    creds = resolve_llm_env(args.provider)
    if creds is None:
        print_error(console, tr_cli(lang), phrases(lang)(
            'Missing AI API key in environment. Set GEMINI_API_KEY or ANTHROPIC_API_KEY in your shell (keys are never saved to disk).'
        ))
        return 2
    provider, api_key = creds

    session_id = args.session
    if not session_id and client.is_authenticated:
        history = await client.recommendation_history(limit=1, fresh=True)
        items = history.get('items') or []
        if items:
            session_id = str(items[0]['id'])
    if not session_id:
        if cfg.skills:
            rec = await client.recommend(cfg.skills, lang=lang, country=cfg.country)
            session_id = str(rec['session_id'])
        else:
            console.print(
                f'[bold {RED}]No recommendation session found.[/] Run `careerflow match "python, sql"` '
                f'or sign in with `careerflow login` first.'
            )
            return 2

    answer = await client.chat_stream(
        session_id,
        question,
        provider=provider,
        api_key=api_key,
        lang=lang,
        deep=bool(args.deep),
    )
    if args.as_json:
        print(json.dumps({'provider': provider, 'session_id': session_id, 'response': answer}, ensure_ascii=False, indent=2))
        return 0
    console.print(Panel(Text(answer or '(empty response)'), title=f'CareerFlow Assistant ({provider})', border_style='#3F3F46'))
    return 0


async def run_telegram(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str = 'en',
) -> int:
    cli = tr_cli(lang)
    action = getattr(args, 'tg_action', None) or 'status'
    if action == 'link':
        data = await client.telegram_link_start()
        if args.as_json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        url = str(data['url'])
        mins = max(1, int(data.get('expires_in', 900)) // 60)
        console.print(
            f"{cli['tg_link_prompt'].format(mins=mins)}\n"
            f'  [underline {GREEN} link={url}]{url}[/]'
        )
        if not args.no_browser:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(url)
        return 0

    if action == 'unlink':
        await client.telegram_link_delete()
        if args.as_json:
            print(json.dumps({'linked': False}, indent=2))
            return 0
        console.print(cli['tg_unlinked'].format(green=GREEN))
        return 0

    data = await client.telegram_link_status(fresh=True)
    if args.as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if not data.get('available'):
        console.print(f"[{TEXT_MUTED}]{cli['tg_not_configured']}[/]")
        return 0
    if data.get('linked'):
        console.print(cli['tg_status_linked'].format(green=GREEN))
    else:
        console.print(cli['tg_status_unlinked'].format(muted=TEXT_MUTED))
    return 0
