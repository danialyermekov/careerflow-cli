"""The server and the CLI keep their own copies of a few tables; tests/contracts/market_rules.json is the same in both repositories."""
import json
from pathlib import Path

import pytest

from careerflow_cli.api import CITY_LABELS, city_country, normalize_city
from careerflow_cli.export import CURRENCY_TO_KZT
from careerflow_cli.fit import IMPLIED, compute_fit
from careerflow_cli.professions import LANGUAGE_ALIASES, LANGUAGES, PROFESSIONS, profession_slug, resolve_profession

RULES = json.loads((Path(__file__).parent / 'contracts' / 'market_rules.json').read_text(encoding='utf-8'))


def test_professions_and_their_other_names_match_the_server():
    assert set(PROFESSIONS) == set(RULES['professions'])
    assert {alias: resolve_profession(alias) for alias in RULES['profession_aliases']} == RULES['profession_aliases']
    assert list(LANGUAGES) == RULES['languages']
    assert LANGUAGE_ALIASES == RULES['language_aliases']
    assert {alias: resolve_profession(alias) for alias in LANGUAGE_ALIASES} == LANGUAGE_ALIASES
    assert resolve_profession('cpp-developer') == 'C++ Developer' and profession_slug('C# Developer') == 'csharp-developer'


@pytest.mark.parametrize('country', ['KZ', 'RU'])
def test_the_cli_knows_every_city_of_the_server(country: str):
    cities = RULES['cities'][country]
    assert {name: normalize_city(name) for name in cities} == cities
    for slug in set(cities.values()):
        assert city_country(slug) == country
        assert all(slug in labels for labels in CITY_LABELS.values())


def test_salaries_are_compared_at_the_same_rates():
    assert RULES['currency_to_kzt'] == CURRENCY_TO_KZT


def test_a_skill_brings_those_it_cannot_be_used_without():
    assert {skill: list(others) for skill, others in IMPLIED.items()} == RULES['implied_skills']
    fit = compute_fit(['react.js', 'javascript', 'css', 'typescript'], ['Next.js'])
    assert (fit.matched, fit.missing) == (3, ('typescript',))
    assert compute_fit(['react.js'], ['JavaScript']).missing == ('react.js',)  # not the other way round
