"""Vacancy formatting, filtering, sorting, and file export (CSV, JSON, JSONL, Markdown) with append deduplication."""
import csv
import io
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from careerflow_cli.api import CURRENCY_TO_KZT, city_label, city_slugs, source_name
from careerflow_cli.charts import skill_label
from careerflow_cli.errors import LocalError
from careerflow_cli.fit import VacancyFit
from careerflow_cli.i18n import fmt_app_status, tr_cli
from careerflow_cli.searches import vacancy_id

MAX_SINCE_DAYS = 365
_SINCE_RE = re.compile(r'^\s*(\d+)\s*([hdwHDW])\s*$')
_MIN_SALARY_RE = re.compile(
    r'^\s*([\$€₽])?\s*(\d{1,3}(?:[\s\u00a0,.]\d{3})+|\d+(?:[.,]\d+)?)\s*(k|к|m|м)?\s*'
    r'(kzt|rub|usd|eur|тг|тенге|руб\.?|₽|\$|€)?\s*$',
    re.IGNORECASE,
)
_THOUSANDS_RE = re.compile(r'^\d{1,3}(?:[\s\u00a0,.]\d{3})+$')
_CUR_MAP = {
    '$': 'USD', 'usd': 'USD',
    '€': 'EUR', 'eur': 'EUR',
    '₽': 'RUB', 'rub': 'RUB', 'руб': 'RUB', 'руб.': 'RUB',
    'kzt': 'KZT', 'тг': 'KZT', 'тенге': 'KZT',
}
_MD_LINK_RE = re.compile(r'\]\((https?://[^)\s]+)\)')

EXPORT_FORMATS = ('csv', 'json', 'jsonl', 'md')
_EXT_TO_FORMAT = {
    '.csv': 'csv',
    '.json': 'json',
    '.jsonl': 'jsonl',
    '.ndjson': 'jsonl',
    '.md': 'md',
    '.markdown': 'md',
}


_WORK_FORMAT_LABELS: dict[str, dict[str, str]] = {
    'en': {'office': 'Office', 'hybrid': 'Hybrid', 'remote': 'Remote'},
    'ru': {'office': 'Офис', 'hybrid': 'Гибрид', 'remote': 'Удалённо'},
    'kk': {'office': 'Кеңсе', 'hybrid': 'Гибрид', 'remote': 'Қашықтан'},
}

_ELIGIBILITY_LABELS: dict[str, dict[str, str]] = {
    'en': {
        'kz': 'KZ',
        'worldwide': 'World',
        'kz_listed': 'KZ listed',
        'ru': 'In Russia',
        'ru_listed': 'Remote · Russia listed',
    },
    'ru': {
        'kz': 'КЗ',
        'worldwide': 'Мир',
        'kz_listed': 'КЗ в списке',
        'ru': 'В России',
        'ru_listed': 'Удалённо · Россия в списке стран',
    },
    'kk': {
        'kz': 'ҚЗ',
        'worldwide': 'Әлем',
        'kz_listed': 'ҚЗ тізімде',
        'ru': 'Ресейде',
        'ru_listed': 'Қашықтан · Ресей тізімде',
    },
}
_COUNTRY_PLACE_LABELS: dict[str, dict[str, str]] = {
    'en': {'KZ': 'KZ', 'RU': 'Russia'},
    'ru': {'KZ': 'KZ', 'RU': 'Россия'},
    'kk': {'KZ': 'KZ', 'RU': 'Ресей'},
}
_ELIGIBILITY_HEADERS = frozenset({'Access', 'Доступ', 'Қолжетім.'})


def format_vacancy_eligibility(item: dict[str, Any], lang: str = 'en') -> str:
    """Short localized eligibility reason (`kz` / `worldwide` / `kz_listed`), or '' if absent."""
    raw = item.get('eligibility')
    if not isinstance(raw, str) or not raw.strip():
        return ''
    key = raw.strip().lower()
    return _ELIGIBILITY_LABELS.get(lang, _ELIGIBILITY_LABELS['en']).get(key, raw.strip())


def _infer_eligibility(item: dict[str, Any]) -> str:
    raw = item.get('eligibility')
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower()
    loc_country = str(item.get('location_country') or '').strip().upper()
    if loc_country == 'KZ':
        return 'kz'
    if loc_country == 'RU':
        return 'ru'
    if item.get('is_remote') and item.get('worldwide'):
        return 'worldwide'
    if item.get('is_remote'):
        return 'kz_listed'
    return ''


def filter_by_eligibility(items: list[dict[str, Any]], eligibility: str | None) -> list[dict[str, Any]]:
    """Keep postings matching `eligibility` (`kz`, `worldwide`, `kz_listed`), with fallback for older servers."""
    if not eligibility or not str(eligibility).strip():
        return list(items)
    target = str(eligibility).strip().lower()
    return [item for item in items if _infer_eligibility(item) == target]


def format_work_format(fmt: str | None, lang: str = 'en') -> str:
    if not fmt:
        return ''
    key = fmt.strip().lower()
    return _WORK_FORMAT_LABELS.get(lang, _WORK_FORMAT_LABELS['en']).get(key, key.capitalize())


def normalize_vacancy_level(item: dict[str, Any]) -> str | None:
    """Canonical seniority value matching API/MCP filter values: junior / middle / senior / lead, or None."""
    raw = str(item.get('seniority') or '').strip().lower()
    if raw in {'intern', 'entry-level', 'junior'}:
        return 'junior'
    if raw in {'mid-level', 'middle'}:
        return 'middle'
    if raw == 'senior':
        return 'senior'
    if raw in {'manager', 'director', 'lead', 'staff', 'principal'}:
        return 'lead'
    return None


def format_vacancy_level(item: dict[str, Any]) -> str:
    """Compact seniority code for tables: Jun / Mid / Sen / Lead / —."""
    canon = normalize_vacancy_level(item)
    return {'junior': 'Jun', 'middle': 'Mid', 'senior': 'Sen', 'lead': 'Lead'}.get(canon or '', '—')


def _country_place_label(country_code: str, lang: str = 'en') -> str:
    code = country_code.strip().upper()
    return _COUNTRY_PLACE_LABELS.get(lang, _COUNTRY_PLACE_LABELS['en']).get(code, code)


_PLACES = {'en': ('Worldwide', 'Remote'), 'ru': ('Мир', 'Удалённо'), 'kk': ('Әлем', 'Қашықтан')}


def format_vacancy_place(item: dict[str, Any], *, lang: str = 'en', every_city: bool = False) -> str:
    """Return city + format when known (e.g. `Astana · Office`, `Moscow · Hybrid`), else country or `Worldwide`/`Remote`."""
    named = city_slugs(item)
    city = city_label(named[0], lang) if named else ''
    if len(named) > 1:  # one job, open in several cities
        city = ', '.join(city_label(slug, lang) for slug in named) if every_city else f'{city} +{len(named) - 1}'
    raw_fmt = str(item.get('work_format') or '').strip().lower()
    loc_country = str(item.get('location_country') or '').strip().upper()
    if item.get('is_remote') and item.get('worldwide'):
        return _PLACES[lang if lang in _PLACES else 'en'][0]
    if city:
        if raw_fmt in {'office', 'hybrid', 'remote'}:
            return f'{city} · {format_work_format(raw_fmt, lang)}'
        return city
    if raw_fmt in {'hybrid', 'office'}:
        fmt_lbl = format_work_format(raw_fmt, lang)
        if loc_country:
            return f'{_country_place_label(loc_country, lang)} · {fmt_lbl}'
        return fmt_lbl
    if loc_country and not item.get('is_remote'):
        return _country_place_label(loc_country, lang)
    if item.get('is_remote') or raw_fmt == 'remote':
        return _PLACES[lang if lang in _PLACES else 'en'][1]
    if loc_country:
        return _country_place_label(loc_country, lang)
    return _PLACES[lang if lang in _PLACES else 'en'][1]


def _compact_amount(val: float) -> str:
    if val >= 1_000_000:
        return f'{val / 1_000_000:.1f}M'.replace('.0M', 'M')
    if val >= 10_000:
        return f'{round(val / 1_000)}k'
    if val >= 1_000:
        return f'{val / 1_000:.1f}k'.replace('.0k', 'k')
    return str(round(val))


def _salary_period_suffix(raw_period: Any) -> str:
    period = str(raw_period or '').strip().lower()
    if period in {'hour', 'hourly'}:
        return '/hr'
    if period in {'annual', 'year', 'yearly'}:
        return '/yr'
    return ''


def format_vacancy_salary(item: dict[str, Any]) -> str:
    """Compact salary display for tables and exports (e.g. `300–500k KZT`, `$60–110/hr`, `€60–125k/yr`, `—`)."""
    lo_raw = item.get('salary_min')
    hi_raw = item.get('salary_max')
    lo = float(lo_raw) if isinstance(lo_raw, (int, float)) and lo_raw > 0 else None
    hi = float(hi_raw) if isinstance(hi_raw, (int, float)) and hi_raw > 0 else None
    if lo is None and hi is None:
        return '—'
    cur = str(item.get('salary_currency') or '').upper()
    prefix = {'USD': '$', 'EUR': '€'}.get(cur, '')
    if prefix:
        suffix = ''
    elif cur == 'RUB':
        suffix = ' ₽'
    else:
        suffix = f' {cur}' if cur else ''
    period_suffix = _salary_period_suffix(item.get('salary_period'))

    if lo is not None and hi is not None and round(lo) != round(hi):
        lo_s = _compact_amount(lo)
        hi_s = _compact_amount(hi)
        if lo_s.endswith('k') and hi_s.endswith('k') or lo_s.endswith('M') and hi_s.endswith('M'):
            lo_s = lo_s[:-1]
        return f'{prefix}{lo_s}–{hi_s}{suffix}{period_suffix}'
    if lo is not None and hi is not None:
        return f'{prefix}{_compact_amount(lo)}{suffix}{period_suffix}'
    if lo is not None:
        return f'{prefix}{_compact_amount(lo)}+{suffix}{period_suffix}'
    assert hi is not None
    return f'≤{prefix}{_compact_amount(hi)}{suffix}{period_suffix}'


def parse_min_salary(raw: str, *, default_country: str = 'kz', option: str = '--min-salary') -> float:
    """Parse a human-friendly monthly salary threshold (e.g. `500k`, `200k₽`, `180k руб`, `$3k`, `2500eur`) into KZT."""
    text = str(raw or '').strip() if not isinstance(raw, bool) else str(raw)
    match = _MIN_SALARY_RE.match(text) if text and not isinstance(raw, bool) and len(text) <= 40 else None
    if not match:
        raise LocalError(
            f'Invalid {option} "{raw}". Use e.g. 500k, 200k₽, 180k руб, $3k, 3000usd, or 2500eur.', 'err_sum', option=option, raw=raw
        )
    prefix, num_str, mult, suffix = match.groups()
    if prefix and suffix and _CUR_MAP.get(prefix.lower()) != _CUR_MAP.get(suffix.lower()):
        raise LocalError(
            f'Invalid {option} "{raw}". Use e.g. 500k, 200k₽, 180k руб, $3k, 3000usd, or 2500eur.', 'err_sum', option=option, raw=raw
        )
    seps = set(re.findall(r'[\s\u00a0,.]', num_str))
    if seps:
        if len(seps) > 1:
            raise LocalError(
                f'Invalid {option} "{raw}". Use e.g. 500k, 200k₽, 180k руб, $3k, 3000usd, or 2500eur.', 'err_sum', option=option, raw=raw
            )
        if mult:
            if _THOUSANDS_RE.fullmatch(num_str):
                amount = float(re.sub(r'[\s\u00a0,.]', '', num_str))
            else:
                amount = float(num_str.replace(',', '.'))
        else:
            if not _THOUSANDS_RE.fullmatch(num_str):
                raise LocalError(
                    f'Invalid {option} "{raw}". Use e.g. 500k, 500 000, 3,000 USD, or 2500eur.', 'err_sum', option=option, raw=raw
                )
            amount = float(re.sub(r'[\s\u00a0,.]', '', num_str))
    else:
        amount = float(num_str)
    if mult and mult.lower() in {'k', 'к'}:
        amount *= 1_000.0
    elif mult and mult.lower() in {'m', 'м'}:
        amount *= 1_000_000.0
    if amount <= 0:
        raise LocalError(f'Invalid {option} "{raw}". It must be above zero.', 'err_sum_zero', option=option, raw=raw)

    cur_token = (suffix or prefix or '').lower()
    default_cur = 'RUB' if str(default_country or 'kz').strip().lower() == 'ru' else 'KZT'
    cur = _CUR_MAP.get(cur_token, default_cur)
    return amount * CURRENCY_TO_KZT.get(cur, 1.0)


def market_min_salary(threshold_kzt: float | None, country: str | None) -> int | None:
    """A `parse_min_salary` threshold in the currency the server compares in: tenge for Kazakhstan, roubles for Russia."""
    if threshold_kzt is None:
        return None
    currency = 'RUB' if str(country or 'kz').strip().lower() == 'ru' else 'KZT'
    return min(max(1, int(threshold_kzt / CURRENCY_TO_KZT[currency])), 100_000_000)


def _vacancy_monthly_upper_kzt(item: dict[str, Any]) -> float | None:
    lo_raw = item.get('salary_min')
    hi_raw = item.get('salary_max')
    lo = float(lo_raw) if isinstance(lo_raw, (int, float)) and lo_raw > 0 else None
    hi = float(hi_raw) if isinstance(hi_raw, (int, float)) and hi_raw > 0 else None
    upper = hi if hi is not None else lo
    if upper is None:
        return None
    period = str(item.get('salary_period') or '').strip().lower()
    if period in {'annual', 'year', 'yearly'}:
        upper /= 12.0
    elif period in {'hour', 'hourly'}:
        upper *= 160.0
    currency = str(item.get('salary_currency') or '').strip().upper() or 'KZT'
    return upper * CURRENCY_TO_KZT.get(currency, 1.0)


def filter_min_salary(items: list[dict[str, Any]], threshold_kzt: float) -> list[dict[str, Any]]:
    """Keep postings whose stated monthly salary upper bound meets `threshold_kzt`."""
    out: list[dict[str, Any]] = []
    for item in items:
        val = _vacancy_monthly_upper_kzt(item)
        if val is not None and val >= threshold_kzt:
            out.append(item)
    return out


def parse_exclude_terms(raw: str | None) -> list[str]:
    """Parse comma/semicolon-separated case-insensitive exclusion terms."""
    if not raw:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    for part in str(raw).replace(';', ',').split(','):
        clean = part.strip().lower()
        if clean and clean not in seen:
            seen.add(clean)
            terms.append(clean)
    return terms


def filter_exclude(items: list[dict[str, Any]], terms: list[str]) -> list[dict[str, Any]]:
    """Drop postings matching any term in title, company, or detected skills."""
    if not terms:
        return list(items)
    out: list[dict[str, Any]] = []
    for item in items:
        skills_text = ' '.join(str(s) for s in (item.get('skills') or []))
        haystack = f"{item.get('title') or ''} {item.get('company') or ''} {skills_text}".lower()
        if not any(term in haystack for term in terms):
            out.append(item)
    return out


def parse_published_at(raw: str | None) -> datetime | None:
    """Parse an ISO timestamp or YYYY-MM-DD date string to a UTC-aware datetime."""
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if len(text) == 10:
        try:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=UTC)
        except ValueError:
            return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        try:
            d = date.fromisoformat(text[:10])
            return datetime(d.year, d.month, d.day, 23, 59, 59, tzinfo=UTC)
        except ValueError:
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def format_vacancy_age(published_at: str | None, lang: str = 'en', *, now: datetime | None = None) -> str:
    """Compact relative age string (today / 2d / 1mo) localized for en/ru/kk."""
    dt = parse_published_at(published_at)
    if dt is None:
        return '—'
    ref = (now or datetime.now(UTC)).astimezone(UTC)
    days = max(0, (ref.date() - dt.date()).days)
    if days == 0:
        return {'ru': 'сегодня', 'kk': 'бүгін'}.get(lang, 'today')
    if days < 30:
        unit = {'ru': 'д', 'kk': 'к'}.get(lang, 'd')
        return f'{days}{unit}'
    months = days // 30
    unit = {'ru': 'м', 'kk': 'а'}.get(lang, 'mo')
    return f'{months}{unit}'


def parse_since(raw: str) -> timedelta:
    """Parse a duration like `24h`, `3d`, `7d`, or `2w` into a timedelta."""
    match = _SINCE_RE.match(str(raw))
    if not match:
        raise LocalError(f'Invalid --since period "{raw}". Use e.g. 24h, 3d, 7d, or 2w.', 'err_since', raw=raw)
    amount = int(match.group(1))
    unit = match.group(2).lower()
    if amount <= 0:
        raise LocalError(f'Invalid --since period "{raw}". Duration must be positive.', 'err_since', raw=raw)
    hours = amount * {'h': 1, 'd': 24, 'w': 24 * 7}[unit]
    if hours > MAX_SINCE_DAYS * 24:
        raise LocalError(
            f'Invalid --since period "{raw}". The longest is {MAX_SINCE_DAYS}d.', 'err_since_long', raw=raw, days=MAX_SINCE_DAYS
        )
    return timedelta(hours=hours)


def since_to_published_after(raw: str, *, now: datetime | None = None) -> str:
    """Convert a `--since` period (e.g. `3d`) into an ISO UTC timestamp for server-side `published_after`."""
    delta = parse_since(raw)
    ref = (now or datetime.now(UTC)).astimezone(UTC)
    return (ref - delta).isoformat()


def filter_since(
    items: list[dict[str, Any]],
    since: timedelta,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Keep items published within `since` of `now` (UTC)."""
    cutoff = (now or datetime.now(UTC)).astimezone(UTC) - since
    kept: list[dict[str, Any]] = []
    for item in items:
        dt = parse_published_at(item.get('published_at'))
        if dt is not None and dt >= cutoff:
            kept.append(item)
    return kept


def _norm_url(url: str | None) -> str:
    return str(url or '').strip().rstrip('/')


_LOOK_ALIKES = str.maketrans('асеорхукнвмт', 'aceopxykhbmt')
_LEGAL_FORM = re.compile(r'\b(?:ао|тоо|ооо|оао|зао|ип|кгу|ркп|гу|llp|llc|jsc|inc|ltd|limited|plc|gmbh|тм|tm)\b')


def _job_key(item: dict[str, Any]) -> str:
    """The company and title compared loosely, as the market does when it counts a reposted job once (domain/postings.py on
    the site). Empty without a company: the title alone does not tell two employers apart."""
    def loose(text: str) -> str:
        return ' '.join(re.sub(r'[^\w+#]+', ' ', text.translate(_LOOK_ALIKES)).split())

    company = re.sub(r'\([^)]*\)|[«»"“”]', ' ', str(item.get('company') or '').lower()).strip()
    company = re.sub(r'[.,]\s.*$', '', company)  # a department after the name
    company = loose(_LEGAL_FORM.sub(' ', company))
    title = loose(str(item.get('title') or '').lower())
    return f'job:{company}|{title}' if company and title else ''


def build_applied_map(applications: list[dict[str, Any]]) -> dict[str, str]:
    """Build lookup map from vacancy ID / URL to application status."""
    mapping: dict[str, str] = {}
    for app in applications:
        status = str(app.get('status') or 'applied')
        vid = vacancy_id(app)
        if vid:
            mapping[vid] = status
        url = _norm_url(app.get('url'))
        if url:
            mapping[url] = status
        if job := _job_key(app):
            mapping.setdefault(job, status)
    return mapping


def applied_status_for(item: dict[str, Any], applied_map: dict[str, str] | None) -> str | None:
    """Return tracked application status for a vacancy if present in `applied_map`."""
    if not applied_map:
        return None
    vid = vacancy_id(item)
    if vid and vid in applied_map:
        return applied_map[vid]
    url = _norm_url(item.get('url'))
    if url and url in applied_map:
        return applied_map[url]
    return None


def applied_to_same_job(item: dict[str, Any], applied_map: dict[str, str] | None) -> str | None:
    """Status of an application to another posting of this job: employers publish one again under a new id. It is only
    shown, never used to hide a posting: a company can also have two openings with one title."""
    if not applied_map or applied_status_for(item, applied_map):
        return None
    return applied_map.get(_job_key(item))


def _item_dedup_key(item: dict[str, Any]) -> str:
    vid = vacancy_id(item)
    if vid:
        return vid
    return _norm_url(item.get('url')) or f"{item.get('title', '')}::{item.get('company', '')}"


def infer_export_format(path: Path, *, explicit: str | None = None) -> str:
    """Resolve export format from explicit flag or output file extension."""
    if explicit:
        fmt = explicit.lower()
        if fmt not in EXPORT_FORMATS:
            raise ValueError(f'Unsupported export format "{explicit}". Use csv, json, jsonl, or md.')
        return fmt
    ext = path.suffix.lower()
    if ext in _EXT_TO_FORMAT:
        return _EXT_TO_FORMAT[ext]
    raise LocalError(
        f'Cannot infer format from "{path.name}". Use extension .csv, .json, .jsonl, or .md (or pass --csv/--json/--md).',
        'err_format', name=path.name,
    )


def _csv_columns(has_fit: bool, has_applied: bool, has_eligibility: bool = False) -> list[str]:
    cols = [
        'title',
        'company',
        'profession',
        'seniority',
        'place',
        'location_city',
        'work_format',
    ]
    if has_eligibility:
        cols.append('eligibility')
    cols.extend([
        'source',
        'salary',
        'salary_min',
        'salary_max',
        'salary_currency',
        'published_at',
        'skills',
        'url',
        'id',
    ])
    if has_fit:
        cols.extend(['fit_matched', 'fit_total', 'missing_skills'])
    if has_applied:
        cols.append('applied_status')
    return cols


def _csv_safe(value: str) -> str:
    """Prefix leading formula characters so spreadsheet apps do not evaluate vacancy text as formulas."""
    if value and value[0] in {'=', '+', '-', '@', '\t', '\r'}:
        return "'" + value
    return value


def _csv_row_dict(
    item: dict[str, Any],
    fit: VacancyFit | None = None,
    applied_status: str | None = None,
) -> dict[str, str]:
    skills_raw = item.get('skills') or []
    skills_str = ', '.join(str(s) for s in skills_raw) if isinstance(skills_raw, list) else str(skills_raw)
    elig_raw = item.get('eligibility')
    elig_str = elig_raw.strip() if isinstance(elig_raw, str) else ''
    row: dict[str, str] = {
        'id': vacancy_id(item),
        'title': str(item.get('title') or ''),
        'company': str(item.get('company') or ''),
        'profession': str(item.get('profession') or ''),
        'seniority': str(item.get('seniority') or ''),
        'place': format_vacancy_place(item, every_city=True),
        'location_city': str(item.get('location_city') or ''),
        'work_format': str(item.get('work_format') or ''),
        'eligibility': elig_str,
        'source': source_name(item.get('source'), url=item.get('url'), country=item.get('location_country')),
        'salary': format_vacancy_salary(item),
        'salary_min': str(item['salary_min']) if item.get('salary_min') is not None else '',
        'salary_max': str(item['salary_max']) if item.get('salary_max') is not None else '',
        'salary_currency': str(item.get('salary_currency') or ''),
        'published_at': str(item.get('published_at') or ''),
        'skills': skills_str,
        'url': str(item.get('url') or ''),
    }
    if fit is not None:
        row['fit_matched'] = str(fit.matched)
        row['fit_total'] = str(fit.total)
        row['missing_skills'] = ', '.join(fit.missing)
    if applied_status:
        row['applied_status'] = applied_status
    return {k: _csv_safe(v) for k, v in row.items()}


def format_vacancies_csv(
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None = None,
    applied_map: dict[str, str] | None = None,
) -> str:
    """Serialize vacancies to RFC 4180 CSV text."""
    has_applied = bool(applied_map and any(applied_status_for(i, applied_map) for i in items))
    has_eligibility = any(bool(format_vacancy_eligibility(i)) for i in items)
    header = _csv_columns(fits is not None, has_applied, has_eligibility)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=header, extrasaction='ignore')
    writer.writeheader()
    for idx, item in enumerate(items):
        fit = fits[idx] if fits is not None else None
        status = applied_status_for(item, applied_map)
        writer.writerow(_csv_row_dict(item, fit, status))
    return buf.getvalue()


def _md_escape(text: str) -> str:
    return text.replace('|', '\\|').replace('\n', ' ').replace('\r', '').strip()


def _md_row_line(
    num: int,
    item: dict[str, Any],
    *,
    fit: VacancyFit | None = None,
    include_fit_cols: bool = False,
    include_eligibility_col: bool = False,
    applied_status: str | None = None,
    lang: str = 'en',
) -> str:
    title = _md_escape(str(item.get('title') or ''))
    url = str(item.get('url') or '').strip()
    title_cell = f'[{title}]({url})' if url else title
    if applied_status:
        title_cell += f' `[{fmt_app_status(applied_status, lang)}]`'
    company = _md_escape(str(item.get('company') or '—'))
    place = format_vacancy_place(item, lang=lang)
    salary = _md_escape(format_vacancy_salary(item))
    age = format_vacancy_age(item.get('published_at'), lang)
    src = _md_escape(source_name(item.get('source'), url=item.get('url'), country=item.get('location_country')))
    cells = [str(num), title_cell, company, place]
    if include_eligibility_col:
        cells.append(_md_escape(format_vacancy_eligibility(item, lang) or '—'))
    cells.extend([salary, age])
    if include_fit_cols:
        if fit is not None:
            missing = ', '.join(skill_label(s) for s in fit.missing[:4])
            if len(fit.missing) > 4:
                missing += f' +{len(fit.missing) - 4}'
            cells.extend([fit.label, _md_escape(missing or '—')])
        else:
            cells.extend(['—', '—'])
    cells.append(src)
    return '| ' + ' | '.join(cells) + ' |'


def format_vacancies_markdown(
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None = None,
    applied_map: dict[str, str] | None = None,
    lang: str = 'en',
    start_index: int = 1,
) -> str:
    """Format vacancies as a GitHub-flavored Markdown table."""
    cli = tr_cli(lang)
    include_fit = fits is not None
    include_eligibility = any(bool(format_vacancy_eligibility(i, lang)) for i in items)
    headers = ['#', cli['col_title'], cli['col_company'], cli['col_place']]
    aligns = ['---:', '---', '---', '---']
    if include_eligibility:
        headers.append(cli['vac_col_eligibility'])
        aligns.append('---')
    headers.extend([cli['vac_col_salary'], cli['vac_col_age']])
    aligns.extend(['---:', '---:'])
    if include_fit:
        headers.extend([cli['vac_col_fit'], cli['vac_col_missing']])
        aligns.extend(['---:', '---'])
    headers.append(cli['col_source'])
    aligns.append('---')
    lines = [
        '| ' + ' | '.join(headers) + ' |',
        '| ' + ' | '.join(aligns) + ' |',
    ]
    for idx, item in enumerate(items):
        fit = fits[idx] if fits is not None else None
        status = applied_status_for(item, applied_map)
        lines.append(
            _md_row_line(
                idx + start_index,
                item,
                fit=fit,
                include_fit_cols=include_fit,
                include_eligibility_col=include_eligibility,
                applied_status=status,
                lang=lang,
            )
        )
    return '\n'.join(lines) + '\n'


def _json_item_payload(
    item: dict[str, Any],
    fit: VacancyFit | None = None,
    applied_status: str | None = None,
) -> dict[str, Any]:
    out = dict(item)
    if fit is not None:
        out['fit'] = {'matched': fit.matched, 'total': fit.total, 'missing': list(fit.missing)}
    if applied_status:
        out['applied_status'] = applied_status
    return out


def export_vacancies_to_file(
    path: Path,
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None = None,
    fmt: str | None = None,
    append: bool = False,
    applied_map: dict[str, str] | None = None,
    lang: str = 'en',
) -> tuple[int, int, int]:
    """Write or append vacancies to `path` with deduplication. Returns `(added, skipped, total)`."""
    resolved_fmt = infer_export_format(path, explicit=fmt)
    path.parent.mkdir(parents=True, exist_ok=True)
    exists_non_empty = append and path.is_file() and path.stat().st_size > 0

    if resolved_fmt == 'csv':
        return _export_csv(path, items, fits=fits, append=exists_non_empty, applied_map=applied_map)
    if resolved_fmt == 'json':
        return _export_json(path, items, fits=fits, append=exists_non_empty, applied_map=applied_map)
    if resolved_fmt == 'jsonl':
        return _export_jsonl(path, items, fits=fits, append=exists_non_empty, applied_map=applied_map)
    return _export_md(path, items, fits=fits, append=exists_non_empty, applied_map=applied_map, lang=lang)


def _detect_csv_delimiter(header_line: str) -> str:
    try:
        return csv.Sniffer().sniff(header_line, delimiters=',;').delimiter
    except csv.Error:
        return ';' if header_line.count(';') > header_line.count(',') else ','


def _export_csv(
    path: Path,
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None,
    append: bool,
    applied_map: dict[str, str] | None,
) -> tuple[int, int, int]:
    existing_rows: list[dict[str, str]] = []
    existing_cols: list[str] = []
    seen_keys: set[str] = set()
    delimiter = ','
    if append:
        with path.open('r', encoding='utf-8-sig', newline='') as fh:
            first_line = fh.readline()
            delimiter = _detect_csv_delimiter(first_line)
            fh.seek(0)
            reader = csv.DictReader(fh, delimiter=delimiter)
            existing_cols = list(reader.fieldnames or [])
            if 'id' not in existing_cols and 'url' not in existing_cols:
                raise ValueError(f'Cannot append to "{path}": existing CSV must contain an "id" or "url" column.')
            for row in reader:
                existing_rows.append(dict(row))
                key = (row.get('id') or '').strip() or _norm_url(row.get('url'))
                if key:
                    seen_keys.add(key)
                url_key = _norm_url(row.get('url'))
                if url_key:
                    seen_keys.add(url_key)

    has_applied = bool(applied_map and any(applied_status_for(i, applied_map) for i in items))
    has_eligibility = any(bool(format_vacancy_eligibility(i)) for i in items)
    target_cols = list(existing_cols) if existing_cols else _csv_columns(fits is not None, has_applied, has_eligibility)
    for col in _csv_columns(fits is not None, has_applied, has_eligibility):
        if col not in target_cols:
            target_cols.append(col)

    added_rows: list[dict[str, str]] = []
    skipped = 0
    for idx, item in enumerate(items):
        key = _item_dedup_key(item)
        url_key = _norm_url(item.get('url'))
        if (key and key in seen_keys) or (url_key and url_key in seen_keys):
            skipped += 1
            continue
        if key:
            seen_keys.add(key)
        if url_key:
            seen_keys.add(url_key)
        fit = fits[idx] if fits is not None else None
        status = applied_status_for(item, applied_map)
        added_rows.append(_csv_row_dict(item, fit, status))

    all_rows = existing_rows + added_rows
    with path.open('w', encoding='utf8', newline='') as fh:
        writer = csv.DictWriter(fh, fieldnames=target_cols, delimiter=delimiter, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(all_rows)
    return len(added_rows), skipped, len(all_rows)


def _export_json(
    path: Path,
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None,
    append: bool,
    applied_map: dict[str, str] | None,
) -> tuple[int, int, int]:
    wrapper_dict: dict[str, Any] | None = None
    existing_items: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    if append:
        try:
            raw = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError) as error:
            raise ValueError(f'Cannot append to "{path}": existing file is not valid JSON.') from error
        if isinstance(raw, list):
            existing_items = [x for x in raw if isinstance(x, dict)]
        elif isinstance(raw, dict) and isinstance(raw.get('items'), list):
            wrapper_dict = dict(raw)
            existing_items = [x for x in raw['items'] if isinstance(x, dict)]
        else:
            raise ValueError(f'Cannot append to "{path}": expected a JSON list or an object with an "items" list.')
        for entry in existing_items:
            key = _item_dedup_key(entry)
            url_key = _norm_url(entry.get('url'))
            if key:
                seen_keys.add(key)
            if url_key:
                seen_keys.add(url_key)

    added: list[dict[str, Any]] = []
    skipped = 0
    for idx, item in enumerate(items):
        key = _item_dedup_key(item)
        url_key = _norm_url(item.get('url'))
        if (key and key in seen_keys) or (url_key and url_key in seen_keys):
            skipped += 1
            continue
        if key:
            seen_keys.add(key)
        if url_key:
            seen_keys.add(url_key)
        fit = fits[idx] if fits is not None else None
        status = applied_status_for(item, applied_map)
        added.append(_json_item_payload(item, fit, status))

    merged = existing_items + added
    if wrapper_dict is not None:
        wrapper_dict['items'] = merged
        wrapper_dict['total'] = len(merged)
        output: Any = wrapper_dict
    else:
        output = merged
    path.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    return len(added), skipped, len(merged)


def _export_jsonl(
    path: Path,
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None,
    append: bool,
    applied_map: dict[str, str] | None,
) -> tuple[int, int, int]:
    existing_count = 0
    seen_keys: set[str] = set()
    if append:
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            try:
                entry = json.loads(stripped)
            except ValueError as error:
                raise ValueError(f'Cannot append to "{path}": invalid JSONL line.') from error
            if isinstance(entry, dict):
                existing_count += 1
                key = _item_dedup_key(entry)
                url_key = _norm_url(entry.get('url'))
                if key:
                    seen_keys.add(key)
                if url_key:
                    seen_keys.add(url_key)

    new_lines: list[str] = []
    skipped = 0
    for idx, item in enumerate(items):
        key = _item_dedup_key(item)
        url_key = _norm_url(item.get('url'))
        if (key and key in seen_keys) or (url_key and url_key in seen_keys):
            skipped += 1
            continue
        if key:
            seen_keys.add(key)
        if url_key:
            seen_keys.add(url_key)
        fit = fits[idx] if fits is not None else None
        status = applied_status_for(item, applied_map)
        new_lines.append(json.dumps(_json_item_payload(item, fit, status), ensure_ascii=False))

    if append:
        if new_lines:
            existing_text = path.read_text(encoding='utf-8-sig')
            prefix = '' if (not existing_text or existing_text.endswith('\n')) else '\n'
            with path.open('a', encoding='utf8') as fh:
                fh.write(prefix + '\n'.join(new_lines) + '\n')
    else:
        path.write_text(('\n'.join(new_lines) + '\n') if new_lines else '', encoding='utf8')
    return len(new_lines), skipped, existing_count + len(new_lines)


def _export_md(
    path: Path,
    items: list[dict[str, Any]],
    *,
    fits: list[VacancyFit] | None,
    append: bool,
    applied_map: dict[str, str] | None,
    lang: str,
) -> tuple[int, int, int]:
    if not append:
        deduped_items: list[dict[str, Any]] = []
        deduped_fits: list[VacancyFit] | None = [] if fits is not None else None
        seen_keys: set[str] = set()
        skipped = 0
        for idx, item in enumerate(items):
            key = _item_dedup_key(item)
            url_key = _norm_url(item.get('url'))
            if (key and key in seen_keys) or (url_key and url_key in seen_keys):
                skipped += 1
                continue
            if key:
                seen_keys.add(key)
            if url_key:
                seen_keys.add(url_key)
            deduped_items.append(item)
            if deduped_fits is not None and fits is not None:
                deduped_fits.append(fits[idx])
        md = format_vacancies_markdown(deduped_items, fits=deduped_fits, applied_map=applied_map, lang=lang)
        path.write_text(md, encoding='utf8')
        return len(deduped_items), skipped, len(deduped_items)

    existing_text = path.read_text(encoding='utf-8-sig')
    lines = [line for line in existing_text.splitlines() if line.strip()]
    table_lines = [line for line in lines if line.lstrip().startswith('|')]
    if len(table_lines) < 2:
        # Existing file has no Markdown table yet; append a fresh table below it.
        deduped_items = []
        deduped_fits = [] if fits is not None else None
        seen_keys = set()
        skipped = 0
        for idx, item in enumerate(items):
            key = _item_dedup_key(item)
            if key in seen_keys:
                skipped += 1
                continue
            seen_keys.add(key)
            deduped_items.append(item)
            if deduped_fits is not None and fits is not None:
                deduped_fits.append(fits[idx])
        md = format_vacancies_markdown(deduped_items, fits=deduped_fits, applied_map=applied_map, lang=lang)
        sep = '\n\n' if existing_text.strip() else ''
        path.write_text(existing_text.rstrip() + sep + md, encoding='utf8')
        return len(deduped_items), skipped, len(deduped_items)

    header_line = table_lines[0]
    header_cols = [c.strip() for c in header_line.strip().strip('|').split('|')]
    include_eligibility = any(c in _ELIGIBILITY_HEADERS for c in header_cols)
    include_fit = (len(header_cols) - int(include_eligibility)) >= 9
    existing_data_rows = table_lines[2:]
    seen_urls: set[str] = set()
    for row_line in existing_data_rows:
        for url_match in _MD_LINK_RE.findall(row_line):
            seen_urls.add(_norm_url(url_match))

    new_row_lines: list[str] = []
    skipped = 0
    next_num = len(existing_data_rows) + 1
    for idx, item in enumerate(items):
        url_key = _norm_url(item.get('url'))
        dedup_marker = url_key or _item_dedup_key(item)
        if dedup_marker in seen_urls:
            skipped += 1
            continue
        seen_urls.add(dedup_marker)
        fit = fits[idx] if fits is not None else None
        status = applied_status_for(item, applied_map)
        new_row_lines.append(
            _md_row_line(
                next_num,
                item,
                fit=fit,
                include_fit_cols=include_fit,
                include_eligibility_col=include_eligibility,
                applied_status=status,
                lang=lang,
            )
        )
        next_num += 1

    if new_row_lines:
        prefix = '' if existing_text.endswith('\n') else '\n'
        with path.open('a', encoding='utf8') as fh:
            fh.write(prefix + '\n'.join(new_row_lines) + '\n')
    return len(new_row_lines), skipped, len(existing_data_rows) + len(new_row_lines)


_LEGAL_PREFIX_RE = re.compile(
    r'\b(?:тоо|ооо|ао|зао|пао|ип|жшс|ақ|llc|inc|ltd|corp|gmbh|limited|company|co)\b\.?',
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r'[^\w\s]+', re.UNICODE)


def _normalize_dedupe_text(raw: str | None, *, strip_legal: bool = False) -> str:
    text = str(raw or '').strip().lower().replace('ё', 'е')
    if not text:
        return ''
    if strip_legal:
        text = _LEGAL_PREFIX_RE.sub(' ', text)
    text = _NON_ALNUM_RE.sub(' ', text)
    return ' '.join(text.split())


def _vacancy_richness_score(item: dict[str, Any]) -> tuple[int, int, int, str]:
    """Prefer items with salary, non-hh metadata, more skills, and newer published_at."""
    has_salary = 1 if (item.get('salary_min') is not None or item.get('salary_max') is not None) else 0
    non_hh = 1 if str(item.get('source') or '').strip().lower() != 'hh' else 0
    skill_count = len(item.get('skills') or [])
    published = str(item.get('published_at') or '')
    return (has_salary, non_hh, skill_count, published)


def _dedupe_format_key(item: dict[str, Any]) -> str:
    fmt = str(item.get('work_format') or '').strip().lower()
    if fmt:
        return fmt
    if item.get('is_remote'):
        return 'remote'
    return ''


def dedupe_vacancies(
    items: list[dict[str, Any]],
    *,
    country: str = 'kz',
) -> tuple[list[dict[str, Any]], int]:
    """Soft-deduplicate cross-posted vacancies by normalized (company, title, city, work_format).

    Never merges postings from different cities or with different work formats.
    Preserves the first-seen position in the list, keeps the richest card as primary,
    and attaches `also_on` (other board display names) on merged copies without mutating inputs.
    """
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    order: list[tuple[str, str, str, str] | tuple[str, int]] = []
    singles: dict[int, dict[str, Any]] = {}

    for idx, item in enumerate(items):
        comp = _normalize_dedupe_text(item.get('company'), strip_legal=True)
        title = _normalize_dedupe_text(item.get('title'))
        if not comp or not title:
            order.append(('__single__', idx))
            singles[idx] = item
            continue
        city_key = str(item.get('location_city') or '').strip().lower()
        fmt_key = _dedupe_format_key(item)
        key = (comp, title, city_key, fmt_key)
        if key not in groups:
            groups[key] = [item]
            order.append(key)
        else:
            groups[key].append(item)

    result: list[dict[str, Any]] = []
    merged_count = 0
    for marker in order:
        if len(marker) == 2:
            result.append(singles[marker[1]])
            continue
        group = groups[marker]
        if len(group) == 1:
            result.append(group[0])
            continue
        merged_count += len(group) - 1
        primary = max(group, key=_vacancy_richness_score)
        primary_src = source_name(
            primary.get('source'),
            url=primary.get('url'),
            country=primary.get('location_country') or country,
        )
        also_on: list[str] = []
        for other in group:
            if other is primary:
                continue
            other_src = source_name(
                other.get('source'),
                url=other.get('url'),
                country=other.get('location_country') or country,
            )
            if other_src and other_src != primary_src and other_src not in also_on:
                also_on.append(other_src)
        if also_on:
            copy = dict(primary)
            copy['also_on'] = also_on
            result.append(copy)
        else:
            result.append(primary)
    return result, merged_count
