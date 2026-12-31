"""Interactive & flag-driven quick setup wizard (`careerflow init`)."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from rich.console import Console
from rich.text import Text

from careerflow_cli.api import normalize_city
from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED
from careerflow_cli.config import (
    COUNTRIES,
    LANGS,
    UserConfig,
    load_config,
    normalize_country,
    save_config,
)
from careerflow_cli.console import print_error
from careerflow_cli.errors import LocalError
from careerflow_cli.fit import parse_skills_csv
from careerflow_cli.i18n import city_hint, tr_cli
from careerflow_cli.professions import check_place_market, normalize_place, profession_value, resolve_professions
from careerflow_cli.searches import load_searches, save_search, validate_search_name

T = TypeVar('T')


def _ask(label: str, default: str, parse: Callable[[str], T], *, console: Console, cli: dict[str, str], input_fn: Callable[[str], str]) -> T:
    """The answer to one question. A mistake is named and the question asked again, so the earlier answers are kept."""
    while True:
        raw = input_fn(f'{label} [{default}]: ' if default else f'{label}: ').strip() or default
        try:
            return parse(raw)
        except ValueError as error:
            print_error(console, cli, error)


def _language(raw: str) -> str:
    if raw.lower() not in LANGS:
        raise LocalError(f'Unknown language "{raw}". Use: {", ".join(LANGS)}.', 'init_bad_lang', raw=raw, allowed=', '.join(LANGS))
    return raw.lower()


def _market(raw: str) -> str:
    try:
        return normalize_country(raw)
    except ValueError as error:
        raise LocalError(str(error), 'init_bad_country', raw=raw) from None


def _place(raw: str, country: str) -> str:
    check_place_market(raw, country)
    return '' if raw.strip().lower() in {'', 'all'} else (normalize_place(raw) or '')


def _new_search(raw: str) -> str | None:
    if not raw:
        return None
    name = validate_search_name(raw)
    if name in load_searches():
        raise LocalError(f'The search "{name}" exists already.', 'init_search_taken', name=name)
    return name


def _city(raw: str, country: str, lang: str) -> str | None:
    if hint := city_hint(raw, country, lang):  # a search for it would find nothing, day after day
        raise ValueError(hint)
    return normalize_city(raw)


def _professions(raw: str) -> list[str]:
    """`ds ml` and `data engineer, ml`: a comma separates names of several words, a space alone separates short names."""
    if not raw.strip():
        return []
    named = [part.strip() for part in raw.split(',') if part.strip()]
    if len(named) == 1:
        try:
            return resolve_professions(named)
        except ValueError:
            if ' ' not in named[0]:
                raise
            named = named[0].split()
    return resolve_professions(named)


def run_init_wizard(
    *,
    console: Console,
    cfg: UserConfig | None = None,
    default_lang: str | None = None,
    default_country: str | None = None,
    country: str | None = None,
    lang: str | None = None,
    place: str | None = None,
    skills: str | None = None,
    search_name: str | None = None,
    profession: list[str] | None = None,
    city: str | None = None,
    non_interactive: bool = False,
    as_json: bool = False,
    config_file: Path | None = None,
    input_fn: Callable[[str], str] = input,
) -> int:
    """Configure defaults in `config.toml` and optionally create a starter saved search. `default_*`: the options given
    before `init`, which are offered as the answers."""
    current = cfg or load_config(config_file)
    market = normalize_country(default_country or current.country)
    speaks = lang.lower() if lang and lang.lower() in LANGS else default_lang or current.lang
    cli = tr_cli(speaks)
    interactive = not non_interactive and not as_json and all(
        val is None for val in (country, lang, place, skills, search_name, profession, city)
    )

    try:
        if interactive:
            def ask(label: str, default: str, parse: Callable[[str], T]) -> T:
                return _ask(label, default, parse, console=console, cli=cli, input_fn=input_fn)

            console.print(f"[bold #FAFAFA]{cli['init_title']}[/] · [{TEXT_MUTED}]{cli['init_hint']}[/]")
            new_lang = ask(f"{cli['init_lang']} ({'/'.join(LANGS)})", speaks, _language)
            cli = tr_cli(new_lang)  # the rest is asked in the chosen language
            new_country = ask(f"{cli['init_country']} ({'/'.join(COUNTRIES)})", market, _market)
            new_place = ask(cli['init_place'], current.default_place or 'all', lambda raw: _place(raw, new_country))
            new_skills = ask(cli['init_skills'], ', '.join(current.skills), parse_skills_csv)
            saved_search_name = ask(cli['init_search'], '', _new_search)
            resolved_profs: list[str] = []
            saved_city: str | None = None
            if saved_search_name:
                resolved_profs = ask(cli['init_prof'], '', _professions)
                saved_city = ask(cli['init_city'], '', lambda raw: _city(raw, new_country, new_lang))
        else:
            new_country = _market(country) if country is not None else market
            new_lang = _language(lang) if lang is not None else default_lang or current.lang
            new_place = _place(place, new_country) if place is not None else current.default_place
            new_skills = parse_skills_csv(skills) if skills is not None else list(current.skills)
            # A mistake is found before anything is written.
            saved_search_name = validate_search_name(search_name) if search_name and search_name.strip() else None
            saved_city = normalize_city(city) if city else None
            resolved_profs = resolve_professions(profession) if profession else []

        updated_cfg = UserConfig(
            lang=new_lang,
            country=new_country,
            default_place=new_place,
            api_url=current.api_url,
            skills=new_skills,
        )
        saved_path = save_config(updated_cfg, path=config_file)

        saved_search_payload: dict[str, Any] | None = None
        replaced = False
        if saved_search_name:
            spec: dict[str, Any] = {
                'country': new_country,
                'profession': profession_value(resolved_profs) if resolved_profs else None,
                'place': new_place or None,
                'city': saved_city,
                'fit': bool(new_skills),
                'sort': 'fit' if new_skills else 'date',
                'missing_max': 1 if new_skills else None,
                'limit': 30,
            }
            replaced = saved_search_name in load_searches()
            saved_search_payload = {'name': saved_search_name, 'spec': save_search(saved_search_name, spec)}
    except KeyboardInterrupt:
        console.print()
        console.print(f"[{TEXT_MUTED}]{cli['err_cancelled']}[/]")
        return 130
    except EOFError:  # Ctrl+D, or no terminal to ask in
        console.print()
        print_error(console, cli, cli['init_stopped'])
        return 2
    except ValueError as error:
        print_error(console, cli, error)
        return 2
    cli = tr_cli(updated_cfg.lang)
    if (hint := city_hint(saved_city, new_country, new_lang)):
        Console(stderr=True).print(Text(hint, style=AMBER))

    out: dict[str, Any] = {
        'config_path': str(saved_path),
        'country': updated_cfg.country.upper(),
        'lang': updated_cfg.lang,
        'default_place': updated_cfg.default_place or 'all',
        'skills': updated_cfg.skills,
        'saved_search': saved_search_payload,
        **({'replaced': True} if replaced else {}),
    }
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    console.print(Text(cli['init_saved'].format(path=saved_path), style=f'bold {GREEN}'), soft_wrap=True)
    rows = [
        ('init_row_market', updated_cfg.country.upper()),
        ('init_lang', updated_cfg.lang),
        ('init_row_place', updated_cfg.default_place or 'all'),
        ('init_row_skills', ', '.join(updated_cfg.skills)),
        ('search_replaced' if replaced else 'init_row_search', saved_search_payload['name'] if saved_search_payload else ''),
    ]
    for key, value in rows:
        if value:
            console.print(Text.assemble((f'  {cli[key]}: ', TEXT_MUTED), str(value)))
    console.print(Text(cli['init_next'], style=TEXT_MUTED))
    return 0
