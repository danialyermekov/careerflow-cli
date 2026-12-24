"""`careerflow search sync`: one list of saved searches for this computer and the CareerFlow account.

The site keeps searches in the account, counts their new vacancies and can report them in Telegram; the CLI keeps them in
searches.json. A search present on both sides holds the account's id in `account_id`. The account cannot change a
search's filters, so one saved again under the same name (`account_changed`) replaces the account's copy.
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import Any

from rich.console import Console
from rich.markup import escape

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.config import normalize_country
from careerflow_cli.console import print_error
from careerflow_cli.export import market_min_salary, parse_min_salary, parse_since
from careerflow_cli.i18n import tr_cli
from careerflow_cli.searches import load_searches, remove_search, rename_seen, store_searches

_SAME_NAME = ('profession', 'place', 'level', 'city', 'work_format', 'eligibility', 'exclude', 'source')
_SORT_TO_ACCOUNT = {'date': 'newest', 'salary': 'salary', 'fit': 'fit'}
_MAX_FRESH_DAYS = 30


@dataclass
class SyncResult:
    pulled: list[str] = field(default_factory=list)
    pushed: list[str] = field(default_factory=list)
    linked: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)


def account_filters(spec: dict[str, Any]) -> dict[str, Any] | None:
    """The filters of the account's search that finds the same vacancies, or None when it has no such filters."""
    if spec.get('missing_max') is not None or spec.get('hide_applied'):
        return None
    profession = spec.get('profession')
    if isinstance(profession, list):
        if len(profession) > 1:
            return None
        profession = profession[0] if profession else None
    country = normalize_country(spec.get('country') or 'kz')
    filters: dict[str, Any] = {key: spec.get(key) for key in _SAME_NAME}
    filters['profession'] = profession
    filters['q'] = spec.get('query')
    filters['country'] = 'RU' if country == 'ru' else None
    filters['sort'] = _SORT_TO_ACCOUNT.get(str(spec.get('sort') or ''))
    try:
        if spec.get('since'):
            days = math.ceil(parse_since(str(spec['since'])) / timedelta(days=1))
            filters['fresh_days'] = min(days, _MAX_FRESH_DAYS)
        if spec.get('min_salary'):
            filters['min_salary'] = market_min_salary(parse_min_salary(str(spec['min_salary']), default_country=country), country)
    except ValueError:
        return None
    if spec.get('salary_only') or spec.get('min_salary'):
        filters['has_salary'] = True
    return {key: value for key, value in filters.items() if value not in (None, '')}


def local_spec(filters: dict[str, Any]) -> dict[str, Any]:
    """The CLI's search for the account's filters."""
    spec: dict[str, Any] = {key: filters.get(key) for key in _SAME_NAME}
    spec['country'] = normalize_country(filters.get('country') or 'kz')
    spec['query'] = filters.get('q')
    if filters.get('fresh_days'):
        spec['since'] = f'{int(filters["fresh_days"])}d'
    if filters.get('min_salary'):
        spec['min_salary'] = str(int(filters['min_salary']))
    spec['salary_only'] = bool(filters.get('has_salary') or filters.get('min_salary'))
    spec['sort'] = {'salary': 'salary', 'fit': 'fit'}.get(str(filters.get('sort') or ''))
    spec['fit'] = spec['sort'] == 'fit'
    return {key: value for key, value in spec.items() if value not in (None, '', False)}


def _same(first: dict[str, Any], second: dict[str, Any]) -> bool:
    def comparable(filters: dict[str, Any]) -> dict[str, Any]:
        market = str(filters.get('country') or 'KZ').upper()
        kept = {key: value for key, value in filters.items() if key not in {'sort', 'country'} and value not in (None, '', False)}
        return {**kept, 'country': market, 'has_salary': bool(filters.get('has_salary') or filters.get('min_salary'))}
    return comparable(first) == comparable(second)


async def sync_searches(client: CareerFlowClient, lang: str) -> SyncResult:
    cli = tr_cli(lang)
    result = SyncResult()
    listing = await client.account_searches()
    remote = {str(item['id']): item for item in listing.get('items') or []}
    local = load_searches()

    async def push(name: str, spec: dict[str, Any], filters: dict[str, Any], notify: bool = False) -> None:
        try:
            created = await client.create_account_search(name, filters, notify_telegram=notify)
        except ApiError as error:
            if error.status_code not in {409, 422}:  # the name is taken, the account is full, or a filter is refused
                raise
            result.skipped[name] = str(error)
            return
        spec['account_id'] = str(created['id'])
        result.pushed.append(name)

    try:
        for name, spec in list(local.items()):
            linked = str(spec.get('account_id') or '')
            if not linked:
                continue
            changed = spec.pop('account_changed', None)
            item = remote.pop(linked, None)
            if item is None and not changed:  # deleted on the site
                del local[name]
                result.removed.append(name)
            elif item is None:
                spec.pop('account_id')
            elif changed:
                filters = account_filters(spec)
                if filters is None:
                    spec['account_changed'] = True
                    result.skipped[name] = cli['sync_unsupported']
                    continue
                if not _same(filters, item.get('filters') or {}):
                    await client.delete_account_search(linked)
                    spec.pop('account_id')
                    await push(name, spec, filters, bool(item.get('notify_telegram')))
            elif item.get('name') and item['name'] != name and item['name'] not in local:  # renamed on the site
                local[str(item['name'])] = local.pop(name)
                rename_seen(name, str(item['name']))
                result.renamed.append((name, str(item['name'])))

        for item in remote.values():
            name = str(item.get('name') or item['id'])
            filters = item.get('filters') or {}
            mine = local.get(name)
            if mine is None:
                local[name] = {**local_spec(filters), 'account_id': str(item['id'])}
                result.pulled.append(name)
            elif not mine.get('account_id') and _same(account_filters(mine) or {}, filters):
                mine['account_id'] = str(item['id'])
                result.linked.append(name)
            else:
                result.skipped[name] = cli['sync_name_taken']

        for name, spec in local.items():
            if spec.get('account_id') or name in result.skipped:
                continue
            filters = account_filters(spec)
            if filters is None:
                result.skipped[name] = cli['sync_unsupported']
                continue
            await push(name, spec, filters)
    finally:  # what was done before an error stays done
        for name in result.removed:
            remove_search(name)
        store_searches(local)
    return result


async def run_search_sync(args: argparse.Namespace, console: Console, client: CareerFlowClient, lang: str) -> int:
    cli = tr_cli(lang)
    if not client.is_authenticated:
        print_error(console, cli, cli['sync_needs_login'])
        return 2
    result = await sync_searches(client, lang)
    if getattr(args, 'as_json', False):
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2))
        return 0
    for key in ('pulled', 'pushed', 'linked', 'removed'):
        names = getattr(result, key)
        if names:
            console.print(f"[bold #16A34A]{cli[f'sync_{key}']}[/] {escape(', '.join(names))}")
    if result.renamed:
        console.print(f"[bold #16A34A]{cli['sync_renamed']}[/] {escape(', '.join(f'{old} → {new}' for old, new in result.renamed))}")
    for name, reason in result.skipped.items():
        console.print(f"[#A1A1AA]{cli['sync_skipped']}[/] {escape(name)}: {escape(reason)}")
    if not any(asdict(result).values()):
        console.print(cli['sync_nothing'])
    return 0
