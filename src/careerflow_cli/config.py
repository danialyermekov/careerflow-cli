"""Local user configuration stored in ~/.config/careerflow/config.toml (or %APPDATA% on Windows)."""
import json
import os
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from careerflow_cli.storage import keep_broken, write_text_atomic

LANGS = ('en', 'ru', 'kk')
COUNTRIES = ('kz', 'ru')
DEFAULT_COUNTRY = 'kz'

_COUNTRY_ALIASES: dict[str, str] = {
    'kz': 'kz',
    'kazakhstan': 'kz',
    'казахстан': 'kz',
    'кз': 'kz',
    'қазақстан': 'kz',
    'қз': 'kz',
    'ru': 'ru',
    'russia': 'ru',
    'россия': 'ru',
    'рф': 'ru',
    'ресей': 'ru',
}


def normalize_country(raw: str | None) -> str:
    """Normalize a market code (`kz` | `ru`, case-insensitive); raises ValueError on unknown values."""
    if raw is None or not str(raw).strip():
        return DEFAULT_COUNTRY
    key = str(raw).strip().lower()
    if key in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[key]
    raise ValueError(f"Unknown country '{raw}'. Use: kz | ru.")


def config_path() -> Path:
    if sys.platform == 'win32' and os.environ.get('APPDATA'):
        base = Path(os.environ['APPDATA'])
    elif os.environ.get('XDG_CONFIG_HOME'):
        base = Path(os.environ['XDG_CONFIG_HOME'])
    else:
        base = Path.home() / '.config'
    return base / 'careerflow' / 'config.toml'


@dataclass
class UserConfig:
    lang: str = 'en'
    country: str = DEFAULT_COUNTRY
    default_place: str = ''
    api_url: str = ''
    skills: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'UserConfig':
        lang = str(data.get('lang') or 'en').lower()
        if lang not in LANGS:
            lang = 'en'
        raw_country = str(data.get('country') or DEFAULT_COUNTRY).strip().lower()
        country = _COUNTRY_ALIASES.get(raw_country, DEFAULT_COUNTRY)
        place = str(data.get('default_place') or '').lower()
        if place not in {'', 'country', 'remote'}:
            place = ''
        api_url = str(data.get('api_url') or '').strip()
        raw_skills = data.get('skills') or []
        skills = [str(s).strip() for s in raw_skills if str(s).strip()] if isinstance(raw_skills, list) else []
        return cls(lang=lang, country=country, default_place=place, api_url=api_url, skills=skills)


def load_config(path: Path | None = None) -> UserConfig:
    target = path or config_path()
    if not target.is_file():
        return UserConfig()
    try:
        data = tomllib.loads(target.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as error:
        keep_broken(target, error)
        return UserConfig()
    return UserConfig.from_dict(data if isinstance(data, dict) else {})


def _toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # JSON escapes are TOML's too


def save_config(cfg: UserConfig, path: Path | None = None) -> Path:
    target = path or config_path()
    skills_list = ', '.join(_toml_str(s) for s in cfg.skills)
    lines = [
        f'lang = {_toml_str(cfg.lang)}',
        f'country = {_toml_str(cfg.country)}',
        f'default_place = {_toml_str(cfg.default_place)}',
        f'api_url = {_toml_str(cfg.api_url)}',
        f'skills = [{skills_list}]',
        '',
    ]
    write_text_atomic(target, '\n'.join(lines))
    return target
