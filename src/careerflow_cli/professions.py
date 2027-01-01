"""Canonical CareerFlow professions, slugs, localized names, and fuzzy alias resolution."""
import difflib
import re
from collections.abc import Sequence

from careerflow_cli.errors import LocalError

PROFESSIONS: tuple[str, ...] = (
    'Machine Learning Engineer',
    'AI Engineer',
    'Data Scientist',
    'Data Engineer',
    'System Analyst',
    'Business Analyst',
    'Data Analyst',
    'Product Manager',
    'Project Manager',
    'UI/UX Designer',
    'QA Engineer',
    'Mobile Developer',
    'Frontend Developer',
    'Full-stack Developer',
    'Backend Developer',
    '1C Developer',
    'Cloud Engineer',
    'Security Engineer',
    'System Administrator',
    'IT Support Specialist',
    'Solutions Architect',
    'Embedded Engineer',
    'Software Engineer',
)

# Developers of one language. The server counts them inside Backend Developer and Software Engineer as well, and a vacancy
# naming two languages under both, so they are accepted wherever a profession is but never added to the professions.
LANGUAGES: tuple[str, ...] = (
    'Java Developer',
    'Python Developer',
    'Go Developer',
    'C# Developer',
    'PHP Developer',
    'C++ Developer',
)

LANGUAGE_ALIASES: dict[str, str] = {
    'java': 'Java Developer',
    'python': 'Python Developer',
    'django': 'Python Developer',
    'go': 'Go Developer',
    'golang': 'Go Developer',
    'c#': 'C# Developer',
    'csharp': 'C# Developer',
    '.net': 'C# Developer',
    'dotnet': 'C# Developer',
    'php': 'PHP Developer',
    'c++': 'C++ Developer',
    'cpp': 'C++ Developer',
}

LOCAL_NAMES: dict[str, dict[str, str]] = {
    'ru': {
        'System Analyst': 'Системный аналитик',
        'Embedded Engineer': 'Embedded-разработчик',
        'Machine Learning Engineer': 'ML-инженер',
        'AI Engineer': 'AI-инженер',
        'Data Scientist': 'Специалист по Data Science',
        'Data Engineer': 'Инженер данных',
        'Business Analyst': 'Бизнес-аналитик',
        'Data Analyst': 'Аналитик данных',
        'Product Manager': 'Продакт-менеджер',
        'Project Manager': 'Проджект-менеджер',
        'UI/UX Designer': 'UI/UX-дизайнер',
        'QA Engineer': 'QA-инженер',
        'Mobile Developer': 'Мобильный разработчик',
        'Frontend Developer': 'Фронтенд-разработчик',
        'Full-stack Developer': 'Fullstack-разработчик',
        'Backend Developer': 'Бэкенд-разработчик',
        '1C Developer': 'Программист 1С',
        'Cloud Engineer': 'Облачный инженер',
        'Security Engineer': 'Специалист по информационной безопасности',
        'System Administrator': 'Системный администратор',
        'IT Support Specialist': 'Специалист техподдержки',
        'Solutions Architect': 'Архитектор решений',
        'Software Engineer': 'Инженер-программист',
        'Java Developer': 'Java-разработчик',
        'Python Developer': 'Python-разработчик',
        'Go Developer': 'Go-разработчик',
        'C# Developer': 'C#-разработчик',
        'PHP Developer': 'PHP-разработчик',
        'C++ Developer': 'C++-разработчик',
    },
    'kk': {
        'System Analyst': 'Жүйелік аналитик',
        'Embedded Engineer': 'Embedded әзірлеуші',
        'Machine Learning Engineer': 'ML инженері',
        'AI Engineer': 'AI инженері',
        'Data Scientist': 'Data Science маманы',
        'Data Engineer': 'Деректер инженері',
        'Business Analyst': 'Бизнес-аналитик',
        'Data Analyst': 'Деректер аналитигі',
        'Product Manager': 'Өнім менеджері',
        'Project Manager': 'Жоба менеджері',
        'UI/UX Designer': 'UI/UX дизайнері',
        'QA Engineer': 'QA инженері',
        'Mobile Developer': 'Мобильді әзірлеуші',
        'Frontend Developer': 'Фронтенд-әзірлеуші',
        'Full-stack Developer': 'Fullstack-әзірлеуші',
        'Backend Developer': 'Бэкенд-әзірлеуші',
        '1C Developer': '1С бағдарламашысы',
        'Cloud Engineer': 'Бұлттық инженер',
        'Security Engineer': 'Ақпараттық қауіпсіздік маманы',
        'System Administrator': 'Жүйелік әкімші',
        'IT Support Specialist': 'Техникалық қолдау маманы',
        'Solutions Architect': 'Шешімдер сәулетшісі',
        'Software Engineer': 'Бағдарламалық инженер',
        'Java Developer': 'Java әзірлеушісі',
        'Python Developer': 'Python әзірлеушісі',
        'Go Developer': 'Go әзірлеушісі',
        'C# Developer': 'C# әзірлеушісі',
        'PHP Developer': 'PHP әзірлеушісі',
        'C++ Developer': 'C++ әзірлеушісі',
    },
}

ALIASES: dict[str, str] = {
    'sa': 'System Analyst',
    'systems analyst': 'System Analyst',
    'системный аналитик': 'System Analyst',
    'embedded': 'Embedded Engineer',
    'firmware': 'Embedded Engineer',
    'fpga': 'Embedded Engineer',
    'ml': 'Machine Learning Engineer',
    'mle': 'Machine Learning Engineer',
    'ml engineer': 'Machine Learning Engineer',
    'ai': 'AI Engineer',
    'llm engineer': 'AI Engineer',
    'prompt engineer': 'AI Engineer',
    'ai инженер': 'AI Engineer',
    'ds': 'Data Scientist',
    'data science': 'Data Scientist',
    'de': 'Data Engineer',
    'ba': 'Business Analyst',
    'da': 'Data Analyst',
    'bi': 'Data Analyst',
    'pm': 'Product Manager',
    'product': 'Product Manager',
    'proj': 'Project Manager',
    'project': 'Project Manager',
    'ux': 'UI/UX Designer',
    'ui': 'UI/UX Designer',
    'ui/ux': 'UI/UX Designer',
    'designer': 'UI/UX Designer',
    'qa': 'QA Engineer',
    'tester': 'QA Engineer',
    'тестировщик': 'QA Engineer',
    'mobile': 'Mobile Developer',
    'android': 'Mobile Developer',
    'ios': 'Mobile Developer',
    'fe': 'Frontend Developer',
    'frontend': 'Frontend Developer',
    'фронтенд': 'Frontend Developer',
    'fs': 'Full-stack Developer',
    'fullstack': 'Full-stack Developer',
    'full stack': 'Full-stack Developer',
    'be': 'Backend Developer',
    'backend': 'Backend Developer',
    'бэкенд': 'Backend Developer',
    '1c': '1C Developer',
    '1с': '1C Developer',
    'cloud': 'Cloud Engineer',
    'devops': 'Cloud Engineer',
    'sre': 'Cloud Engineer',
    'sec': 'Security Engineer',
    'security': 'Security Engineer',
    'infosec': 'Security Engineer',
    'иб': 'Security Engineer',
    'sysadmin': 'System Administrator',
    'сисадмин': 'System Administrator',
    'support': 'IT Support Specialist',
    'helpdesk': 'IT Support Specialist',
    'техподдержка': 'IT Support Specialist',
    'architect': 'Solutions Architect',
    'se': 'Software Engineer',
    'swe': 'Software Engineer',
    'dev': 'Software Engineer',
    'developer': 'Software Engineer',
    'разработчик': 'Software Engineer',
    'devops engineer': 'Cloud Engineer',
    'devops / cloud engineer': 'Cloud Engineer',
    'cybersecurity': 'Security Engineer',
    'cybersecurity engineer': 'Security Engineer',
    'it support / helpdesk': 'IT Support Specialist',
    'аналитик данных': 'Data Analyst',
    'дата саентист': 'Data Scientist',
    'дата инженер': 'Data Engineer',
    'бизнес аналитик': 'Business Analyst',
}


class ProfessionNotFoundError(LocalError):
    """Raised when a user-supplied profession name does not match any known profession."""

    def __init__(self, query: str, suggestions: list[str]) -> None:
        self.query = query
        self.suggestions = suggestions
        hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ''
        super().__init__(
            f"Unknown profession '{query}'.{hint} Run 'careerflow professions' to list them.",
            'err_profession_close' if suggestions else 'err_profession', query=query, names=', '.join(suggestions),
        )


def profession_slug(name: str) -> str:
    """The page of a profession or language on careerflow.live: 'C++ Developer' -> 'cpp-developer'."""
    return re.sub(r'[^a-z0-9]+', '-', name.lower().replace('+', 'p').replace('#', 'sharp')).strip('-')


def local_profession(name: str, lang: str = 'en') -> str:
    return LOCAL_NAMES.get(lang, {}).get(name, name)


def _lookup_table() -> dict[str, str]:
    table: dict[str, str] = {}
    for prof in PROFESSIONS + LANGUAGES:
        table[prof.lower()] = prof
        table[profession_slug(prof)] = prof
        table[profession_slug(prof).replace('-', ' ')] = prof
    for mapping in LOCAL_NAMES.values():
        for canonical, translated in mapping.items():
            table[translated.lower()] = canonical
    for alias, canonical in (ALIASES | LANGUAGE_ALIASES).items():
        table[alias.lower()] = canonical
    return table


_LOOKUP = _lookup_table()


def is_profession_name(raw: str) -> bool:
    """Whether it is a name, a slug or an alias as it stands, not a guess."""
    return ' '.join(raw.split()).lower() in _LOOKUP


def resolve_profession(raw: str, extra_names: list[str] | None = None) -> str:
    """Resolve a profession name case-insensitively with slug, localized name, and alias support."""
    cleaned = ' '.join(raw.strip().split())
    key = cleaned.lower()
    if key in _LOOKUP:
        return _LOOKUP[key]
    for name in extra_names or ():
        if name.lower() == key:
            return name
    # Unique substring match (e.g. "data anal" -> "Data Analyst").
    all_names = list(dict.fromkeys([*PROFESSIONS, *LANGUAGES, *(extra_names or ())]))
    substring = [name for name in all_names if key in name.lower()]
    if len(substring) == 1:
        return substring[0]
    candidates = difflib.get_close_matches(key, list(_LOOKUP.keys()), n=4, cutoff=0.5)
    suggestions = list(dict.fromkeys(_LOOKUP[c] for c in candidates))[:3]
    if not suggestions and substring:
        suggestions = substring[:3]
    raise ProfessionNotFoundError(cleaned, suggestions)


def resolve_professions(
    raw: str | Sequence[str] | None,
    extra_names: list[str] | None = None,
) -> list[str]:
    """Resolve one or more profession values (space-separated, comma/semicolon-separated, or repeated)."""
    if raw is None:
        return []
    parts: list[str] = [raw] if isinstance(raw, str) else [str(item) for item in raw]
    tokens = [
        tok.strip()
        for part in parts
        for tok in part.replace(';', ',').split(',')
        if tok.strip()
    ]
    resolved: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        canonical = resolve_profession(token, extra_names=extra_names)
        if canonical not in seen:
            seen.add(canonical)
            resolved.append(canonical)
    return resolved


def profession_value(professions: Sequence[str]) -> str | list[str] | None:
    """Compact representation: None for 0, str for 1 (legacy-compatible), list[str] for 2+."""
    if not professions:
        return None
    if len(professions) == 1:
        return professions[0]
    return list(professions)


def format_professions(professions: str | Sequence[str] | None, lang: str = 'en') -> str:
    """Render one or more canonical profession names in `lang` joined by ` + `."""
    if not professions:
        return ''
    items = [professions] if isinstance(professions, str) else [str(p) for p in professions if str(p)]
    return ' + '.join(local_profession(name, lang) for name in items)


PLACE_VALUES: tuple[str, ...] = ('country', 'remote')


_MARKET_NAMES = {
    'kz': {'kz', 'kazakhstan', 'казахстан', 'қазақстан'},
    'ru': {'ru', 'russia', 'россия', 'рф', 'ресей'},
}


def check_place_market(raw: str | None, country: str, *, for_config: bool = False) -> None:
    """`--place kz` means "in the country", so next to the Russian market it would show Russia under the name of Kazakhstan."""
    named = next((code for code, names in _MARKET_NAMES.items() if str(raw or '').strip().lower() in names), None)
    if named and named != country.lower():
        if for_config:  # `--country` before the command is for one run; the saved market has an option of its own
            command = f'careerflow config --country {named} --place {raw}'
            raise LocalError(f"Place '{raw}' is in another market: {command}", 'err_place_market_config', raw=raw, command=command)
        raise LocalError(f"Place '{raw}' is in another market: use --country {named}.", 'err_place_market', raw=raw, country=named)


def normalize_place(raw: str | None) -> str | None:
    """Accept country, local, kz, ru, remote (case-insensitive) and normalize to API values."""
    if raw is None or not raw.strip():
        return None
    key = raw.strip().lower()
    if key in {'country', 'local'} | _MARKET_NAMES['kz'] | _MARKET_NAMES['ru']:
        return 'country'
    if key in {'remote', 'удалённо', 'удаленно', 'қашықтан'}:
        return 'remote'
    raise LocalError(f"Unknown place '{raw}'. Use: country (or kz/ru) | remote.", 'err_place', raw=raw)


def market_place(place: str | None, country: str) -> str | None:
    """`place` of a tool; "kz" next to the Russian market would answer about Russia under the name of Kazakhstan."""
    if not place or not place.strip():
        return None
    try:
        check_place_market(place, country)
    except LocalError as err:
        raise ValueError(f'place "{place}" is another market: pass country="{str(err.values["country"]).upper()}" or place="country".') from None
    return normalize_place(place)
