"""HTTP client for CareerFlow's public and personal JSON API (careerflow.live by default).

Handles Render cold starts with a generous timeout and automatic retries on transient
network / 5xx / 429 responses, while caching read-only GETs in memory for 5 minutes.
When authenticated with a `cf_cli_...` token, sends `Authorization: Bearer ...` without
ever logging or echoing credentials in error messages.
"""
from __future__ import annotations

import asyncio
import contextlib
import difflib
import json
import os
import secrets
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Self
from urllib.parse import quote, urlencode, urlparse

from careerflow_cli import __version__
from careerflow_cli.config import normalize_country
from careerflow_cli.errors import LocalError
from careerflow_cli.http_cache import (
    DEFAULT_DISK_CACHE_TTL,
    DiskCache,
    disk_cache_disabled,
    is_public_cacheable_path,
)

if TYPE_CHECKING:
    import httpx

DEFAULT_API_URL = 'https://careerflow.live'
DEFAULT_CACHE_TTL = 300.0
DEFAULT_TIMEOUT = 35.0
SLOW_AFTER = 5.0  # seconds; by then a person wonders whether anything is happening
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
BREAKDOWN_DIMENSIONS = ('level', 'experience', 'work_format', 'eligibility', 'city', 'source')
KZ_CITIES = (
    'astana', 'almaty', 'shymkent', 'karaganda', 'atyrau', 'aktau', 'aktobe',
    'kostanay', 'pavlodar', 'oskemen', 'oral', 'semey', 'taraz', 'petropavl',
    'kokshetau', 'kyzylorda', 'taldykorgan', 'turkestan', 'zhezkazgan', 'ekibastuz', 'temirtau', 'konaev',
    'rudny', 'zhanaozen', 'balkhash', 'satpayev', 'stepnogorsk', 'ridder',
)
RU_CITIES = (
    'moscow', 'saint-petersburg', 'novosibirsk', 'yekaterinburg', 'kazan',
    'nizhny-novgorod', 'chelyabinsk', 'samara', 'omsk', 'rostov-on-don',
    'ufa', 'krasnoyarsk', 'voronezh', 'perm', 'volgograd', 'krasnodar',
    'saratov', 'tyumen', 'tomsk', 'innopolis', 'kaliningrad', 'izhevsk',
    'irkutsk', 'vladivostok', 'khabarovsk',
    'yaroslavl', 'tula', 'ryazan', 'penza', 'ulyanovsk', 'barnaul', 'taganrog',
    'belgorod', 'kaluga', 'tver', 'ivanovo', 'zelenograd', 'orenburg', 'lipetsk',
    'tolyatti', 'naberezhnye-chelny', 'cheboksary', 'kemerovo', 'sochi', 'stavropol', 'astrakhan',
    'vladimir', 'smolensk', 'kirov', 'obninsk',
)
ALL_KNOWN_CITIES = (*KZ_CITIES, *RU_CITIES)
_CITY_ALIASES: dict[str, str] = {
    'astana': 'astana', 'астана': 'astana', 'nur-sultan': 'astana', 'nursultan': 'astana', 'нур-султан': 'astana',
    'almaty': 'almaty', 'алматы': 'almaty', 'alma-ata': 'almaty', 'алма-ата': 'almaty', 'alma ata': 'almaty', 'алма ата': 'almaty',
    'shymkent': 'shymkent', 'шымкент': 'shymkent', 'чимкент': 'shymkent', 'chimkent': 'shymkent',
    'karaganda': 'karaganda', 'karagandy': 'karaganda', 'караганда': 'karaganda', 'қарағанды': 'karaganda',
    'atyrau': 'atyrau', 'атырау': 'atyrau',
    'aktau': 'aktau', 'актау': 'aktau', 'ақтау': 'aktau', 'aqtau': 'aktau',
    'aktobe': 'aktobe', 'актобе': 'aktobe', 'ақтөбе': 'aktobe', 'aqtobe': 'aktobe',
    'kostanay': 'kostanay', 'костанай': 'kostanay', 'қостанай': 'kostanay', 'qostanay': 'kostanay',
    'pavlodar': 'pavlodar', 'павлодар': 'pavlodar',
    'oskemen': 'oskemen', 'ust-kamenogorsk': 'oskemen', 'усть-каменогорск': 'oskemen', 'өскемен': 'oskemen',
    'oral': 'oral', 'uralsk': 'oral', 'уральск': 'oral', 'орал': 'oral',
    'semey': 'semey', 'семей': 'semey', 'семипалатинск': 'semey',
    'taraz': 'taraz', 'тараз': 'taraz',
    'petropavl': 'petropavl', 'petropavlovsk': 'petropavl', 'петропавловск': 'petropavl', 'петропавл': 'petropavl',
    'kokshetau': 'kokshetau', 'кокшетау': 'kokshetau', 'көкшетау': 'kokshetau',
    'kyzylorda': 'kyzylorda', 'кызылорда': 'kyzylorda', 'қызылорда': 'kyzylorda',
    'taldykorgan': 'taldykorgan', 'талдыкорган': 'taldykorgan', 'талдықорған': 'taldykorgan',
    'turkestan': 'turkestan', 'turkistan': 'turkestan', 'туркестан': 'turkestan', 'түркістан': 'turkestan',
    'zhezkazgan': 'zhezkazgan', 'жезказган': 'zhezkazgan', 'жезқазған': 'zhezkazgan',
    'ekibastuz': 'ekibastuz', 'экибастуз': 'ekibastuz', 'екібастұз': 'ekibastuz',
    'temirtau': 'temirtau', 'темиртау': 'temirtau', 'теміртау': 'temirtau',
    'konaev': 'konaev', 'конаев': 'konaev', 'қонаев': 'konaev',
    'kapchagay': 'konaev', 'капчагай': 'konaev', 'капшагай': 'konaev', 'қапшағай': 'konaev',
    'rudny': 'rudny', 'rudnyi': 'rudny', 'рудный': 'rudny',
    'zhanaozen': 'zhanaozen', 'janaozen': 'zhanaozen', 'жанаозен': 'zhanaozen', 'жаңаөзен': 'zhanaozen',
    'balkhash': 'balkhash', 'balqash': 'balkhash', 'балхаш': 'balkhash', 'балқаш': 'balkhash',
    'satpayev': 'satpayev', 'satpaev': 'satpayev', 'сатпаев': 'satpayev', 'сәтбаев': 'satpayev',
    'stepnogorsk': 'stepnogorsk', 'степногорск': 'stepnogorsk',
    'ridder': 'ridder', 'риддер': 'ridder',
    # Russia
    'moscow': 'moscow', 'москва': 'moscow', 'мск': 'moscow', 'moskva': 'moscow', 'msk': 'moscow', 'мәскеу': 'moscow',
    'saint-petersburg': 'saint-petersburg', 'saint petersburg': 'saint-petersburg', 'st petersburg': 'saint-petersburg',
    'st. petersburg': 'saint-petersburg', 'петербург': 'saint-petersburg',
    'spb': 'saint-petersburg', 'спб': 'saint-petersburg', 'питер': 'saint-petersburg', 'piter': 'saint-petersburg', 'peterburg': 'saint-petersburg',
    'sankt-peterburg': 'saint-petersburg', 'sankt peterburg': 'saint-petersburg',
    'санкт-петербург': 'saint-petersburg', 'санкт петербург': 'saint-petersburg',
    'novosibirsk': 'novosibirsk', 'новосибирск': 'novosibirsk', 'нск': 'novosibirsk', 'nsk': 'novosibirsk',
    'yekaterinburg': 'yekaterinburg', 'ekaterinburg': 'yekaterinburg', 'екатеринбург': 'yekaterinburg', 'екб': 'yekaterinburg', 'ekb': 'yekaterinburg',
    'kazan': 'kazan', 'казань': 'kazan', 'қазан': 'kazan',
    'nizhny-novgorod': 'nizhny-novgorod', 'nizhny novgorod': 'nizhny-novgorod', 'nizhniy novgorod': 'nizhny-novgorod',
    'нижний новгород': 'nizhny-novgorod', 'төменгі новгород': 'nizhny-novgorod', 'нн': 'nizhny-novgorod',
    'chelyabinsk': 'chelyabinsk', 'челябинск': 'chelyabinsk',
    'samara': 'samara', 'самара': 'samara',
    'omsk': 'omsk', 'омск': 'omsk', 'омбы': 'omsk',
    'rostov-on-don': 'rostov-on-don', 'rostov on don': 'rostov-on-don', 'rostov': 'rostov-on-don', 'rostov-na-donu': 'rostov-on-don',
    'ростов-на-дону': 'rostov-on-don', 'ростов на дону': 'rostov-on-don', 'ростов': 'rostov-on-don', 'дондағы ростов': 'rostov-on-don',
    'ufa': 'ufa', 'уфа': 'ufa',
    'krasnoyarsk': 'krasnoyarsk', 'красноярск': 'krasnoyarsk',
    'voronezh': 'voronezh', 'воронеж': 'voronezh',
    'perm': 'perm', 'пермь': 'perm',
    'volgograd': 'volgograd', 'волгоград': 'volgograd',
    'krasnodar': 'krasnodar', 'краснодар': 'krasnodar',
    'saratov': 'saratov', 'саратов': 'saratov',
    'tyumen': 'tyumen', 'тюмень': 'tyumen', 'tumen': 'tyumen', 'түмен': 'tyumen',
    'tomsk': 'tomsk', 'томск': 'tomsk',
    'innopolis': 'innopolis', 'иннополис': 'innopolis',
    'kaliningrad': 'kaliningrad', 'калининград': 'kaliningrad',
    'izhevsk': 'izhevsk', 'ижевск': 'izhevsk',
    'irkutsk': 'irkutsk', 'иркутск': 'irkutsk',
    'vladivostok': 'vladivostok', 'владивосток': 'vladivostok',
    'khabarovsk': 'khabarovsk', 'хабаровск': 'khabarovsk',
    'yaroslavl': 'yaroslavl', 'ярославль': 'yaroslavl',
    'tula': 'tula', 'тула': 'tula',
    'ryazan': 'ryazan', 'рязань': 'ryazan',
    'penza': 'penza', 'пенза': 'penza',
    'ulyanovsk': 'ulyanovsk', 'ульяновск': 'ulyanovsk',
    'barnaul': 'barnaul', 'барнаул': 'barnaul',
    'taganrog': 'taganrog', 'таганрог': 'taganrog',
    'belgorod': 'belgorod', 'белгород': 'belgorod',
    'kaluga': 'kaluga', 'калуга': 'kaluga',
    'tver': 'tver', 'тверь': 'tver',
    'ivanovo': 'ivanovo', 'иваново': 'ivanovo',
    'zelenograd': 'zelenograd', 'зеленоград': 'zelenograd',
    'orenburg': 'orenburg', 'оренбург': 'orenburg',
    'lipetsk': 'lipetsk', 'липецк': 'lipetsk',
    'tolyatti': 'tolyatti', 'togliatti': 'tolyatti', 'тольятти': 'tolyatti',
    'naberezhnye chelny': 'naberezhnye-chelny', 'набережные челны': 'naberezhnye-chelny',
    'cheboksary': 'cheboksary', 'чебоксары': 'cheboksary',
    'kemerovo': 'kemerovo', 'кемерово': 'kemerovo',
    'sochi': 'sochi', 'сочи': 'sochi',
    'stavropol': 'stavropol', 'ставрополь': 'stavropol',
    'astrakhan': 'astrakhan', 'астрахань': 'astrakhan',
    'vladimir': 'vladimir', 'владимир': 'vladimir',
    'smolensk': 'smolensk', 'смоленск': 'smolensk',
    'kirov': 'kirov', 'киров': 'kirov',
    'obninsk': 'obninsk', 'обнинск': 'obninsk',
}


def city_country(raw: str | None) -> str | None:
    """Return 'KZ' or 'RU' when `raw` is a known Kazakhstani or Russian city slug/alias, else None."""
    slug = normalize_city(raw)
    if not slug:
        return None
    if slug in KZ_CITIES:
        return 'KZ'
    if slug in RU_CITIES:
        return 'RU'
    return None
CITY_LABELS: dict[str, dict[str, str]] = {
    'en': {
        'astana': 'Astana', 'almaty': 'Almaty', 'shymkent': 'Shymkent', 'karaganda': 'Karaganda',
        'atyrau': 'Atyrau', 'aktau': 'Aktau', 'aktobe': 'Aktobe', 'kostanay': 'Kostanay',
        'pavlodar': 'Pavlodar', 'oskemen': 'Oskemen', 'oral': 'Oral', 'semey': 'Semey',
        'taraz': 'Taraz', 'petropavl': 'Petropavl', 'kokshetau': 'Kokshetau',
        'kyzylorda': 'Kyzylorda', 'taldykorgan': 'Taldykorgan', 'turkestan': 'Turkestan',
        'zhezkazgan': 'Zhezkazgan', 'ekibastuz': 'Ekibastuz', 'temirtau': 'Temirtau', 'konaev': 'Konaev',
        'rudny': 'Rudny', 'zhanaozen': 'Zhanaozen', 'balkhash': 'Balkhash', 'satpayev': 'Satpayev',
        'stepnogorsk': 'Stepnogorsk', 'ridder': 'Ridder',
        'moscow': 'Moscow', 'saint-petersburg': 'Saint Petersburg', 'novosibirsk': 'Novosibirsk',
        'yekaterinburg': 'Yekaterinburg', 'kazan': 'Kazan', 'nizhny-novgorod': 'Nizhny Novgorod',
        'chelyabinsk': 'Chelyabinsk', 'samara': 'Samara', 'omsk': 'Omsk',
        'rostov-on-don': 'Rostov-on-Don', 'ufa': 'Ufa', 'krasnoyarsk': 'Krasnoyarsk',
        'voronezh': 'Voronezh', 'perm': 'Perm', 'volgograd': 'Volgograd',
        'krasnodar': 'Krasnodar', 'saratov': 'Saratov', 'tyumen': 'Tyumen',
        'tomsk': 'Tomsk', 'innopolis': 'Innopolis', 'kaliningrad': 'Kaliningrad',
        'izhevsk': 'Izhevsk', 'irkutsk': 'Irkutsk', 'vladivostok': 'Vladivostok',
        'khabarovsk': 'Khabarovsk',
        'yaroslavl': 'Yaroslavl', 'tula': 'Tula', 'ryazan': 'Ryazan', 'penza': 'Penza', 'ulyanovsk': 'Ulyanovsk',
        'barnaul': 'Barnaul', 'taganrog': 'Taganrog', 'belgorod': 'Belgorod', 'kaluga': 'Kaluga', 'tver': 'Tver',
        'ivanovo': 'Ivanovo', 'zelenograd': 'Zelenograd', 'orenburg': 'Orenburg', 'lipetsk': 'Lipetsk',
        'tolyatti': 'Tolyatti', 'naberezhnye-chelny': 'Naberezhnye Chelny', 'cheboksary': 'Cheboksary',
        'kemerovo': 'Kemerovo', 'sochi': 'Sochi', 'stavropol': 'Stavropol', 'astrakhan': 'Astrakhan',
        'vladimir': 'Vladimir', 'smolensk': 'Smolensk', 'kirov': 'Kirov', 'obninsk': 'Obninsk',
    },
    'ru': {
        'astana': 'Астана', 'almaty': 'Алматы', 'shymkent': 'Шымкент', 'karaganda': 'Караганда',
        'atyrau': 'Атырау', 'aktau': 'Актау', 'aktobe': 'Актобе', 'kostanay': 'Костанай',
        'pavlodar': 'Павлодар', 'oskemen': 'Усть-Каменогорск', 'oral': 'Уральск', 'semey': 'Семей',
        'taraz': 'Тараз', 'petropavl': 'Петропавловск', 'kokshetau': 'Кокшетау',
        'kyzylorda': 'Кызылорда', 'taldykorgan': 'Талдыкорган', 'turkestan': 'Туркестан',
        'zhezkazgan': 'Жезказган', 'ekibastuz': 'Экибастуз', 'temirtau': 'Темиртау', 'konaev': 'Конаев',
        'rudny': 'Рудный', 'zhanaozen': 'Жанаозен', 'balkhash': 'Балхаш', 'satpayev': 'Сатпаев',
        'stepnogorsk': 'Степногорск', 'ridder': 'Риддер',
        'moscow': 'Москва', 'saint-petersburg': 'Санкт-Петербург', 'novosibirsk': 'Новосибирск',
        'yekaterinburg': 'Екатеринбург', 'kazan': 'Казань', 'nizhny-novgorod': 'Нижний Новгород',
        'chelyabinsk': 'Челябинск', 'samara': 'Самара', 'omsk': 'Омск',
        'rostov-on-don': 'Ростов-на-Дону', 'ufa': 'Уфа', 'krasnoyarsk': 'Красноярск',
        'voronezh': 'Воронеж', 'perm': 'Пермь', 'volgograd': 'Волгоград',
        'krasnodar': 'Краснодар', 'saratov': 'Саратов', 'tyumen': 'Тюмень',
        'tomsk': 'Томск', 'innopolis': 'Иннополис', 'kaliningrad': 'Калининград',
        'izhevsk': 'Ижевск', 'irkutsk': 'Иркутск', 'vladivostok': 'Владивосток',
        'khabarovsk': 'Хабаровск',
        'yaroslavl': 'Ярославль', 'tula': 'Тула', 'ryazan': 'Рязань', 'penza': 'Пенза', 'ulyanovsk': 'Ульяновск',
        'barnaul': 'Барнаул', 'taganrog': 'Таганрог', 'belgorod': 'Белгород', 'kaluga': 'Калуга', 'tver': 'Тверь',
        'ivanovo': 'Иваново', 'zelenograd': 'Зеленоград', 'orenburg': 'Оренбург', 'lipetsk': 'Липецк',
        'tolyatti': 'Тольятти', 'naberezhnye-chelny': 'Набережные Челны', 'cheboksary': 'Чебоксары',
        'kemerovo': 'Кемерово', 'sochi': 'Сочи', 'stavropol': 'Ставрополь', 'astrakhan': 'Астрахань',
        'vladimir': 'Владимир', 'smolensk': 'Смоленск', 'kirov': 'Киров', 'obninsk': 'Обнинск',
    },
    'kk': {
        'astana': 'Астана', 'almaty': 'Алматы', 'shymkent': 'Шымкент', 'karaganda': 'Қарағанды',
        'atyrau': 'Атырау', 'aktau': 'Ақтау', 'aktobe': 'Ақтөбе', 'kostanay': 'Қостанай',
        'pavlodar': 'Павлодар', 'oskemen': 'Өскемен', 'oral': 'Орал', 'semey': 'Семей',
        'taraz': 'Тараз', 'petropavl': 'Петропавл', 'kokshetau': 'Көкшетау',
        'kyzylorda': 'Қызылорда', 'taldykorgan': 'Талдықорған', 'turkestan': 'Түркістан',
        'zhezkazgan': 'Жезқазған', 'ekibastuz': 'Екібастұз', 'temirtau': 'Теміртау', 'konaev': 'Қонаев',
        'rudny': 'Рудный', 'zhanaozen': 'Жаңаөзен', 'balkhash': 'Балқаш', 'satpayev': 'Сәтбаев',
        'stepnogorsk': 'Степногорск', 'ridder': 'Риддер',
        'moscow': 'Мәскеу', 'saint-petersburg': 'Санкт-Петербург', 'novosibirsk': 'Новосибирск',
        'yekaterinburg': 'Екатеринбург', 'kazan': 'Қазан', 'nizhny-novgorod': 'Төменгі Новгород',
        'chelyabinsk': 'Челябинск', 'samara': 'Самара', 'omsk': 'Омбы',
        'rostov-on-don': 'Дондағы Ростов', 'ufa': 'Уфа', 'krasnoyarsk': 'Красноярск',
        'voronezh': 'Воронеж', 'perm': 'Пермь', 'volgograd': 'Волгоград',
        'krasnodar': 'Краснодар', 'saratov': 'Саратов', 'tyumen': 'Түмен',
        'tomsk': 'Томск', 'innopolis': 'Иннополис', 'kaliningrad': 'Калининград',
        'izhevsk': 'Ижевск', 'irkutsk': 'Иркутск', 'vladivostok': 'Владивосток',
        'khabarovsk': 'Хабаровск',
        'yaroslavl': 'Ярославль', 'tula': 'Тула', 'ryazan': 'Рязань', 'penza': 'Пенза', 'ulyanovsk': 'Ульяновск',
        'barnaul': 'Барнаул', 'taganrog': 'Таганрог', 'belgorod': 'Белгород', 'kaluga': 'Калуга', 'tver': 'Тверь',
        'ivanovo': 'Иваново', 'zelenograd': 'Зеленоград', 'orenburg': 'Оренбург', 'lipetsk': 'Липецк',
        'tolyatti': 'Тольятти', 'naberezhnye-chelny': 'Набережные Челны', 'cheboksary': 'Чебоксары',
        'kemerovo': 'Кемерово', 'sochi': 'Сочи', 'stavropol': 'Ставрополь', 'astrakhan': 'Астрахань',
        'vladimir': 'Владимир', 'smolensk': 'Смоленск', 'kirov': 'Киров', 'obninsk': 'Обнинск',
    },
}
MAX_VACANCIES_PAGE = 50
MAX_VACANCIES_LIMIT = 200
# How far a list is read when postings are left out here (already seen, applied to): 1000 postings.
MAX_FILTERED_PAGES = 20
# What the server accepts in `exclude`; a longer list is refused with 422.
MAX_EXCLUDE_LEN = 200
MAX_EXCLUDE_TERMS = 10
MAX_QUERY_LEN = 100
MAX_MATCH_MISSING_MAX = 3
MATCH_BUCKETS = ('all', 'exact', 'one', 'almost', 'matched')
MATCH_SORTS = ('newest', 'salary', 'fit')


def merge_match_counts(counts_list: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Sum server `counts` dicts across multiple profession match responses."""
    totals = {'all': 0, 'exact': 0, 'one': 0, 'almost': 0, 'matched': 0}
    for counts in counts_list:
        if not isinstance(counts, dict):
            continue
        for key in totals:
            totals[key] += int(counts.get(key) or 0)
    return totals


def merge_top_missing(
    lists: Sequence[Sequence[dict[str, Any]]],
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Aggregate server `top_missing` entries across multiple professions."""
    agg: dict[str, dict[str, Any]] = {}
    for entries in lists:
        for entry in entries or ():
            if not isinstance(entry, dict):
                continue
            raw_skill = str(entry.get('skill') or '').strip()
            if not raw_skill:
                continue
            key = raw_skill.lower()
            row = agg.get(key)
            if row is None:
                row = {'skill': raw_skill, 'count': 0, 'only_missing': 0}
                agg[key] = row
            row['count'] += int(entry.get('count') or 0)
            row['only_missing'] += int(entry.get('only_missing') or 0)
            if entry.get('one_of_two') is not None:
                row['one_of_two'] = int(row.get('one_of_two', 0)) + int(entry['one_of_two'])
    ranked = sorted(agg.values(), key=lambda r: (-r['count'], -r['only_missing'], r['skill'].lower()))
    return ranked[:limit] if limit is not None else ranked


CURRENCY_TO_KZT = {'KZT': 1.0, 'USD': 500.0, 'EUR': 540.0, 'RUB': 5.0}


def salary_sort_key(item: dict[str, Any]) -> float:
    """Rough monthly KZT-equivalent ordering weight so KZT, USD, EUR, and RUB postings sort sensibly."""
    lo = item.get('salary_min') or 0
    hi = item.get('salary_max') or 0
    mid = (lo + hi) / 2 if (lo and hi) else (lo or hi)
    if not mid:
        return -1.0
    period = str(item.get('salary_period') or '').lower()
    if period in {'annual', 'year', 'yearly'}:
        mid /= 12.0
    elif period in {'hour', 'hourly'}:
        mid *= 160.0
    currency = str(item.get('salary_currency') or '').upper()
    return float(mid) * CURRENCY_TO_KZT.get(currency, 1.0)


def _newest_key(item: dict[str, Any]) -> str:
    return str(item.get('published_at') or '')


def _match_item_fit_key(item: dict[str, Any]) -> tuple[int, float, int, int]:
    matched = item.get('matched_skills')
    missing = item.get('missing_skills')
    if isinstance(matched, list) and isinstance(missing, list):
        m_cnt = len(matched)
        miss_cnt = len(missing)
        total = m_cnt + miss_cnt
        ratio = m_cnt / total if total > 0 else -1.0
        return (1 if total > 0 else 0, ratio, -miss_cnt, m_cnt)
    return (0, -1.0, 0, 0)


_CONTROLS = {code: None for code in (*range(32), *range(127, 160)) if chr(code) not in '\t\n'}


def without_controls(value: Any) -> Any:
    """A parsed answer without control characters: vacancy titles come from other sites, and an escape sequence in one
    would change the terminal it is printed in (its title, its clipboard)."""
    if isinstance(value, str):
        return value.translate(_CONTROLS)
    if isinstance(value, list):
        return [without_controls(item) for item in value]
    if isinstance(value, dict):
        return {key: without_controls(item) for key, item in value.items()}
    return value


def server_exclude(raw: str | None) -> str | None:
    """The whole exclusion terms the server accepts; the caller filters by the rest itself."""
    clean = str(raw or '').strip()
    if len(clean) <= MAX_EXCLUDE_LEN and clean.replace(';', ',').count(',') < MAX_EXCLUDE_TERMS:
        return clean or None
    kept: list[str] = []
    for part in clean.replace(';', ',').split(','):
        term = part.strip()
        if not term or term.lower() in {k.lower() for k in kept}:
            continue
        if len(kept) == MAX_EXCLUDE_TERMS or len(','.join([*kept, term])) > MAX_EXCLUDE_LEN:
            break
        kept.append(term)
    return ','.join(kept) or None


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
        raise LocalError(
            f'Eligibility "{eligibility}" is not valid for market {norm_c}. Use: {", ".join(allowed)}.',
            'err_eligibility', raw=eligibility, market=norm_c, allowed=', '.join(allowed),
        )
    return clean


def normalize_city(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    cleaned = ' '.join(raw.strip().lower().replace('ё', 'е').split())
    return _CITY_ALIASES.get(cleaned, cleaned)


def junior_part(row: dict[str, Any] | None, salaries: dict[str, Any]) -> tuple[int | None, float | None]:
    """Jobs for juniors and their share: `row` of `/market/juniors`, or the levels of the salaries for a language, which
    that summary does not have. Unknown is None, not zero."""
    if row and row.get('junior') is not None and row.get('share') is not None:
        return int(row['junior']), round(float(row['share']), 4)
    level = next((entry for entry in salaries.get('levels') or [] if entry.get('level') == 'junior'), None)
    if not level or not salaries.get('open'):
        return None, None
    return int(level.get('open') or 0), round(int(level.get('open') or 0) / int(salaries['open']), 4)


def similar_cities(raw: str) -> list[str]:
    """Known cities spelled like this one, unless it is known itself."""
    slug = normalize_city(raw) or ''
    known = set(_CITY_ALIASES.values())
    if slug in known:
        return []
    close = difflib.get_close_matches(slug, [*known, *_CITY_ALIASES], n=3, cutoff=0.6)
    return list(dict.fromkeys(_CITY_ALIASES.get(name, name) for name in close))


def city_slugs(item: dict[str, Any]) -> list[str]:
    """Every city the vacancy is open in. `other_cities` of a feed written by hand may be anything; only a list counts."""
    others = item.get('other_cities')
    return [str(slug) for slug in (item.get('location_city'), *(others if isinstance(others, list) else ())) if slug]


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


def site_url(base_url: str, path: str, country: str | None = None, **query: str | None) -> str:
    """A page of careerflow.live in the market the terminal shows."""
    market = {'country': 'ru'} if country and country.lower() == 'ru' else {}
    params = urlencode({**market, **{name: value for name, value in query.items() if value}})
    return f"{base_url}{path}{'?' if params else ''}{params}"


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
        on_slow: Callable[[int, int], None] | None = None,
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
        # Told (attempt, attempts) when an answer takes SLOW_AFTER seconds and before each repeated attempt.
        self._on_slow = on_slow
        self._guest_token = secrets.token_hex(32)
        self._token: str | None = token.strip() if token and token.strip() else None
        self._cache: dict[tuple[str, tuple[tuple[str, str], ...]], tuple[float, Any]] = {}
        if disk_cache is not None:
            self._disk_cache: DiskCache | None = disk_cache
        elif use_disk_cache and transport is None and not disk_cache_disabled():
            self._disk_cache = DiskCache(ttl=disk_cache_ttl)
        else:
            self._disk_cache = None
        self._timeout = timeout
        self._transport = transport
        self._headers = {
            'User-Agent': f'careerflow-cli/{__version__}',
            'Accept': 'application/json',
            'X-Guest-Token': self._guest_token,
        }
        if self._token:
            self._headers['Authorization'] = f'Bearer {self._token}'
        self._client: httpx.AsyncClient | None = None

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self._timeout,
                transport=self._transport,
                headers=dict(self._headers),
            )
        return self._client

    @property
    def token(self) -> str | None:
        return self._token

    @property
    def is_authenticated(self) -> bool:
        return bool(self._token)

    def set_token(self, token: str | None) -> None:
        clean = token.strip() if token and token.strip() else None
        if clean == self._token:
            return
        self._token = clean
        if clean:
            self._headers['Authorization'] = f'Bearer {clean}'
            if self._client is not None:
                self._client.headers['Authorization'] = f'Bearer {clean}'
        else:
            self._headers.pop('Authorization', None)
            if self._client is not None:
                self._client.headers.pop('Authorization', None)
        self.clear_private_cache()

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    def clear_cache(self) -> None:
        self._cache.clear()

    def clear_private_cache(self) -> None:
        """Drop cached personal/account responses while preserving public `/market/*` cache."""
        for key in [k for k in self._cache if not k[0].startswith('/market/')]:
            self._cache.pop(key, None)

    def _parse_json(self, response: httpx.Response, path: str) -> Any:
        try:
            data = without_controls(response.json())
            if not isinstance(data, dict):  # every answer of the server is an object
                raise ValueError(type(data).__name__)  # noqa: TRY004
        except ValueError as error:
            raise ApiError(
                f'Unexpected response from {self.base_url} ({path}). '
                'The server may be starting up or restarting; try again in a moment.',
                status_code=response.status_code,
                kind='invalid_response',
                base_url=self.base_url,
            ) from error
        return data

    async def _request(self, method: str, path: str, *, repeatable: bool | None = None, **kwargs: Any) -> httpx.Response:
        """`repeatable`: sending the request twice does no harm. By default every method but POST, which may create
        something the second time (a tracked application has no other check against duplicates)."""
        if repeatable is None:
            repeatable = method != 'POST'
        with self._on_busy() if self._on_busy is not None else contextlib.nullcontext():
            timer = None
            if self._on_slow is not None:
                timer = asyncio.get_running_loop().call_later(SLOW_AFTER, self._on_slow, 1, self.retries + 1)
            try:
                return await self._request_with_retries(method, path, repeatable, **kwargs)
            finally:
                if timer is not None:
                    timer.cancel()

    def _unconfirmed(self) -> ApiError:
        return ApiError(
            f'No answer from {self.base_url}: the change may have been saved. Check before you repeat the command.',
            kind='unconfirmed',
            base_url=self.base_url,
        )

    async def _request_with_retries(self, method: str, path: str, repeatable: bool, **kwargs: Any) -> httpx.Response:
        import httpx

        http_client = self._ensure_client()
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            if attempt and self._on_slow is not None:
                self._on_slow(attempt + 1, self.retries + 1)
            try:
                response = await http_client.request(method, path, **kwargs)
            except httpx.TimeoutException as error:
                last_error = error
                if not repeatable and not isinstance(error, httpx.ConnectTimeout):
                    raise self._unconfirmed() from error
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
                if not repeatable and not isinstance(error, httpx.ConnectError):
                    raise self._unconfirmed() from error
                if attempt < self.retries:
                    await asyncio.sleep(self.retry_delay * (attempt + 1))
                    continue
                raise ApiError(
                    f'Cannot reach {self.base_url}. Check your internet connection or try again shortly.',
                    kind='unreachable',
                    base_url=self.base_url,
                ) from error

            if not repeatable and response.status_code in {502, 504}:
                raise self._unconfirmed()
            retry = response.status_code in RETRY_STATUSES and (repeatable or response.status_code == 429)
            if retry and attempt < self.retries:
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
                if response.status_code == 404 and detail in (None, 'Not Found'):  # no such address, unlike an unknown name
                    raise ApiError(
                        f'{self.base_url} does not offer this yet ({path}): its version is older than this command, or the address is not a CareerFlow server.',
                        status_code=404,
                        kind='not_offered',
                        base_url=self.base_url,
                    )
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

    async def market_professions(self, *, country: str | None = None, fresh: bool = False) -> dict[str, Any]:
        """Every profession and language: open vacancies, salary and the skills asked for most."""
        return await self._get('/market/professions', {'country': api_country_param(country)}, fresh=fresh)

    async def market_skill(self, skill: str, *, country: str | None = None, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/market/skill', {'skill': skill, 'country': api_country_param(country)}, fresh=fresh)

    async def market_skills(self, *, country: str | None = None) -> dict[str, Any]:
        """The skills with a page of their own and how many open vacancies ask for each."""
        return await self._get('/market/skills', {'country': api_country_param(country)})

    async def skill_courses(self, skill: str, *, lang: str) -> dict[str, Any]:
        """Up to three free courses for one skill, in `lang` or the closest language that has one."""
        return await self._get('/market/skill/courses', {'skill': skill, 'lang': lang})

    async def market_city(self, city: str, *, fresh: bool = False) -> dict[str, Any]:
        """One city of either market: the city itself says which."""
        return await self._get('/market/city', {'city': city}, fresh=fresh)

    async def market_cities(self, *, country: str | None = None, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/market/cities', {'country': api_country_param(country)}, fresh=fresh)

    async def market_salaries_overview(self, *, country: str | None = None, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/market/salaries/overview', {'country': api_country_param(country)}, fresh=fresh)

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

    async def market_salaries_history(
        self,
        *,
        profession: str | None = None,
        level: str | None = None,
        currency: str | None = None,
        days: int = 30,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/salaries/history',
            {
                'profession': profession,
                'level': level,
                'currency': currency.upper() if currency else None,
                'days': days,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_breakdown_history(
        self,
        *,
        dimension: str,
        profession: str | None = None,
        days: int = 30,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/breakdown/history',
            {
                'dimension': dimension,
                'profession': profession,
                'days': days,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_metrics_history(
        self,
        *,
        profession: str | None = None,
        days: int = 30,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/metrics/history',
            {
                'profession': profession,
                'days': days,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_companies(
        self,
        *,
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        source: str | None = None,
        limit: int = 20,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        """Companies with the most open postings of the whole market (`limit` up to 50)."""
        return await self._get(
            '/market/companies',
            {
                'profession': profession,
                'place': place,
                'level': level,
                'city': normalize_city(city),
                'work_format': work_format,
                'eligibility': eligibility,
                'source': source,
                'limit': limit,
                'country': api_country_param(country),
            },
            fresh=fresh,
        )

    async def market_companies_weekly(
        self,
        *,
        weeks: int = 8,
        limit: int = 20,
        country: str | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        return await self._get(
            '/market/companies/weekly',
            {
                'weeks': weeks,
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
        min_salary: int | None = None,
        exclude: str | None = None,
        source: str | None = None,
        country: str | None = None,
        sort: str | None = None,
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
                'min_salary': min_salary,
                'exclude': server_exclude(exclude),
                'source': clean_src,
                'country': api_country_param(country),
                'sort': 'salary' if sort == 'salary' else None,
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
        min_salary: int | None = None,
        exclude: str | None = None,
        source: str | None = None,
        country: str | None = None,
        sort: str | None = None,
        limit: int = 20,
        item_filter: Callable[[dict[str, Any]], bool] | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        target = max(1, min(limit, MAX_VACANCIES_LIMIT))
        items: list[dict[str, Any]] = []
        cities: list[dict[str, Any]] = []
        updated: str | None = None
        sources: dict[str, int] | None = None
        with_salary: int | None = None
        no_city: int | None = None  # vacancies that name no city; an older server does not count them
        offset = 0
        total = 0
        for _ in range(MAX_FILTERED_PAGES):
            page_size = MAX_VACANCIES_PAGE if item_filter else min(MAX_VACANCIES_PAGE, target - len(items))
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
                min_salary=min_salary,
                exclude=exclude,
                source=source,
                country=country,
                sort=sort,
                offset=offset,
                limit=page_size,
                fresh=fresh,
            )
            total = int(data.get('total', total))
            if updated is None and data.get('updated'):
                updated = str(data['updated'])
            if not cities and isinstance(data.get('cities'), list):
                cities = list(data['cities'])
            if sources is None and isinstance(data.get('sources'), dict):
                sources = {
                    str(k): int(v)
                    for k, v in data['sources'].items()
                    if isinstance(v, (int, float)) and not isinstance(v, bool)
                }
            if with_salary is None and isinstance(data.get('with_salary'), int) and not isinstance(data.get('with_salary'), bool):
                with_salary = int(data['with_salary'])
            if no_city is None and isinstance(data.get('no_city'), int):
                no_city = int(data['no_city'])
            page_items = list(data.get('items') or [])
            items.extend(item for item in page_items if item_filter is None or item_filter(item))
            offset += len(page_items)
            if len(items) >= target or len(page_items) < page_size or offset >= total:
                break
        out: dict[str, Any] = {'total': total, 'offset': 0, 'items': items[:target]}
        if updated is not None:
            out['updated'] = updated
        if cities:
            out['cities'] = cities
        if sources is not None:
            out['sources'] = sources
        if with_salary is not None:
            out['with_salary'] = with_salary
        if no_city is not None:
            out['no_city'] = no_city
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
        min_salary: int | None = None,
        exclude: str | None = None,
        source: str | None = None,
        country: str | None = None,
        sort: str | None = None,
        limit: int = 20,
        item_filter: Callable[[dict[str, Any]], bool] | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        """Fetch up to MAX_VACANCIES_LIMIT (200) vacancies using 50-item pages, merging multiple professions.

        `item_filter` drops postings the server cannot (already seen, applied to): pages are read until `limit` are left."""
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
                min_salary=min_salary,
                exclude=exclude,
                source=source,
                country=country,
                sort=sort,
                limit=target,
                item_filter=item_filter,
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
                    min_salary=min_salary,
                    exclude=exclude,
                    source=source,
                    country=country,
                    sort=sort,
                    limit=target,
                    item_filter=item_filter,
                    fresh=fresh,
                )
                for prof in profs
            )
        )
        seen: set[str] = set()
        merged: list[dict[str, Any]] = []
        dups = 0
        total_sum = 0
        updated: str | None = None
        cities_agg: dict[str, int] = {}
        sources_agg: dict[str, int] = {}
        all_have_sources = bool(results)
        with_salary_sum = 0
        all_have_with_salary = bool(results)
        for res in results:
            total_sum += int(res.get('total', 0))
            if updated is None and res.get('updated'):
                updated = str(res['updated'])
            for c_row in res.get('cities') or []:
                if isinstance(c_row, dict) and c_row.get('city'):
                    cname = str(c_row['city']).strip().lower()
                    cities_agg[cname] = cities_agg.get(cname, 0) + int(c_row.get('count') or 0)
            if isinstance(res.get('sources'), dict):
                for sk, sv in res['sources'].items():
                    if isinstance(sv, (int, float)) and not isinstance(sv, bool):
                        sources_agg[str(sk)] = sources_agg.get(str(sk), 0) + int(sv)
            else:
                all_have_sources = False
            if isinstance(res.get('with_salary'), int) and not isinstance(res.get('with_salary'), bool):
                with_salary_sum += int(res['with_salary'])
            else:
                all_have_with_salary = False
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
        merged.sort(key=_newest_key, reverse=True)
        if sort == 'salary':
            merged.sort(key=salary_sort_key, reverse=True)
        total = max(len(merged), total_sum - dups)
        out: dict[str, Any] = {'total': total, 'offset': 0, 'items': merged[:target]}
        if updated is not None:
            out['updated'] = updated
        if cities_agg:
            out['cities'] = [
                {'city': cname, 'count': cnt}
                for cname, cnt in sorted(cities_agg.items(), key=lambda kv: (-kv[1], kv[0]))
            ]
        if all_have_sources:
            out['sources'] = sources_agg
        if all_have_with_salary:
            out['with_salary'] = with_salary_sum
        if results and all('no_city' in res for res in results):
            out['no_city'] = sum(res['no_city'] for res in results)
        return out

    async def market_vacancies_match(
        self,
        *,
        skills: Sequence[str],
        profession: str | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        fresh_days: int | None = None,
        published_after: str | None = None,
        q: str | None = None,
        exclude: str | None = None,
        has_salary: bool | None = None,
        min_salary: int | None = None,
        source: str | None = None,
        sort: str | None = None,
        bucket: str | None = None,
        missing_max: int | None = None,
        new_since: str | None = None,
        unlocked_by: Sequence[str] | None = None,
        country: str | None = None,
        offset: int = 0,
        limit: int = 20,
        fresh: bool = False,
    ) -> dict[str, Any]:
        """Query `POST /market/vacancies/match` for full-market skill-fit counts, top_missing, and ranked items."""
        clean_skills = [str(s).strip() for s in skills if str(s).strip()]
        payload: dict[str, Any] = {
            'skills': clean_skills,
            'offset': max(0, int(offset)),
            'limit': max(1, min(int(limit), MAX_VACANCIES_PAGE)),
        }
        if profession and profession.strip():
            payload['profession'] = profession.strip()
        if place and place.strip():
            payload['place'] = place.strip()
        if level and level.strip():
            payload['level'] = level.strip().lower()
        clean_city = normalize_city(city)
        if clean_city:
            payload['city'] = clean_city
        if work_format and work_format.strip():
            payload['work_format'] = work_format.strip().lower()
        if eligibility and eligibility.strip():
            payload['eligibility'] = eligibility.strip().lower()
        if fresh_days is not None:
            payload['fresh_days'] = max(1, min(int(fresh_days), 30))
        if published_after and published_after.strip():
            payload['published_after'] = published_after.strip()
        if q and q.strip():
            payload['q'] = q.strip()[:MAX_QUERY_LEN]
        clean_exclude = server_exclude(exclude)
        if clean_exclude:
            payload['exclude'] = clean_exclude
        if has_salary:
            payload['has_salary'] = True
        if min_salary is not None and int(min_salary) > 0:
            payload['min_salary'] = int(min_salary)
        if source and source.strip():
            payload['source'] = source.strip().lower()
        if sort and sort.strip():
            payload['sort'] = sort.strip().lower()
        if bucket and bucket.strip():
            payload['bucket'] = bucket.strip().lower()
        if missing_max is not None and 0 <= int(missing_max) <= MAX_MATCH_MISSING_MAX:
            payload['missing_max'] = int(missing_max)
        if new_since and new_since.strip():
            payload['new_since'] = new_since.strip()
        if unlocked_by:
            payload['unlocked_by'] = list(unlocked_by)
        country_param = api_country_param(country)
        if country_param:
            payload['country'] = country_param

        cache_key = (
            '/market/vacancies/match',
            (('body', json.dumps(payload, sort_keys=True, ensure_ascii=False)),),
        )
        now = time.monotonic()
        if not fresh and cache_key in self._cache:
            expires_at, cached = self._cache[cache_key]
            if expires_at > now:
                return cached
        response = await self._request('POST', '/market/vacancies/match', repeatable=True, json=payload)
        data = self._parse_json(response, '/market/vacancies/match')
        self._cache[cache_key] = (now + self.cache_ttl, data)
        return data

    async def market_vacancies_match_all(
        self,
        *,
        skills: Sequence[str],
        profession: str | Sequence[str] | None = None,
        place: str | None = None,
        level: str | None = None,
        city: str | None = None,
        work_format: str | None = None,
        eligibility: str | None = None,
        fresh_days: int | None = None,
        published_after: str | None = None,
        q: str | None = None,
        exclude: str | None = None,
        has_salary: bool | None = None,
        min_salary: int | None = None,
        source: str | None = None,
        sort: str | None = None,
        bucket: str | None = None,
        missing_max: int | None = None,
        new_since: str | None = None,
        unlocked_by: Sequence[str] | None = None,
        country: str | None = None,
        limit: int = 20,
        max_pages: int = MAX_FILTERED_PAGES,
        item_filter: Callable[[dict[str, Any]], bool] | None = None,
        fresh: bool = False,
    ) -> dict[str, Any]:
        """Query `/market/vacancies/match` across 0/1/N professions, paginating through hidden items via `offset`."""
        target = max(1, min(int(limit), MAX_VACANCIES_LIMIT))
        if isinstance(profession, str):
            profs: list[str | None] = [profession.strip()] if profession.strip() else [None]
        elif profession is not None:
            profs = [*dict.fromkeys(str(p).strip() for p in profession if str(p).strip())] or [None]
        else:
            profs = [None]

        client_missing_cap = missing_max if (missing_max is not None and missing_max > MAX_MATCH_MISSING_MAX) else None
        server_missing_max = missing_max if (missing_max is not None and 0 <= missing_max <= MAX_MATCH_MISSING_MAX) else None
        needs_extra = item_filter is not None or client_missing_cap is not None

        offsets = [0] * len(profs)
        read_all = [False] * len(profs)
        prof_totals = [0] * len(profs)
        counts_parts: list[dict[str, Any]] = []
        missing_parts: list[list[dict[str, Any]]] = []
        cities_agg: dict[str, int] = {}
        updated: str | None = None
        sources_agg: dict[str, int] = {}
        sources_seen_profs = 0
        with_salary_sum = 0
        with_salary_seen_profs = 0

        seen_keys: set[str] = set()
        # Each profession is read until it has `target` postings of its own: any of them may lead the merged list.
        kept_by_prof: list[list[dict[str, Any]]] = [[] for _ in profs]
        raw_fetched = 0
        client_matched_count = 0

        for page_idx in range(max(1, max_pages)):
            active = [i for i in range(len(profs)) if not read_all[i] and len(kept_by_prof[i]) < target]
            if not active:
                break
            sizes = {
                i: MAX_VACANCIES_PAGE if needs_extra else min(MAX_VACANCIES_PAGE, target - len(kept_by_prof[i]))
                for i in active
            }

            responses = await asyncio.gather(
                *(
                    self.market_vacancies_match(
                        skills=skills,
                        profession=profs[idx],
                        place=place,
                        level=level,
                        city=city,
                        work_format=work_format,
                        eligibility=eligibility,
                        fresh_days=fresh_days,
                        published_after=published_after,
                        q=q,
                        exclude=exclude,
                        has_salary=has_salary,
                        min_salary=min_salary,
                        source=source,
                        sort=sort,
                        bucket=bucket,
                        missing_max=server_missing_max,
                        new_since=new_since,
                        unlocked_by=unlocked_by,
                        country=country,
                        offset=offsets[idx],
                        limit=sizes[idx],
                        fresh=fresh,
                    )
                    for idx in active
                )
            )

            for idx, data in zip(active, responses, strict=True):
                if page_idx == 0:
                    prof_totals[idx] = int(data.get('total') or 0)
                    if updated is None and data.get('updated'):
                        updated = str(data['updated'])
                    if isinstance(data.get('counts'), dict):
                        counts_parts.append(data['counts'])
                    if isinstance(data.get('top_missing'), list):
                        missing_parts.append(data['top_missing'])
                    for c_row in data.get('cities') or []:
                        if isinstance(c_row, dict) and c_row.get('city'):
                            cname = str(c_row['city']).strip().lower()
                            cities_agg[cname] = cities_agg.get(cname, 0) + int(c_row.get('count') or 0)
                    if isinstance(data.get('sources'), dict):
                        sources_seen_profs += 1
                        for sk, sv in data['sources'].items():
                            if isinstance(sv, (int, float)) and not isinstance(sv, bool):
                                sources_agg[str(sk)] = sources_agg.get(str(sk), 0) + int(sv)
                    if isinstance(data.get('with_salary'), int) and not isinstance(data.get('with_salary'), bool):
                        with_salary_seen_profs += 1
                        with_salary_sum += int(data['with_salary'])

                page_items = list(data.get('items') or [])
                offsets[idx] += len(page_items)
                if len(page_items) < sizes[idx] or offsets[idx] >= prof_totals[idx]:
                    read_all[idx] = True

                for item in page_items:
                    src = str(item.get('source') or '').strip().lower()
                    sid = str(item.get('source_id') or '').strip()
                    key = f'{src}:{sid}' if (src and sid) else str(item.get('url') or item.get('title') or '').strip()
                    if key and key in seen_keys:
                        continue
                    if key:
                        seen_keys.add(key)
                    raw_fetched += 1
                    if client_missing_cap is not None:
                        miss = item.get('missing_skills')
                        matched = item.get('matched_skills')
                        if (
                            isinstance(miss, list)
                            and isinstance(matched, list)
                            and ((len(miss) + len(matched)) == 0 or len(miss) > client_missing_cap)
                        ):
                            continue
                    client_matched_count += 1
                    if item_filter is not None and not item_filter(item):
                        continue
                    kept_by_prof[idx].append(item)

        kept = [item for part in kept_by_prof for item in part]
        if len(profs) > 1:
            kept.sort(
                key={'newest': _newest_key, 'salary': salary_sort_key}.get(sort or '', _match_item_fit_key), reverse=True,
            )

        merged_counts = merge_match_counts(counts_parts)
        merged_missing = merge_top_missing(missing_parts)
        merged_cities = [
            {'city': cname, 'count': cnt}
            for cname, cnt in sorted(cities_agg.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        total_matched = client_matched_count if client_missing_cap is not None else sum(prof_totals)
        out: dict[str, Any] = {
            'total': total_matched,
            'exhausted': all(read_all),
            'counts': merged_counts,
            'top_missing': merged_missing,
            'cities': merged_cities,
            'fetched': raw_fetched,
            'items': kept[:target],
        }
        if client_missing_cap is not None and not all(read_all):
            out['total_at_least'] = True  # only the pages read so far were counted
        if updated is not None:
            out['updated'] = updated
        # Above the server's missing_max the client narrows the list itself, so these would not add up to `total`.
        server_selection = client_missing_cap is None
        if server_selection and sources_seen_profs == len(profs):
            out['sources'] = sources_agg
        if server_selection and with_salary_seen_profs == len(profs):
            out['with_salary'] = with_salary_sum
        return out

    async def recommend(self, skills: list[str], *, lang: str = 'en', country: str = 'kz') -> dict[str, Any]:
        clean = [skill.strip() for skill in skills if skill.strip()]
        response = await self._request('POST', '/recommend', repeatable=True, json={'skills': clean, 'lang': lang, 'country': country.upper()})
        return self._parse_json(response, '/recommend')

    async def parse_resume(self, filename: str, content: bytes) -> dict[str, Any]:
        """The skills and the profession named in a resume (PDF, DOCX or text). The site reads the file and does not keep it."""
        response = await self._request('POST', '/parse-resume', repeatable=True, content=content,
                                       headers={'X-Filename': quote(filename), 'Content-Type': 'application/octet-stream'})
        return self._parse_json(response, '/parse-resume')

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
            repeatable=True,
            json={'skills_gaps': skills_gaps, 'lang': lang, 'filters': filters or {}},
        )
        return self._parse_json(response, '/courses/filter')

    # --- CLI auth & account ---

    async def cli_auth_start(self, device_name: str | None = None) -> dict[str, Any]:
        payload = {'device_name': device_name} if device_name else {}
        response = await self._request('POST', '/cli/auth/start', repeatable=True, json=payload)
        return self._parse_json(response, '/cli/auth/start')

    async def cli_auth_poll(self, device_code: str) -> dict[str, Any]:
        response = await self._request('POST', '/cli/auth/poll', repeatable=True, json={'device_code': device_code})
        return self._parse_json(response, '/cli/auth/poll')

    async def cli_auth_logout(self) -> dict[str, Any]:
        response = await self._request('POST', '/cli/auth/logout', repeatable=True)
        return self._parse_json(response, '/cli/auth/logout')

    async def cli_auth_tokens(self) -> dict[str, Any]:
        return await self._get('/cli/auth/tokens', fresh=True)

    async def account(self) -> dict[str, Any]:
        return await self._get('/account', fresh=True)

    # --- Applications tracker (never cached) ---

    async def list_applications(self, *, fresh: bool = True) -> dict[str, Any]:
        del fresh  # Applications are always fetched live so tracker state never goes stale.
        response = await self._request('GET', '/applications')
        return self._parse_json(response, '/applications')

    async def import_application(self, url: str) -> dict[str, Any]:
        response = await self._request('POST', '/applications/import', repeatable=True, json={'url': url})
        return self._parse_json(response, '/applications/import')

    async def add_application(self, payload: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        response = await self._request('POST', '/applications', json=payload)
        self.clear_private_cache()
        return self._parse_json(response, '/applications'), response.status_code == 201

    async def update_application(self, application_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        path = f'/applications/{application_id}'
        response = await self._request('PATCH', path, json=changes)
        self.clear_private_cache()
        return self._parse_json(response, path)

    async def delete_application(self, application_id: str) -> dict[str, Any]:
        path = f'/applications/{application_id}'
        response = await self._request('DELETE', path)
        self.clear_private_cache()
        return self._parse_json(response, path)

    # --- Saved searches of the account ---

    async def account_searches(self) -> dict[str, Any]:
        return await self._get('/account/searches', fresh=True)

    async def create_account_search(
        self, name: str, filters: dict[str, Any], *, notify_telegram: bool = False
    ) -> dict[str, Any]:
        # The account refuses a second search with the same name, so a repeated request cannot add one.
        response = await self._request(
            'POST', '/account/searches', repeatable=True,
            json={'name': name, 'filters': filters, 'notify_telegram': notify_telegram},
        )
        return self._parse_json(response, '/account/searches')

    async def delete_account_search(self, search_id: str) -> None:
        try:
            await self._request('DELETE', f'/account/searches/{search_id}')
        except ApiError as error:
            if error.status_code != 404:
                raise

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

    async def learning_path(self, profession: str, skills: list[str], *, lang: str = 'en', country: str = 'kz') -> dict[str, Any]:
        """The profession's missing skills as one ordered path: hours and vacancies each step opens."""
        response = await self._request('POST', '/recommendation/learning-path', repeatable=True,
                                       json={'profession': profession, 'skills': skills, 'lang': lang, 'country': country.upper()})
        return self._parse_json(response, '/recommendation/learning-path')

    async def progress_impact(self, profession: str, skills: list[str], done_skills: list[str], *, country: str = 'kz') -> dict[str, Any]:
        """How many vacancies the user could apply to before and after the marked steps."""
        response = await self._request('POST', '/recommendation/progress-impact', repeatable=True,
                                       json={'profession': profession, 'skills': skills, 'done_skills': done_skills, 'country': country.upper()})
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
        return without_controls(''.join(parts)).strip()

    # --- Telegram account link ---

    async def telegram_link_status(self, *, fresh: bool = False) -> dict[str, Any]:
        return await self._get('/telegram/link', fresh=fresh)

    async def telegram_link_start(self) -> dict[str, Any]:
        response = await self._request('POST', '/telegram/link', repeatable=True)
        return self._parse_json(response, '/telegram/link')

    async def telegram_link_delete(self) -> None:
        await self._request('DELETE', '/telegram/link')
        self.clear_cache()
