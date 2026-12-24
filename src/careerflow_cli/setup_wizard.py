"""Interactive & flag-driven quick setup wizard (`careerflow init`)."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from rich.console import Console

from careerflow_cli.api import normalize_city
from careerflow_cli.charts import GREEN, TEXT_MUTED
from careerflow_cli.config import (
    COUNTRIES,
    LANGS,
    UserConfig,
    load_config,
    normalize_country,
    save_config,
)
from careerflow_cli.fit import parse_skills_csv
from careerflow_cli.professions import normalize_place, profession_value, resolve_professions
from careerflow_cli.searches import save_search


def _prompt(
    label: str,
    default: str,
    *,
    input_fn: Callable[[str], str],
) -> str:
    suffix = f' [{default}]' if default else ''
    raw = input_fn(f'{label}{suffix}: ').strip()
    return raw if raw else default


def run_init_wizard(
    *,
    console: Console,
    cfg: UserConfig | None = None,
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
    """Configure defaults in `config.toml` and optionally create a starter saved search."""
    current = cfg or load_config(config_file)
    interactive = not non_interactive and not as_json and all(
        val is None for val in (country, lang, place, skills, search_name, profession, city)
    )

    try:
        if interactive:
            console.print('[bold #FAFAFA]CareerFlow quick setup[/] (press Enter to keep current default)')
            raw_country = _prompt(f"Market ({'/'.join(COUNTRIES)})", current.country, input_fn=input_fn)
            new_country = normalize_country(raw_country)

            raw_lang = _prompt(f"Language ({'/'.join(LANGS)})", current.lang, input_fn=input_fn).lower()
            if raw_lang not in LANGS:
                raise ValueError(f'Unknown language "{raw_lang}". Use: {", ".join(LANGS)}.')
            new_lang = raw_lang

            raw_place = _prompt('Default place (all | country | remote)', current.default_place or 'all', input_fn=input_fn).lower()
            new_place = '' if raw_place in {'', 'all'} else (normalize_place(raw_place) or '')

            default_skills_str = ', '.join(current.skills)
            raw_skills = _prompt('Your core skills (comma-separated, e.g. python, sql, docker)', default_skills_str, input_fn=input_fn)
            new_skills = parse_skills_csv(raw_skills)

            raw_search = _prompt('Optional starter saved search name (blank to skip, e.g. daily)', '', input_fn=input_fn)
            saved_search_name: str | None = raw_search or None
            saved_prof_raw: list[str] | None = None
            saved_city: str | None = None
            if saved_search_name:
                prof_input = _prompt('  Target profession(s) (e.g. ds ml, blank for all)', '', input_fn=input_fn)
                saved_prof_raw = [p for p in prof_input.replace(',', ' ').split() if p.strip()] or None
                city_input = _prompt('  City filter (e.g. astana, almaty, moscow, blank for any)', '', input_fn=input_fn)
                saved_city = normalize_city(city_input) if city_input else None
        else:
            new_country = normalize_country(country) if country is not None else current.country
            if lang is not None:
                if lang.lower() not in LANGS:
                    raise ValueError(f'Unknown language "{lang}". Use: {", ".join(LANGS)}.')
                new_lang = lang.lower()
            else:
                new_lang = current.lang
            if place is not None:
                new_place = '' if place.strip().lower() in {'', 'all'} else (normalize_place(place) or '')
            else:
                new_place = current.default_place
            new_skills = parse_skills_csv(skills) if skills is not None else list(current.skills)
            saved_search_name = search_name.strip() if search_name and search_name.strip() else None
            saved_prof_raw = profession
            saved_city = normalize_city(city) if city else None

        updated_cfg = UserConfig(
            lang=new_lang,
            country=new_country,
            default_place=new_place,
            api_url=current.api_url,
            skills=new_skills,
        )
        # A mistake in the profession is found before anything is written.
        resolved_profs = resolve_professions(saved_prof_raw) if saved_search_name and saved_prof_raw else []
        saved_path = save_config(updated_cfg, path=config_file)

        saved_search_payload: dict[str, Any] | None = None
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
            saved_search_payload = {'name': saved_search_name, 'spec': save_search(saved_search_name, spec)}
    except (ValueError, EOFError) as error:
        console.print(f'[bold #EF4444]Error:[/] {error}')
        return 2

    out: dict[str, Any] = {
        'config_path': str(saved_path),
        'country': updated_cfg.country.upper(),
        'lang': updated_cfg.lang,
        'default_place': updated_cfg.default_place or 'all',
        'skills': updated_cfg.skills,
        'saved_search': saved_search_payload,
    }
    if as_json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    console.print(f'[bold {GREEN}]Saved defaults[/] to {saved_path}')
    console.print(
        f"  [{TEXT_MUTED}]Market:[/] {updated_cfg.country.upper()} · "
        f"[{TEXT_MUTED}]Lang:[/] {updated_cfg.lang} · "
        f"[{TEXT_MUTED}]Place:[/] {updated_cfg.default_place or 'all'}"
    )
    if updated_cfg.skills:
        console.print(f"  [{TEXT_MUTED}]Skills:[/] {', '.join(updated_cfg.skills)}")
    if saved_search_payload:
        console.print(f"  [{TEXT_MUTED}]Saved search:[/] {saved_search_payload['name']}")
    console.print(f'[{TEXT_MUTED}]Next: try `careerflow me`, `careerflow digest`, or `careerflow mcp install cursor`.[/]')
    return 0
