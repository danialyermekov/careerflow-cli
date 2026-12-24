"""`careerflow doctor`: self-diagnostics for CLI version, API reachability, auth, config, and optional extras."""
from __future__ import annotations

import importlib.util
import json
import platform
import time
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from careerflow_cli import __version__
from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.charts import AMBER, GREEN, RED, TEXT_MUTED, fmt_count
from careerflow_cli.config import UserConfig, config_path, normalize_country
from careerflow_cli.fit import ResolvedSkills, resolve_user_skills_detail
from careerflow_cli.i18n import country_market_label, format_api_error, tr_cli
from careerflow_cli.searches import load_searches
from careerflow_cli.updater import InstallMethod, detect_install_method
from careerflow_cli.vacancies_store import load_last_vacancies


def _mcp_installed() -> bool:
    return importlib.util.find_spec('mcp') is not None


def _format_doctor_skills(detail: ResolvedSkills, cli: dict[str, str], *, authenticated: bool) -> str:
    parts = [('config', cli['doctor_skills_config'].format(count=detail.config_count))]
    if authenticated:
        parts.insert(0, ('account', cli['doctor_skills_no_account'] if detail.account_error is not None
                         else cli['doctor_skills_account'].format(count=detail.account_count or 0)))
    return ', '.join(f"{text} ({cli['doctor_skills_used']})" if detail.source == source else text for source, text in parts)


async def run_doctor(
    *,
    as_json: bool = False,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str = 'en',
    country: str | None = None,
    method: InstallMethod | None = None,
    mcp_available: bool | None = None,
) -> int:
    """Inspect local setup and live API health without exposing secrets or email."""
    import httpx

    cli = tr_cli(lang)
    eff_country = normalize_country(country or cfg.country)
    resolved_method = method or detect_install_method()
    has_mcp = _mcp_installed() if mcp_available is None else mcp_available
    cfg_file = config_path()
    searches_count = len(load_searches())
    last_vac_count = len(load_last_vacancies())

    api_ok = False
    api_latency_ms: int | None = None
    api_error: str | None = None
    market_updated: str | None = None
    market_open: int | None = None
    api_features: dict[str, bool] = {'eligibility': False, 'location_city': False, 'work_format': False}

    t0 = time.monotonic()
    try:
        hist = await client.market_history(days=7, country=eff_country, fresh=True)
        api_latency_ms = round((time.monotonic() - t0) * 1000)
        api_ok = True
        market_updated = str(hist.get('updated') or '') or None
        snap = hist.get('snapshot') or {}
        if isinstance(snap.get('open'), (int, float)):
            market_open = int(snap['open'])
        vac = await client.market_vacancies(country=eff_country, limit=1, fresh=True)
        sample = (vac.get('items') or [None])[0]
        if isinstance(sample, dict):
            api_features = {
                'eligibility': 'eligibility' in sample,
                'location_city': 'location_city' in sample,
                'work_format': 'work_format' in sample,
            }
    except ApiError as error:
        api_error = format_api_error(error, lang, default_url=client.base_url)
    except httpx.TimeoutException:
        api_error = cli['err_cold_start_timeout'].format(url=client.base_url)
    except httpx.HTTPError:
        api_error = cli['err_unreachable'].format(url=client.base_url)

    auth_state = 'not_signed_in'
    auth_display_name: str | None = None
    auth_error: str | None = None
    telegram_linked: bool | None = None
    if client.is_authenticated:
        try:
            acct = await client.account()
            auth_state = 'signed_in'
            auth_display_name = str(acct.get('display_name') or 'CareerFlow user')
            tg = acct.get('telegram')
            if isinstance(tg, dict):
                telegram_linked = bool(tg.get('linked'))
        except ApiError as error:
            if error.status_code == 401:
                auth_state = 'expired'
                auth_error = cli['doctor_auth_expired']
            else:
                auth_state = 'error'
                auth_error = format_api_error(error, lang, default_url=client.base_url)
        except httpx.HTTPError:
            auth_state = 'error'
            auth_error = cli['err_unreachable'].format(url=client.base_url)

    skills_detail = await resolve_user_skills_detail(None, client, cfg)

    ok = api_ok and auth_state in {'not_signed_in', 'signed_in'}

    payload: dict[str, Any] = {
        'ok': ok,
        'cli': {
            'version': __version__,
            'python': platform.python_version(),
            'os': platform.system(),
            'install_method': resolved_method.kind,
            'update_command': resolved_method.display,
            'mcp_extra': has_mcp,
        },
        'api': {
            'url': client.base_url,
            'ok': api_ok,
            'latency_ms': api_latency_ms,
            'updated': market_updated,
            'open_vacancies': market_open,
            'features': api_features,
            'error': api_error,
        },
        'auth': {
            'status': auth_state,
            'display_name': auth_display_name,
            'telegram_linked': telegram_linked,
            'error': auth_error,
        },
        'config': {
            'path': str(cfg_file),
            'exists': cfg_file.is_file(),
            'lang': lang,
            'country': eff_country.upper(),
            'default_place': cfg.default_place or 'all',
            'saved_skills_count': len(cfg.skills),
            'account_skills_count': skills_detail.account_count,
            'account_skills_error': skills_detail.account_error,
            'skills_source': skills_detail.source,
            'effective_skills_count': len(skills_detail.skills),
            'saved_searches_count': searches_count,
            'last_vacancies_count': last_vac_count,
        },
    }

    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    body = Text()

    def _row(status: str, label: str, detail: str) -> None:
        badge, style = {
            'ok': ('OK  ', f'bold {GREEN}'),
            'warn': ('WARN', f'bold {AMBER}'),
            'fail': ('FAIL', f'bold {RED}'),
        }[status]
        body.append(f'[{badge}] ', style=style)
        body.append(f'{label}: ', style='bold #FAFAFA')
        body.append(f'{detail}\n', style=TEXT_MUTED if status == 'warn' else '#E4E4E7')

    _row(
        'ok',
        cli['doctor_cli'],
        f'careerflow-cli {__version__} · Python {platform.python_version()} ({platform.system()}) · {resolved_method.kind}',
    )
    _row(
        'ok' if has_mcp else 'warn',
        cli['doctor_mcp'],
        cli['doctor_mcp_installed'] if has_mcp else cli['doctor_mcp_missing'],
    )

    _row(
        'ok',
        cli['doctor_market'],
        country_market_label(eff_country, lang),
    )
    if api_ok:
        absent = [name for name, given in api_features.items() if not given]
        feat_str = f" · {cli['doctor_no_fields'].format(fields=', '.join(absent))}" if absent else ''
        open_str = f" · {cli['doctor_open'].format(count=fmt_count(market_open))}" if market_open is not None else ''
        upd_str = f' ({market_updated})' if market_updated else ''
        _row('ok', cli['doctor_api'], f'{client.base_url} · {api_latency_ms} ms{open_str}{upd_str}{feat_str}')
    else:
        _row('fail', cli['doctor_api'], f'{client.base_url} · {api_error or "unreachable"}')

    if auth_state == 'signed_in':
        tg_note = ''
        if telegram_linked is True:
            tg_note = f" · {cli['doctor_tg_linked']}"
        elif telegram_linked is False:
            tg_note = f" · {cli['doctor_tg_unlinked']}"
        _row('ok', cli['doctor_auth'], f'{auth_display_name}{tg_note}')
    elif auth_state == 'not_signed_in':
        _row('warn', cli['doctor_auth'], cli['doctor_auth_optional'])
    else:
        _row('fail', cli['doctor_auth'], auth_error or cli['doctor_auth_expired'])

    cfg_detail = (
        f"{cfg_file} · lang={lang} · place={cfg.default_place or 'all'} · "
        f"{cli['doctor_saved'].format(searches=searches_count, vacancies=last_vac_count)}"
    )
    _row('ok', cli['doctor_config'], cfg_detail)
    skills_str = _format_doctor_skills(skills_detail, cli, authenticated=client.is_authenticated)
    _row('warn' if skills_detail.account_error else 'ok', cli['doctor_skills'], skills_str)

    console.print(Panel(body, title=cli['doctor_title'], border_style='#27272A'))
    return 0 if ok else 1
