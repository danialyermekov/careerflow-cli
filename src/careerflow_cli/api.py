"""HTTP client for CareerFlow's public and personal JSON API (careerflow.live by default).

Handles Render cold starts with a generous timeout and automatic retries on transient
network / 5xx / 429 responses, while caching read-only GETs in memory for 5 minutes.
When authenticated with a `cf_cli_...` token, sends `Authorization: Bearer ...` without
ever logging or echoing credentials in error messages.
"""
import asyncio
import contextlib
import json
import os
import secrets
import time
from collections.abc import Callable, Sequence
from typing import Any, Self
from urllib.parse import urlparse

import httpx

from careerflow_cli import __version__
from careerflow_cli.config import normalize_country
from careerflow_cli.http_cache import (
    DEFAULT_DISK_CACHE_TTL,
    DiskCache,
    disk_cache_disabled,
    is_public_cacheable_path,
)

DEFAULT_API_URL = 'https://careerflow.live'
DEFAULT_CACHE_TTL = 300.0
DEFAULT_TIMEOUT = 35.0
RETRY_STATUSES = frozenset({429, 502, 503, 504})
SOURCE_NAMES = {
    'hh': 'hh.kz',
    'freehire': 'freehire.me',
    'himalayas': 'Himalayas',
    'remoteok': 'Remote OK',
}
VACANCY_SOURCES = ('hh', 'freehire', 'himalayas', 'remoteok')
VACANCY_LEVELS = ('junior', 'junior-1-3', 'middle', 'senior', 'lead')
WORK_FORMATS = ('office', 'hybrid', 'remote')
ELIGIBILITY_VALUES = ('kz', 'worldwide', 'kz_listed', 'ru', 'ru_listed')
KZ_CITIES = (
    'astana', 'almaty', 'shymkent', 'karaganda', 'atyrau', 'aktau', 'aktobe',
    'kostanay', 'pavlodar', 'oskemen', 'oral', 'semey', 'taraz', 'petropavl',
    'kokshetau', 'kyzylorda', 'taldykorgan', 'turkestan', 'zhezkazgan',
)
RU_CITIES = (
    'moscow', 'saint-petersburg', 'novosibirsk', 'yekaterinburg', 'kazan',
    'nizhny-novgorod', 'chelyabinsk', 'samara', 'omsk', 'rostov-on-don',
    'ufa', 'krasnoyarsk', 'voronezh', 'perm', 'volgograd', 'krasnodar',
    'saratov', 'tyumen', 'tomsk', 'innopolis', 'kaliningrad', 'izhevsk',
    'irkutsk', 'vladivostok', 'khabarovsk',
)
ALL_KNOWN_CITIES = (*KZ_CITIES, *RU_CITIES)
_CITY_ALIASES: dict[str, str] = {
    'astana': 'astana', 'астана': 'astana', 'nur-sultan': 'astana', 'нур-султан': 'astana',
    'almaty': 'almaty', 'алматы': 'almaty', 'alma-ata': 'almaty', 'алма-ата': 'almaty',
    'shymkent': 'shymkent', 'шымкент': 'shymkent',
    'karaganda': 'karaganda', 'karagandy': 'karaganda', 'караганда': 'karaganda', 'қарағанды': 'karaganda',
    'atyrau': 'atyrau', 'атырау': 'atyrau',
    'aktau': 'aktau', 'актау': 'aktau', 'ақтау': 'aktau',
    'aktobe': 'aktobe', 'актобе': 'aktobe', 'ақтөбе': 'aktobe',
    'kostanay': 'kostanay', 'костанай': 'kostanay', 'қостанай': 'kostanay',
    'pavlodar': 'pavlodar', 'павлодар': 'pavlodar',
    'oskemen': 'oskemen', 'усть-каменогорск': 'oskemen', 'өскемен': 'oskemen',
    'oral': 'oral', 'uralsk': 'oral', 'уральск': 'oral', 'орал': 'oral',
    'semey': 'semey', 'семей': 'semey',
    'taraz': 'taraz', 'тараз': 'taraz',
    'petropavl': 'petropavl', 'петропавловск': 'petropavl', 'петропавл': 'petropavl',
    'kokshetau': 'kokshetau', 'кокшетау': 'kokshetau', 'көкшетау': 'kokshetau',
    'kyzylorda': 'kyzylorda', 'кызылорда': 'kyzylorda', 'қызылорда': 'kyzylorda',
    'taldykorgan': 'taldykorgan', 'талдыкорган': 'taldykorgan', 'талдықорған': 'taldykorgan',
    'turkestan': 'turkestan', 'туркестан': 'turkestan', 'түркістан': 'turkestan',
    'zhezkazgan': 'zhezkazgan', 'жезказган': 'zhezkazgan', 'жезқазған': 'zhezkazgan',
    # Russia
    'moscow': 'moscow', 'москва': 'moscow', 'мск': 'moscow', 'мәскеу': 'moscow',
    'saint-petersburg': 'saint-petersburg', 'saint petersburg': 'saint-petersburg', 'st petersburg': 'saint-petersburg',
    'spb': 'saint-petersburg', 'спб': 'saint-petersburg', 'питер': 'saint-petersburg',
    'санкт-петербург': 'saint-petersburg', 'санкт петербург': 'saint-petersburg',
    'novosibirsk': 'novosibirsk', 'новосибирск': 'novosibirsk', 'нск': 'novosibirsk',
    'yekaterinburg': 'yekaterinburg', 'ekaterinburg': 'yekaterinburg', 'екатеринбург': 'yekaterinburg', 'екб': 'yekaterinburg',
    'kazan': 'kazan', 'казань': 'kazan', 'қазан': 'kazan',
    'nizhny-novgorod': 'nizhny-novgorod', 'nizhny novgorod': 'nizhny-novgorod', 'нижний новгород': 'nizhny-novgorod', 'нн': 'nizhny-novgorod',
    'chelyabinsk': 'chelyabinsk', 'челябинск': 'chelyabinsk',
    'samara': 'samara', 'самара': 'samara',
    'omsk': 'omsk', 'омск': 'omsk', 'омбы': 'omsk',
    'rostov-on-don': 'rostov-on-don', 'rostov on don': 'rostov-on-don', 'rostov': 'rostov-on-don',
    'ростов-на-дону': 'rostov-on-don', 'ростов на дону': 'rostov-on-don', 'ростов': 'rostov-on-don',
    'ufa': 'ufa', 'уфа': 'ufa',
    'krasnoyarsk': 'krasnoyarsk', 'красноярск': 'krasnoyarsk',
    'voronezh': 'voronezh', 'воронеж': 'voronezh',
    'perm': 'perm', 'пермь': 'perm',
    'volgograd': 'volgograd', 'волгоград': 'volgograd',
    'krasnodar': 'krasnodar', 'краснодар': 'krasnodar',
    'saratov': 'saratov', 'саратов': 'saratov',
    'tyumen': 'tyumen', 'тюмень': 'tyumen',
    'tomsk': 'tomsk', 'томск': 'tomsk',
    'innopolis': 'innopolis', 'иннополис': 'innopolis',
    'kaliningrad': 'kaliningrad', 'калининград': 'kaliningrad',
    'izhevsk': 'izhevsk', 'ижевск': 'izhevsk',
    'irkutsk': 'irkutsk', 'иркутск': 'irkutsk',
    'vladivostok': 'vladivostok', 'владивосток': 'vladivostok',
    'khabarovsk': 'khabarovsk', 'хабаровск': 'khabarovsk',
}
CITY_LABELS: dict[str, dict[str, str]] = {
    'en': {
        'astana': 'Astana', 'almaty': 'Almaty', 'shymkent': 'Shymkent', 'karaganda': 'Karaganda',
        'atyrau': 'Atyrau', 'aktau': 'Aktau', 'aktobe': 'Aktobe', 'kostanay': 'Kostanay',
        'pavlodar': 'Pavlodar', 'oskemen': 'Oskemen', 'oral': 'Oral', 'semey': 'Semey',
        'taraz': 'Taraz', 'petropavl': 'Petropavl', 'kokshetau': 'Kokshetau',
        'kyzylorda': 'Kyzylorda', 'taldykorgan': 'Taldykorgan', 'turkestan': 'Turkestan',
        'zhezkazgan': 'Zhezkazgan',
        'moscow': 'Moscow', 'saint-petersburg': 'Saint Petersburg', 'novosibirsk': 'Novosibirsk',
        'yekaterinburg': 'Yekaterinburg', 'kazan': 'Kazan', 'nizhny-novgorod': 'Nizhny Novgorod',
        'chelyabinsk': 'Chelyabinsk', 'samara': 'Samara', 'omsk': 'Omsk',
        'rostov-on-don': 'Rostov-on-Don', 'ufa': 'Ufa', 'krasnoyarsk': 'Krasnoyarsk',
        'voronezh': 'Voronezh', 'perm': 'Perm', 'volgograd': 'Volgograd',
        'krasnodar': 'Krasnodar', 'saratov': 'Saratov', 'tyumen': 'Tyumen',
        'tomsk': 'Tomsk', 'innopolis': 'Innopolis', 'kaliningrad': 'Kaliningrad',
        'izhevsk': 'Izhevsk', 'irkutsk': 'Irkutsk', 'vladivostok': 'Vladivostok',
        'khabarovsk': 'Khabarovsk',
    },
    'ru': {
        'astana': 'Астана', 'almaty': 'Алматы', 'shymkent': 'Шымкент', 'karaganda': 'Караганда',
        'atyrau': 'Атырау', 'aktau': 'Актау', 'aktobe': 'Актобе', 'kostanay': 'Костанай',
        'pavlodar': 'Павлодар', 'oskemen': 'Усть-Каменогорск', 'oral': 'Уральск', 'semey': 'Семей',
        'taraz': 'Тараз', 'petropavl': 'Петропавловск', 'kokshetau': 'Кокшетау',
        'kyzylorda': 'Кызылорда', 'taldykorgan': 'Талдыкорган', 'turkestan': 'Туркестан',
        'zhezkazgan': 'Жезказган',
        'moscow': 'Москва', 'saint-petersburg': 'Санкт-Петербург', 'novosibirsk': 'Новосибирск',
        'yekaterinburg': 'Екатеринбург', 'kazan': 'Казань', 'nizhny-novgorod': 'Нижний Новгород',
        'chelyabinsk': 'Челябинск', 'samara': 'Самара', 'omsk': 'Омск',
        'rostov-on-don': 'Ростов-на-Дону', 'ufa': 'Уфа', 'krasnoyarsk': 'Красноярск',
        'voronezh': 'Воронеж', 'perm': 'Пермь', 'volgograd': 'Волгоград',
        'krasnodar': 'Краснодар', 'saratov': 'Саратов', 'tyumen': 'Тюмень',
        'tomsk': 'Томск', 'innopolis': 'Иннополис', 'kaliningrad': 'Калининград',
        'izhevsk': 'Ижевск', 'irkutsk': 'Иркутск', 'vladivostok': 'Владивосток',
        'khabarovsk': 'Хабаровск',
    },
    'kk': {
        'astana': 'Астана', 'almaty': 'Алматы', 'shymkent': 'Шымкент', 'karaganda': 'Қарағанды',
        'atyrau': 'Атырау', 'aktau': 'Ақтау', 'aktobe': 'Ақтөбе', 'kostanay': 'Қостанай',
        'pavlodar': 'Павлодар', 'oskemen': 'Өскемен', 'oral': 'Орал', 'semey': 'Семей',
        'taraz': 'Тараз', 'petropavl': 'Петропавл', 'kokshetau': 'Көкшетау',
        'kyzylorda': 'Қызылорда', 'taldykorgan': 'Талдықорған', 'turkestan': 'Түркістан',
        'zhezkazgan': 'Жезқазған',
        'moscow': 'Мәскеу', 'saint-petersburg': 'Санкт-Петербург', 'novosibirsk': 'Новосибирск',
        'yekaterinburg': 'Екатеринбург', 'kazan': 'Қазан', 'nizhny-novgorod': 'Төменгі Новгород',
        'chelyabinsk': 'Челябинск', 'samara': 'Самара', 'omsk': 'Омбы',
        'rostov-on-don': 'Дондағы Ростов', 'ufa': 'Уфа', 'krasnoyarsk': 'Красноярск',
        'voronezh': 'Воронеж', 'perm': 'Пермь', 'volgograd': 'Волгоград',
        'krasnodar': 'Краснодар', 'saratov': 'Саратов', 'tyumen': 'Түмен',
        'tomsk': 'Томск', 'innopolis': 'Иннополис', 'kaliningrad': 'Калининград',
        'izhevsk': 'Ижевск', 'irkutsk': 'Иркутск', 'vladivostok': 'Владивосток',
        'khabarovsk': 'Хабаровск',
    },
}
MAX_VACANCIES_PAGE = 50
MAX_VACANCIES_LIMIT = 200
MAX_QUERY_LEN = 100


def api_country_param(country: str | None) -> str | None:
    """Return 'RU' only when country is Russia; omit (None) for KZ to stay compatible with older prod."""
    if not country:
        return None
    norm = normalize_country(country)
    return 'RU' if norm == 'ru' else None


def eligibility_values_for(country: str | None = None) -> tuple[str, ...]:
    norm = normalize_country(country)
    return ('ru', 'worldwide', 'ru_listed') if norm == 'ru' else ('kz', 'worldwide', 'kz_listed')


def validate_eligibility_for_country(eligibility: str | None, country: str | None = None) -> str | None:
    if eligibility is None or not str(eligibility).strip():
        return None
    clean = str(eligibility).strip().lower()
    allowed = eligibility_values_for(country)
    if clean not in allowed:
        norm_c = normalize_country(country).upper()
        raise ValueError(f'Eligibility "{eligibility}" is not valid for market {norm_c}. Use: {", ".join(allowed)}.')
    return clean


def normalize_city(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    cleaned = ' '.join(raw.strip().lower().replace('ё', 'е').split())
    return _CITY_ALIASES.get(cleaned, cleaned)


def city_label(slug: str | None, lang: str = 'en') -> str:
    if not slug:
        return ''
    key = slug.strip().lower()
    labels = CITY_LABELS.get(lang, CITY_LABELS['en'])
    return labels.get(key, slug.strip())


def source_name(source: str | None, *, url: str | None = None, country: str | None = None) -> str:
    if not source:
        return ''
    low = source.strip().lower()
    if low == 'hh':
        if url:
            host = (urlparse(str(url)).hostname or '').lower().removeprefix('www.')
            if host.endswith('hh.ru'):
                return 'hh.ru'
            if host.endswith('hh.kz'):
                return 'hh.kz'
        if country and str(country).strip().lower() == 'ru':
            return 'hh.ru'
        return 'hh.kz'
    return SOURCE_NAMES.get(low, source)


class ApiError(RuntimeError):
    """Raised when CareerFlow's API returns an error or cannot be reached."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        kind: str = 'http',
        base_url: str = '',
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.kind = kind
        self.base_url = base_url


def _extract_error_detail(response: httpx.Response) -> str | None:
    try:
        payload = response.json()
    except ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    detail = payload.get('detail')
    if isinstance(detail, str) and detail.strip():
        return detail.strip()
    if isinstance(detail, dict) and isinstance(detail.get('message'), str):
        return detail['message'].strip()
    return None


class CareerFlowClient:
    """Thin async client for CareerFlow's public and authenticated endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        token: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        cache_ttl: float = DEFAULT_CACHE_TTL,
        retries: int = 2,
        retry_delay: float = 1.5,
        transport: httpx.AsyncBaseTransport | None = None,
        on_busy: Callable[[], contextlib.AbstractContextManager[None]] | None = None,
        use_disk_cache: bool = False,
        disk_cache: DiskCache | None = None,
        disk_cache_ttl: float = DEFAULT_DISK_CACHE_TTL,
    ) -> None:
        resolved = (base_url or os.environ.get('CAREERFLOW_API_URL') or DEFAULT_API_URL).rstrip('/')
        self.base_url = resolved
        self.cache_ttl = cache_ttl
        self.retries = max(0, retries)
        self.retry_delay = max(0.0, retry_delay)
        self._on_busy = on_busy
        self._guest_token = secrets.token_hex(32)
        self._token: str | None = token.strip() if token and token.strip() else None
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}
        if disk_cache is not None:
            self._disk_cache: DiskCache | None = disk_cache
        elif use_disk_cache and transport is None and not disk_cache_disabled():
            self._disk_cache = DiskCache(ttl=disk_cache_ttl)
        else:
            self._disk_cache = None
        headers = {
            'User-Agent': f'careerflow-cli/{__version__}',
            'Accept': 'application/json',
            'X-Guest-Token': self._guest_token,
        }
        if self._token:
            headers['Authorization'] = f'Bearer {self._token}'
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            transport=transport,
            headers=headers,
        )

    @property
    def is_authenticated(self) -> bool:
        return bool(self._token)

    def set_token(self, token: str | None) -> None:
        clean = token.strip() if token and token.strip() else None
        self._token = clean
        if clean:
            self._client.headers['Authorization'] = f'Bearer {clean}'
        else:
            self._client.headers.pop('Authorization', None)
        self.clear_cache()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    def clear_cache(self) -> None:
        self._cache.clear()

    def _parse_json(self, response: httpx.Response, path: str) -> Any:
        try:
            return response.json()
        except ValueError as error:
            raise ApiError(
                f'Unexpected response from {self.base_url} ({path}). '
                'The server may be starting up or restarting; try again in a moment.',
                status_code=response.status_code,
                kind='invalid_response',
                base_url=self.base_url,
            ) from error

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        with self._on_busy() if self._on_busy is not None else contextlib.nullcontext():
            return await self._request_with_retries(method, path, **kwargs)

    async def _request_with_retries(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = await self._client.request(method, path, **kwargs)
            except httpx.TimeoutException as error:
                last_error = error
                if attempt < self.retries:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                    continue
                raise ApiError(
                    f'Timed out waiting for {self.base_url}. '
                    'The server may be waking up from a cold start; try again in 20-30 seconds.',
                    kind='cold_start_timeout',
                    base_url=self.base_url,
                ) from error
            except httpx.HTTPError as error:
                last_error = error
                if attempt < self.retries:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                    continue
                raise ApiError(
                    f'Cannot reach {self.base_url}. Check your internet connection or try again shortly.',
                    kind='unreachable',
                    base_url=self.base_url,
                ) from error

            if response.status_code in RETRY_STATUSES and attempt < self.retries:
                retry_after = response.headers.get('Retry-After')
                try:
                    wait = min(float(retry_after), 10.0) if retry_after else self.retry_delay * (attempt + 1)
                except ValueError:
                    wait = self.retry_delay * (attempt + 1)
                await asyncio.sleep(wait)
                continue

            if response.status_code == 429:
                raise ApiError(
                    f'Rate limit reached on {path}. Try again in a minute.',
                    status_code=429,
                    kind='rate_limit',
                    base_url=self.base_url,
                )
            if response.status_code == 401:
                raise ApiError(
                    'Authentication required or token expired. Run `careerflow login`.',
                    status_code=401,
                    kind='auth',
                    base_url=self.base_url,
                )
            if response.status_code in {502, 503, 504}:
                raise ApiError(
                    f'{self.base_url} is starting up or temporarily unavailable (HTTP {response.status_code}). '
                    'Wait 20-30 seconds and try again.',
                    status_code=response.status_code,
                    kind='cold_start_http',
                    base_url=self.base_url,
                )
            if response.status_code >= 400:
                detail = _extract_error_detail(response)
                msg = detail or f'API {path} returned HTTP {response.status_code}'
                raise ApiError(msg, status_code=response.status_code, kind='http', base_url=self.base_url)
            return response

        raise ApiError(
            f'Cannot reach {self.base_url}: {type(last_error).__name__ if last_error else "unknown"}',
            kind='unreachable',
            base_url=self.base_url,
        )

    async def _get(self, path: str, params: dict[str, Any] | None = None, *, fresh: bool = False) -> Any:
        clean = {k: str(v) for k, v in (params or {}).items() if v is not None and v != ''}
        key = (path, tuple(sorted(clean.items())))
        now = time.monotonic()
        if not fresh and key in self._cache:
            expires_at, cached = self._cache[key]
            if expires_at > now:
                return cached
        can_disk = self._disk_cache is not None and is_public_cacheable_path(path)
        if not fresh and can_disk and self._disk_cache is not None:
            hit, disk_data = self._disk_cache.get(self.base_url, 'GET', path, clean)
            if hit:
                self._cache[key] = (now + self.cache_ttl, disk_data)
                return disk_data
        response = await self._request('GET', path, params=clean)
        data = self._parse_json(response, path)
        self._cache[key] = (now + self.cache_ttl, data)
        if can_disk and self._disk_cache is not None:
            self._disk_cache.set(self.base_url, 'GET', path, clean, data)
        return data

    # --- Public market endpoints ---

    async def market_history(
        self,
        *,
        profession: str | None = None,
        days: int = 30,
        place: str | None = None,
        level: str | None = None,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/history',
            {
                'profession': profession,
                'days': days,
                'place': place,
                'level': level,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_juniors(
        self,
        *,
        experience: str | None = None,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/juniors',
            {'experience': experience, 'country': api_country_param(country)},
            fresh=fresh,
        )

    async def market_salaries(
        self,
        profession: str,
        *,
        place: str | None = None,
        level: str | None = None,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/salaries',
            {
                'profession': profession,
                'place': place,
                'level': level,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_skills_history(
        self,
        *,
        profession: str | None = None,
        days: int = 30,
        skills: str | None = None,
        limit: int = 10,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/skills/history',
            {
                'profession': profession,
                'days': days,
                'skills': skills,
                'limit': limit,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_vacancies(
        self,
        *,
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        published_after: str | None = None,
        q: str | None = None,
        has_salary: bool | None = None,
        source: str | None = None,
        country: str | None = None,
        offset: int = 0,
        limit: int = 20,
        fresh: bool = False,
    ) -> dict[str, Any]:
        clean_q = q.strip()[:MAX_QUERY_LEN] if q and q.strip() else None
        clean_src = source.strip().lower() if source and source.strip() else None
        clean_city = normalize_city(city)
        clean_fmt = work_format.strip().lower() if work_format and work_format.strip() else None
        clean_elig = eligibility.strip().lower() if eligibility and eligibility.strip() else None
        return await self._get(
            '/market/vacancies',
            {
                'profession': profession,
                'place': place,
                'level': level,
                'city': clean_city,
                'work_format': clean_fmt,
                'eligibility': clean_elig,
                'published_after': published_after,
                'q': clean_q,
                'has_salary': 'true' if has_salary else None,
                'source': clean_src,
                'country': api_country_param(country),
                'offset': offset,
                'limit': max(1, min(limit, MAX_VACANCIES_PAGE)),
            },
            fresh=fresh,
        )

    async def _market_vacancies_single(
        self,
        *,
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        published_after: str | None = None,
        q: str | None = None,
        has_salary: bool | None = None,
        source: str | None = None,
        country: str | None = None,
        limit: int = 20,
        fresh: bool = False,
    ) -> dict[str, Any]:
        target = max(1, min(limit, MAX_VACANCIES_LIMIT))
        items: list[dict[str, Any]] = []
        cities: list[dict[str, Any]] = []
        offset = 0
        total = 0
        while len(items) < target:
            page_size = min(MAX_VACANCIES_PAGE, target - len(items))
            data = await self.market_vacancies(
                profession=profession,
                place=place,
                level=level,
                city=city,
                work_format=work_format,
                eligibility=eligibility,
                published_after=published_after,
                q=q,
                has_salary=has_salary,
                source=source,
                country=country,
                offset=offset,
                limit=page_size,
                fresh=fresh,
            )
            total = int(data.get('total', total))
            if not cities and isinstance(data.get('cities'), list):
                cities = list(data['cities'])
            page_items = list(data.get('items') or [])
            items.extend(page_items)
            if len(page_items) < page_size or len(items) >= total:
                break
            offset += len(page_items)
        out: dict[str, Any] = {'total': total, 'offset': 0, 'items': items[:target]}
        if cities:
            out['cities'] = cities
        return out

    async def market_vacancies_all(
        self,
        *,
        profession: str | Sequence[str] | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        published_after: str | None = None,
        q: str | None = None,
        has_salary: bool | None = None,
        source: str | None = None,
        country: str | None = None,
        limit: int = 20,
        fresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch up to MAX_VACANCIES_LIMIT (200) vacancies using 50-item pages, merging multiple professions."""
        target = max(1, min(limit, MAX_VACANCIES_LIMIT))
        if isinstance(profession, str):
            profs = [profession] if profession.strip() else []
        elif profession is not None:
            profs = list(dict.fromkeys(str(p).strip() for p in profession if str(p).strip()))
        else:
            profs = []

        if len(profs) <= 1:
            return await self._market_vacancies_single(
                profession=profs[0] if profs else None,
                place=place,
                level=level,
                city=city,
                work_format=work_format,
                eligibility=eligibility,
                published_after=published_after,
                q=q,
                has_salary=has_salary,
                source=source,
                country=country,
                limit=target,
                fresh=fresh,
            )

        results = await asyncio.gather(
            *(
                self._market_vacancies_single(
                    profession=prof,
                    place=place,
                    level=level,
                    city=city,
                    work_format=work_format,
                    eligibility=eligibility,
                    published_after=published_after,
                    q=q,
                    has_salary=has_salary,
                    source=source,
                    country=country,
                    limit=target,
                    fresh=fresh,
                )
                for prof in profs
            )
        )
        seen: set[str] = set()
        merged: list[dict[str, Any]] = []
        dups = 0
        total_sum = 0
        for res in results:
            total_sum += int(res.get('total', 0))
            for item in res.get('items') or []:
                src = str(item.get('source') or '').strip().lower()
                sid = str(item.get('source_id') or '').strip()
                key = f'{src}:{sid}' if (src and sid) else str(item.get('url') or item.get('title') or '').strip()
                if key and key in seen:
                    dups += 1
                    continue
                if key:
                    seen.add(key)
                merged.append(item)
        merged.sort(key=lambda item: str(item.get('published_at') or ''), reverse=True)
        total = max(len(merged), total_sum - dups)
        return {'total': total, 'offset': 0, 'items': merged[:target]}

    async def recommend(self, skills: list[str], *, lang: str = 'en') -> dict[str, Any]:
        clean = [skill.strip() for skill in skills if skill.strip()]
        response = await self._request('POST', '/recommend', json={'skills': clean, 'lang': lang})
        return self._parse_json(response, '/recommend')

    async def filter_courses(
        self,
        skills_gaps: list[str],
        *,
        lang: str = 'en',
        filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = await self._request(
            'POST',
            '/courses/filter',
            json={'skills_gaps': skills_gaps, 'lang': lang, 'filters': filters or {}},
        )
        return self._parse_json(response, '/courses/filter')

    # --- CLI auth & account ---

    async def cli_auth_start(self, device_name: str | None = None) -> dict[str, Any]:
        payload = {'device_name': device_name} if device_name else {}
        response = await self._request('POST', '/cli/auth/start', json=payload)
        return self._parse_json(response, '/cli/auth/start')

    async def cli_auth_poll(self, device_code: str) -> dict[str, Any]:
        response = await self._request('POST', '/cli/auth/poll', json={'device_code': device_code})
        return self._parse_json(response, '/cli/auth/poll')

    async def cli_auth_logout(self) -> dict[str, Any]:
        response = await self._request('POST', '/cli/auth/logout')
        return self._parse_json(response, '/cli/auth/logout')

    async def cli_auth_tokens(self) -> dict[str, Any]:
        return await self._get('/cli/auth/tokens', fresh=True)

    async def account(self) -> dict[str, Any]:
        return await self._get('/account', fresh=True)

    # --- Applications tracker ---

    async def list_applications(self, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/applications', fresh=fresh)

    async def import_application(self, url: str) -> dict[str, Any]:
        response = await self._request('POST', '/applications/import', json={'url': url})
        return self._parse_json(response, '/applications/import')

    async def add_application(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        response = await self._request('POST', '/applications', json=payload)
        self.clear_cache()
        return self._parse_json(response, '/applications'), response.status_code == 201

    async def update_application(self, application_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        path = f'/applications/{application_id}'
        response = await self._request('PATCH', path, json=changes)
        self.clear_cache()
        return self._parse_json(response, path)

    async def delete_application(self, application_id: str) -> dict[str, Any]:
        path = f'/applications/{application_id}'
        response = await self._request('DELETE', path)
        self.clear_cache()
        return self._parse_json(response, path)

    # --- Recommendation history & roadmap progress ---

    async def recommendation_history(self, *, limit: int = 12, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/recommendation/history', {'limit': limit}, fresh=fresh)

    async def recommendation_state(self, session_id: str, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get(f'/recommendation/{session_id}/state', fresh=fresh)

    async def save_roadmap_progress(self, session_id: str, progress: dict[str, Any]) -> dict[str, Any]:
        path = f'/recommendation/{session_id}/progress'
        response = await self._request('PUT', path, json=progress)
        self.clear_cache()
        return self._parse_json(response, path)

    async def learning_path(self, profession: str, skills: list[str], *, lang: str = 'en') -> dict[str, Any]:
        """The profession's missing skills as one ordered path: hours and vacancies each step opens."""
        response = await self._request('POST', '/recommendation/learning-path',
                                       json={'profession': profession, 'skills': skills, 'lang': lang})
        return self._parse_json(response, '/recommendation/learning-path')

    async def progress_impact(self, profession: str, skills: list[str], done_skills: list[str]) -> dict[str, Any]:
        """How many vacancies the user could apply to before and after the marked steps."""
        response = await self._request('POST', '/recommendation/progress-impact',
                                       json={'profession': profession, 'skills': skills, 'done_skills': done_skills})
        return self._parse_json(response, '/recommendation/progress-impact')

    # --- AI assistant (uses caller-supplied key from environment, never persisted) ---

    async def chat_stream(
        self,
        session_id: str,
        message: str,
        *,
        provider: str,
        api_key: str,
        history: list[dict[str, str]] | None = None,
        lang: str = 'en',
        deep: bool = False,
    ) -> str:
        response = await self._request(
            'POST',
            '/chat/stream',
            json={
                'session_id': session_id,
                'history': history or [],
                'message': message,
                'deep': deep,
                'lang': lang,
            },
            headers={
                'X-LLM-Provider': provider,
                'X-LLM-API-Key': api_key,
                'Accept': 'text/event-stream',
            },
        )
        content_type = response.headers.get('content-type', '')
        if 'application/json' in content_type:
            data = self._parse_json(response, '/chat/stream')
            return str(data.get('response') or '')
        parts: list[str] = []
        for raw_line in response.text.splitlines():
            line = raw_line.strip()
            if not line.startswith('data:'):
                continue
            payload = line[5:].strip()
            if not payload or payload == '[DONE]':
                continue
            try:
                chunk = json.loads(payload)
            except ValueError:
                parts.append(payload)
                continue
            if isinstance(chunk, dict):
                kind = chunk.get('type')
                if kind == 'error':
                    raise ApiError(str(chunk.get('content') or 'AI request failed.'))
                if kind == 'text' and chunk.get('content'):
                    parts.append(str(chunk['content']))
            elif isinstance(chunk, str):
                parts.append(chunk)
        return ''.join(parts).strip()

    # --- Telegram account link ---

    async def telegram_link_status(self, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/telegram/link', fresh=fresh)

    async def telegram_link_start(self) -> dict[str, Any]:
        response = await self._request('POST', '/telegram/link')
        return self._parse_json(response, '/telegram/link')

    async def telegram_link_delete(self) -> None:
        await self._request('DELETE', '/telegram/link')
        self.clear_cache()
