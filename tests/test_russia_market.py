"""Tests for Russia (RU) market support across CLI, TUI, MCP, saved searches, and config."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from textual.widgets import Button, DataTable, Static

from careerflow_cli import main as main_mod
from careerflow_cli.api import (
    CareerFlowClient,
    city_label,
    normalize_city,
    source_name,
    validate_eligibility_for_country,
)
from careerflow_cli.app import CareerFlowApp
from careerflow_cli.charts import fmt_money
from careerflow_cli.config import UserConfig, load_config, normalize_country, save_config
from careerflow_cli.export import (
    format_vacancy_eligibility,
    format_vacancy_place,
    format_vacancy_salary,
    parse_min_salary,
)
from careerflow_cli.mcp_server import (
    create_mcp_server,
    tool_compare_professions,
    tool_market_overview,
    tool_match_skills_to_vacancies,
    tool_salary_stats,
    tool_search_vacancies,
    tool_top_skills,
)
from careerflow_cli.searches import load_searches, save_search

RU_HISTORY = {
    'updated': '2026-12-19',
    'snapshot': {
        'open': 1250,
        'country': 980,
        'remote': 270,
        'sources': {'hh': 950, 'freehire': 200, 'himalayas': 100},
    },
    'series': [
        {'day': '2026-12-18', 'open': 1200, 'new': 45, 'reconstructed': False},
        {'day': '2026-12-19', 'open': 1250, 'new': 50, 'reconstructed': False},
    ],
    'professions': [
        {'profession': 'Machine Learning Engineer', 'open': 180, 'change': 12},
        {'profession': 'Data Scientist', 'open': 140, 'change': 6},
    ],
    'skills': [
        {'skill': 'python', 'share': 0.82, 'count': 1025},
        {'skill': 'sql', 'share': 0.64, 'count': 800},
    ],
}

RU_JUNIORS = {
    'open': 1250,
    'junior': 95,
    'in_country': 70,
    'remote': 25,
    'experience': {'none': 40, 'one_to_three': 210},
    'professions': [
        {'profession': 'Machine Learning Engineer', 'junior': 15, 'open': 180, 'share': 0.083},
        {'profession': 'Data Scientist', 'junior': 12, 'open': 140, 'share': 0.086},
    ],
    'skills': [{'skill': 'python', 'share': 0.85}],
    'salary': {
        'groups': [
            {'currency': 'RUB', 'period': 'month', 'p25': 120000, 'median': 160000, 'p75': 210000, 'count': 14},
        ],
    },
    'companies': [{'company': 'Yandex', 'open': 18}],
}

RU_SALARIES = {
    'profession': 'Machine Learning Engineer',
    'open': 180,
    'with_salary': 32,
    'groups': [
        {'currency': 'RUB', 'period': 'month', 'p25': 220000, 'median': 300000, 'p75': 400000, 'count': 25},
        {'currency': 'USD', 'period': 'month', 'p25': 4000, 'median': 5500, 'p75': 7000, 'count': 7},
    ],
}


def _ru_vacancies() -> list[dict[str, Any]]:
    now = datetime.now(UTC)
    return [
        {
            'id': 'ru-1',
            'title': 'Senior ML Engineer',
            'company': 'Yandex',
            'profession': 'Machine Learning Engineer',
            'seniority': 'senior',
            'location_country': 'RU',
            'location_city': 'moscow',
            'work_format': 'hybrid',
            'eligibility': 'ru',
            'is_remote': False,
            'worldwide': False,
            'salary_min': 250000,
            'salary_max': 380000,
            'salary_currency': 'RUB',
            'salary_period': 'month',
            'published_at': (now - timedelta(hours=4)).isoformat(),
            'skills': ['python', 'pytorch', 'sql'],
            'source': 'hh',
            'source_id': '9901',
            'url': 'https://hh.ru/vacancy/9901',
        },
        {
            'id': 'ru-2',
            'title': 'Data Scientist',
            'company': 'SberTech',
            'profession': 'Data Scientist',
            'seniority': 'middle',
            'location_country': 'RU',
            'location_city': None,
            'work_format': 'office',
            'eligibility': 'ru',
            'is_remote': False,
            'worldwide': False,
            'salary_min': 180000,
            'salary_max': 220000,
            'salary_currency': 'RUB',
            'salary_period': 'month',
            'published_at': (now - timedelta(days=1)).isoformat(),
            'skills': ['python', 'sql'],
            'source': 'hh',
            'source_id': '9902',
            'url': 'https://hh.ru/vacancy/9902',
        },
        {
            'id': 'ru-3',
            'title': 'Remote LLM Engineer',
            'company': 'GlobalAI',
            'profession': 'Machine Learning Engineer',
            'seniority': 'middle',
            'location_country': None,
            'location_city': None,
            'work_format': 'remote',
            'eligibility': 'ru_listed',
            'is_remote': True,
            'worldwide': False,
            'salary_min': 4500,
            'salary_max': 6000,
            'salary_currency': 'USD',
            'salary_period': 'month',
            'published_at': (now - timedelta(days=2)).isoformat(),
            'skills': ['python', 'sql', 'docker'],
            'source': 'freehire',
            'source_id': 'fh-88',
            'url': 'https://freehire.me/jobs/88',
        },
    ]


RU_CITIES_META = [
    {'city': 'moscow', 'count': 420},
    {'city': 'saint-petersburg', 'count': 190},
    {'city': 'kazan', 'count': 55},
    {'city': 'innopolis', 'count': 12},
]


def _patch_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    handler: Any,
    *,
    config: UserConfig | None = None,
) -> None:
    cfg_path = tmp_path / 'config.toml'
    searches_path = tmp_path / 'searches.json'
    seen_path = tmp_path / 'seen_vacancies.json'
    last_path = tmp_path / 'last_vacancies.json'
    if config is not None:
        save_config(config, cfg_path)
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.config.config_path', lambda: cfg_path)
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: load_config(cfg_path))
    monkeypatch.setattr('careerflow_cli.main.save_config', lambda cfg: save_config(cfg, cfg_path))
    monkeypatch.setattr('careerflow_cli.doctor.config_path', lambda: cfg_path)
    monkeypatch.setattr('careerflow_cli.searches.searches_path', lambda: searches_path)
    monkeypatch.setattr('careerflow_cli.searches.seen_path', lambda: seen_path)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)
    monkeypatch.setattr('careerflow_cli.auth_store.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)

    transport = httpx.MockTransport(handler)
    orig_init = CareerFlowClient.__init__

    def patched_init(self: CareerFlowClient, *args: Any, **kwargs: Any) -> None:
        kwargs['transport'] = transport
        kwargs['retries'] = 0
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(CareerFlowClient, '__init__', patched_init)


def test_country_normalization_cities_rub_and_sources() -> None:
    assert normalize_country('KZ') == 'kz'
    assert normalize_country('ru') == 'ru'
    assert normalize_country('RU') == 'ru'
    with pytest.raises(ValueError, match=r'kz \| ru'):
        normalize_country('all')
    with pytest.raises(ValueError, match=r'kz \| ru'):
        normalize_country('us')

    assert normalize_city('Москва') == 'moscow'
    assert normalize_city('спб') == 'saint-petersburg'
    assert normalize_city('Питер') == 'saint-petersburg'
    assert normalize_city('Екб') == 'yekaterinburg'
    assert normalize_city('Иннополис') == 'innopolis'
    assert normalize_city('unknown-town') == 'unknown-town'

    assert city_label('moscow', 'en') == 'Moscow'
    assert city_label('moscow', 'ru') == 'Москва'
    assert city_label('moscow', 'kk') == 'Мәскеу'
    assert city_label('unknown-town', 'ru') == 'unknown-town'

    assert fmt_money(180000, 'RUB') == '180 000 ₽'
    assert format_vacancy_salary({'salary_min': 250000, 'salary_max': 380000, 'salary_currency': 'RUB'}) == '250–380k ₽'
    assert parse_min_salary('200k', default_country='ru') == 1_000_000  # 200k RUB * 5 KZT/RUB
    assert parse_min_salary('200k', default_country='kz') == 200_000
    assert parse_min_salary('200k₽') == 1_000_000
    assert parse_min_salary('200k руб') == 1_000_000

    assert source_name('hh', url='https://hh.ru/vacancy/1') == 'hh.ru'
    assert source_name('hh', url='https://hh.kz/vacancy/1') == 'hh.kz'
    assert source_name('hh', country='ru') == 'hh.ru'
    assert source_name('hh', country='kz') == 'hh.kz'
    assert source_name('hh') == 'hh.kz'


def test_ru_place_without_city_and_eligibility_labels() -> None:
    item_ru_no_city = {
        'location_country': 'RU',
        'location_city': None,
        'work_format': None,
        'is_remote': False,
        'eligibility': 'ru',
    }
    assert format_vacancy_place(item_ru_no_city, lang='en') == 'Russia'
    assert format_vacancy_place(item_ru_no_city, lang='ru') == 'Россия'
    assert format_vacancy_place(item_ru_no_city, lang='kk') == 'Ресей'
    assert format_vacancy_eligibility(item_ru_no_city, lang='en') == 'In Russia'
    assert format_vacancy_eligibility(item_ru_no_city, lang='ru') == 'В России'
    assert format_vacancy_eligibility(item_ru_no_city, lang='kk') == 'Ресейде'

    item_ru_listed = {'is_remote': True, 'eligibility': 'ru_listed'}
    assert format_vacancy_eligibility(item_ru_listed, lang='en') == 'Remote · Russia listed'
    assert format_vacancy_eligibility(item_ru_listed, lang='ru') == 'Удалённо · Россия в списке стран'
    assert format_vacancy_eligibility(item_ru_listed, lang='kk') == 'Қашықтан · Ресей тізімде'

    validate_eligibility_for_country('ru', 'ru')
    validate_eligibility_for_country('ru_listed', 'ru')
    validate_eligibility_for_country('worldwide', 'ru')
    with pytest.raises(ValueError, match='not valid for market RU'):
        validate_eligibility_for_country('kz', 'ru')
    with pytest.raises(ValueError, match='not valid for market KZ'):
        validate_eligibility_for_country('ru', 'kz')


def test_country_query_param_sent_only_for_ru_and_omitted_for_kz(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[httpx.Request] = []
    vacancies = _ru_vacancies()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == '/market/history':
            return httpx.Response(200, json=RU_HISTORY)
        if path == '/market/juniors':
            return httpx.Response(200, json=RU_JUNIORS)
        if path == '/market/salaries':
            return httpx.Response(200, json=RU_SALARIES)
        if path == '/market/companies':
            return httpx.Response(200, json={'country': 'RU', 'total': 1, 'items': [
                {'company': 'Yandex', 'open': 1, 'with_salary': 1, 'top_skills': ['python'], 'sources': ['hh']}]})
        if path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies, 'cities': RU_CITIES_META})
        if path == '/market/vacancies/match' and request.method == 'POST':
            return httpx.Response(200, json={
                'total': len(vacancies),
                'offset': 0,
                'counts': {'all': len(vacancies), 'exact': 1, 'one': 2, 'almost': 0, 'matched': len(vacancies)},
                'top_missing': [{'skill': 'pytorch', 'count': 1, 'only_missing': 1}],
                'cities': RU_CITIES_META,
                'items': [
                    {**vacancies[0], 'matched_skills': ['python', 'sql'], 'missing_skills': ['pytorch']},
                    {**vacancies[1], 'matched_skills': ['python', 'sql'], 'missing_skills': []},
                    {**vacancies[2], 'matched_skills': ['python', 'sql'], 'missing_skills': ['docker']},
                ],
            })
        return httpx.Response(404)

    _patch_env(monkeypatch, tmp_path, handler)

    # Default KZ omits country query parameter
    assert main_mod.main(['market']) == 0
    assert main_mod.main(['vacancies', '--limit', '5']) == 0
    assert seen
    assert all('country' not in req.url.params for req in seen)

    # RU sends country=RU across all market commands (both before and after subcommand)
    seen.clear()
    assert main_mod.main(['--country', 'ru', 'market']) == 0
    assert main_mod.main(['juniors', '--country', 'RU']) == 0
    assert main_mod.main(['vacancies', '--country', 'ru', '--city', 'москва', '--min-salary', '200k']) == 0
    assert main_mod.main(['salaries', 'ml', '--country', 'ru']) == 0
    assert main_mod.main(['skills', 'ml', '--country', 'ru']) == 0
    assert main_mod.main(['compare', 'ml', 'ds', '--country', 'ru']) == 0
    assert main_mod.main(['companies', 'ml', '--country', 'ru']) == 0
    assert main_mod.main(['cities', 'ml', '--country', 'ru']) == 0
    assert main_mod.main(['roi', 'ml', '--country', 'ru', '--skills', 'python, sql']) == 0
    assert main_mod.main(['me', '--country', 'ru', '--skills', 'python, sql']) == 0

    assert len(seen) >= 10
    for req in seen:
        if req.method == 'POST':
            assert json.loads(req.content).get('country') == 'RU'
        else:
            assert req.url.params.get('country') == 'RU'

    out = capsys.readouterr().out
    assert 'hh.ru' in out
    assert '₽' in out


def test_cli_cross_country_eligibility_rejected_and_export_uses_hh_ru(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    vacancies = _ru_vacancies()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies, 'cities': RU_CITIES_META})
        return httpx.Response(404)

    _patch_env(monkeypatch, tmp_path, handler)

    # Cross-country eligibility fails cleanly with exit code 2
    assert main_mod.main(['vacancies', '--country', 'ru', '--eligibility', 'kz']) == 2
    captured = capsys.readouterr()
    assert 'does not fit the market RU' in (captured.out + captured.err)

    # Export CSV & Markdown derive hh.ru from URL and render Russia without city
    csv_out = tmp_path / 'ru.csv'
    assert main_mod.main(['vacancies', '--country', 'ru', '-o', str(csv_out)]) == 0
    csv_text = csv_out.read_text(encoding='utf-8')
    assert 'hh.ru' in csv_text
    assert 'Russia · Office' in csv_text
    assert 'Moscow · Hybrid' in csv_text
    assert '250–380k ₽' in csv_text


def test_config_country_whoami_and_doctor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == '/market/history':
            return httpx.Response(200, json=RU_HISTORY)
        return httpx.Response(404)

    _patch_env(monkeypatch, tmp_path, handler)

    assert main_mod.main(['config', '--country', 'ru']) == 0
    capsys.readouterr()

    # Subsequent command without --country reads country="ru" from config.toml
    assert main_mod.main(['market']) == 0
    assert seen[-1].url.params.get('country') == 'RU'
    capsys.readouterr()

    assert main_mod.main(['whoami']) == 1
    who_out = capsys.readouterr().out
    assert 'Russia (RU)' in who_out

    assert main_mod.main(['doctor', '--json']) == 0
    doc_payload = json.loads(capsys.readouterr().out)
    assert doc_payload['config']['country'] == 'RU'
    assert seen[-1].url.params.get('country') == 'RU'


def test_saved_search_stores_country_and_legacy_defaults_to_kz(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.Request] = []
    vacancies = _ru_vacancies()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies, 'cities': RU_CITIES_META})
        if request.url.path == '/market/history':
            return httpx.Response(200, json=RU_HISTORY)
        return httpx.Response(404)

    _patch_env(monkeypatch, tmp_path, handler)

    # Save a Russia search
    assert main_mod.main(['search', 'save', 'ml-msk', '--country', 'ru', '--profession', 'ml', '--city', 'moscow']) == 0
    saved = load_searches(path=tmp_path / 'searches.json')
    assert saved['ml-msk']['country'] == 'ru'

    # Legacy search without country key
    save_search('da-legacy', {'profession': 'Data Analyst', 'place': 'country'}, path=tmp_path / 'searches.json')

    seen.clear()
    assert main_mod.main(['new', 'ml-msk']) == 0
    assert seen[-1].url.params.get('country') == 'RU'
    assert seen[-1].url.params.get('city') == 'moscow'

    seen.clear()
    assert main_mod.main(['new', 'da-legacy']) == 0
    assert 'country' not in seen[-1].url.params


def test_empty_ru_market_returns_clean_no_data_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/history':
            return httpx.Response(200, json={
                'updated': '2026-12-19',
                'snapshot': {'open': 0, 'country': 0, 'remote': 0, 'sources': {}},
                'series': [],
                'professions': [],
                'skills': [],
            })
        if request.url.path == '/market/juniors':
            return httpx.Response(200, json={
                'open': 0, 'junior': 0, 'in_country': 0, 'remote': 0,
                'experience': {'none': 0, 'one_to_three': 0},
                'professions': [], 'skills': [], 'salary': {'groups': []}, 'companies': [],
            })
        if request.url.path == '/market/vacancies':
            return httpx.Response(200, json={'total': 0, 'items': [], 'cities': []})
        return httpx.Response(404)

    _patch_env(monkeypatch, tmp_path, handler)

    assert main_mod.main(['market', '--country', 'ru']) == 0
    out_market = capsys.readouterr().out
    assert 'No market data for Russia (RU) yet' in out_market

    assert main_mod.main(['juniors', '--country', 'ru']) == 0
    out_jun = capsys.readouterr().out
    assert 'No market data for Russia (RU) yet' in out_jun

    assert main_mod.main(['vacancies', '--country', 'ru']) == 0
    out_vac = capsys.readouterr().out
    assert 'No market data for Russia (RU) yet' in out_vac


async def test_mcp_tools_support_country_ru_and_keep_kz_compatible() -> None:
    seen: list[httpx.Request] = []
    vacancies = _ru_vacancies()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if path == '/market/history':
            return httpx.Response(200, json=RU_HISTORY)
        if path == '/market/juniors':
            return httpx.Response(200, json=RU_JUNIORS)
        if path == '/market/salaries':
            return httpx.Response(200, json=RU_SALARIES)
        if path == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies, 'cities': RU_CITIES_META})
        if path == '/market/vacancies/match' and request.method == 'POST':
            return httpx.Response(200, json={
                'total': len(vacancies),
                'offset': 0,
                'counts': {'all': len(vacancies), 'exact': 1, 'one': 2, 'almost': 0, 'matched': len(vacancies)},
                'top_missing': [{'skill': 'pytorch', 'count': 1, 'only_missing': 1}],
                'cities': RU_CITIES_META,
                'items': [
                    {**vacancies[0], 'matched_skills': ['python', 'sql'], 'missing_skills': ['pytorch']},
                    {**vacancies[1], 'matched_skills': ['python', 'sql'], 'missing_skills': []},
                    {**vacancies[2], 'matched_skills': ['python', 'sql'], 'missing_skills': ['docker']},
                ],
            })
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    async with client:
        # Default KZ omits country param
        ov_kz = await tool_market_overview(client)
        assert ov_kz['country'] == 'KZ'
        assert 'country' not in seen[-1].url.params

        # RU sends country=RU across all 6 tools
        seen.clear()
        ov = await tool_market_overview(client, country='RU')
        assert ov['country'] == 'RU'
        assert ov['in_country'] == 980
        assert 'ru' not in ov
        assert 'kz' not in ov
        assert ov['sources']['hh.ru'] == 950

        vac = await tool_search_vacancies(client, profession='ml', city='moscow', eligibility='ru', country='ru')
        assert vac['country'] == 'RU'
        assert vac['page_aggregates']['sources']['hh.ru'] == 2

        sk = await tool_top_skills(client, profession='ml', country='RU')
        assert sk['country'] == 'RU'

        sal = await tool_salary_stats(client, profession='ml', country='RU')
        assert sal['country'] == 'RU'
        assert sal['groups'][0]['currency'] == 'RUB'

        cmp_res = await tool_compare_professions(client, professions=['ml', 'ds'], country='RU')
        assert cmp_res['country'] == 'RU'
        assert cmp_res['professions'][0]['sources']['hh.ru'] == 950

        match = await tool_match_skills_to_vacancies(
            client, skills=['python', 'sql'], profession='ml', country='RU', missing_max=1,
        )
        assert match['country'] == 'RU'
        assert match['page_aggregates']['sources']['hh.ru'] == 2

        assert seen
        for req in seen:
            if req.method == 'POST':
                assert json.loads(req.content).get('country') == 'RU'
            else:
                assert req.url.params.get('country') == 'RU'

    # Server wrapper surfaces cross-country eligibility as structured error dict
    class _StubMCP:
        def __init__(self, name: str, instructions: str = '') -> None:
            self.tools: dict[str, Any] = {}

        def tool(self, *, name: str, description: str = '') -> Any:
            def dec(fn: Any) -> Any:
                self.tools[name] = fn
                return fn
            return dec

    server = create_mcp_server(
        client_factory=lambda: CareerFlowClient(transport=httpx.MockTransport(handler), retries=0),
        fastmcp_cls=_StubMCP,
    )
    err_res = await server.tools['search_vacancies'](country='RU', eligibility='kz')
    assert 'error' in err_res
    assert 'RU' in err_res['error']


@pytest.mark.parametrize('size', [(120, 32), (100, 32)])
async def test_tui_country_toggle_and_dynamic_ru_cities(
    monkeypatch: pytest.MonkeyPatch, size: tuple[int, int]
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    vacancies = _ru_vacancies()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        p = request.url.path
        if p == '/market/history':
            return httpx.Response(200, json=RU_HISTORY)
        if p == '/market/juniors':
            return httpx.Response(200, json=RU_JUNIORS)
        if p == '/market/vacancies':
            return httpx.Response(200, json={'total': len(vacancies), 'items': vacancies, 'cities': RU_CITIES_META})
        return httpx.Response(404)

    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    app = CareerFlowApp(
        client=client,
        show_splash=False,
        config=UserConfig(lang='en', country='kz'),
        skip_update_check=True,
    )

    async with app.run_test(size=size) as pilot:
        await pilot.pause(0.25)
        assert str(app.query_one('#hud-country-btn', Button).label) == 'KZ'
        assert str(app.query_one('#mf-place-kz', Button).label) == 'KZ'
        assert all('country' not in req.url.params for req in seen)

        # Press `g` to switch market KZ -> RU
        seen.clear()
        await pilot.press('g')
        await pilot.pause(0.25)
        assert app._country == 'ru'
        assert str(app.query_one('#hud-country-btn', Button).label) == 'RU'
        assert str(app.query_one('#mf-place-kz', Button).label) == 'RU'
        assert str(app.query_one('#vf-place-kz', Button).label) == 'RU'
        assert any(req.url.path == '/market/history' and req.url.params.get('country') == 'RU' for req in seen)
        assert any(req.url.path == '/market/juniors' and req.url.params.get('country') == 'RU' for req in seen)

        # Open Vacancies tab and verify `c` cycles dynamic RU cities returned by API
        seen.clear()
        await pilot.press('3')
        await pilot.pause(0.25)
        vac_reqs = [req for req in seen if req.url.path == '/market/vacancies']
        assert vac_reqs and vac_reqs[-1].url.params.get('country') == 'RU'
        assert app._vac_api_cities == ['moscow', 'saint-petersburg', 'kazan', 'innopolis']

        table = app.query_one('#vac-table', DataTable)
        assert table.row_count == 3
        detail = str(app.query_one('#vac-detail-body', Static).render())
        assert 'hh.ru' in detail

        await pilot.press('c')
        await pilot.pause(0.25)
        assert app._vac_city == 'moscow'
        assert 'Moscow' in str(app.query_one('#vf-city-btn', Button).label)
        assert seen[-1].url.params.get('city') == 'moscow'
        assert seen[-1].url.params.get('country') == 'RU'

        await pilot.press('c')
        await pilot.pause(0.25)
        assert app._vac_city == 'saint-petersburg'
        assert seen[-1].url.params.get('city') == 'saint-petersburg'
