"""CareerFlow multi-zone pixel TUI powered by Textual and careerflow.live."""
import asyncio
import contextlib
import dataclasses
import webbrowser
from typing import ClassVar

from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.events import Key, Resize
from textual.widgets import Button, ContentSwitcher, DataTable, Footer, Input, Static

from careerflow_cli.api import VACANCY_LEVELS, ApiError, site_url
from careerflow_cli.auth_store import clear_token
from careerflow_cli.charts import TEXT_MUTED, fmt_count
from careerflow_cli.config import LANGS, normalize_country, save_config
from careerflow_cli.i18n import country_market_label, country_short, format_api_error, tr, tr_ui
from careerflow_cli.professions import profession_slug
from careerflow_cli.tui_applications import ApplicationsTab
from careerflow_cli.tui_common import PRESETS, VAC_SORTS, _kpi_markup
from careerflow_cli.tui_juniors import JuniorsTab
from careerflow_cli.tui_market import MarketTab
from careerflow_cli.tui_match import MatchTab
from careerflow_cli.tui_screens import HelpScreen, LoginScreen, SkillPickerScreen, SkillScreen, SplashScreen
from careerflow_cli.tui_vacancies import VacanciesTab
from careerflow_cli.update_check import check_for_update, update_check_disabled

# The footer shows the keys in the language of the screen (action -> key in i18n `keys`).
_FOOTER_KEYS = {
    'focus_search': 'search', 'open_selected': 'open', 'pick_profession': 'role', 'cycle_city': 'city', 'cycle_format': 'format',
    'cycle_source': 'source', 'toggle_ready_only': 'ready', 'pick_saved_search': 'saved', 'view_vacancies': 'vacancies', 'pick_skill': 'skill',
    'track_vacancy': 'track', 'mark_step_done': 'done', 'unmark_step_done': 'undo', 'toggle_experience': 'exp',
    'open_telegram': 'telegram', 'open_account': 'login', 'run_update': 'update', 'toggle_country': 'country',
    'cycle_lang': 'lang', 'show_help': 'help', 'refresh_data': 'refresh', 'quit': 'quit',
}

SPLASH_SECONDS = 0.85  # how long the logo stays once the numbers are here; any key closes it earlier


class Ticker(Static):
    """The numbers of the market in the header: as many as fit beside the tabs."""

    def on_resize(self) -> None:
        app = self.app
        if isinstance(app, CareerFlowApp) and app.is_mounted:
            app._render_ticker()


class TabPanes(ContentSwitcher):
    """The open tab. Its panels have their new size here, which the app itself is told about too early to draw to."""

    def on_resize(self) -> None:
        app = self.app
        if isinstance(app, CareerFlowApp):
            app.redraw_after_resize()


class CareerFlowApp(MarketTab, JuniorsTab, VacanciesTab, MatchTab, ApplicationsTab):
    """Multi-zone CareerFlow terminal dashboard."""

    CSS_PATH = 'styles.tcss'
    TITLE = 'CareerFlow Terminal'
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding('1', 'switch_tab("pane-market")', 'Market', show=False),
        Binding('2', 'switch_tab("pane-juniors")', 'Juniors', show=False),
        Binding('3', 'switch_tab("pane-vacancies")', 'Vacancies', show=False),
        Binding('4', 'switch_tab("pane-match")', 'Match', show=False),
        Binding('5', 'switch_tab("pane-applications")', 'Apps', show=False),
        Binding('j', 'cursor_down', 'Down', show=False),
        Binding('k', 'cursor_up', 'Up', show=False),
        # A narrow footer is cut on the right, and these two help everybody.
        Binding('question_mark', 'show_help', 'Help'),
        Binding('q', 'quit', 'Quit'),
        Binding('slash', 'focus_search', 'Search'),
        Binding('o', 'open_selected', 'Open URL'),
        Binding('p', 'pick_profession', 'Role'),
        Binding('c', 'cycle_city', 'City'),
        Binding('w', 'cycle_format', 'Format'),
        Binding('s', 'cycle_source', 'Source'),
        Binding('f', 'toggle_ready_only', 'Ready ≤1'),
        Binding('S', 'pick_saved_search', 'Saved'),
        Binding('v', 'view_vacancies', 'Vacancies'),
        Binding('n', 'pick_skill', 'Skill'),
        Binding('a', 'track_vacancy', 'Track'),
        Binding('d', 'mark_step_done', 'Done'),
        Binding('D', 'unmark_step_done', 'Undo step', show=False),
        Binding('e', 'toggle_experience', '1-3 yrs'),
        Binding('t', 'open_telegram', 'Telegram'),
        Binding('u', 'open_account', 'Login'),
        Binding('U', 'run_update', 'Update', show=False),
        Binding('g', 'toggle_country', 'Market'),
        Binding('l', 'cycle_lang', 'Lang'),
        Binding('r', 'refresh_data', 'Refresh'),
    ]

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in {'toggle_experience', 'open_telegram'}:
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-juniors'
        if action == 'track_vacancy':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-vacancies'
        if action in {'pick_profession', 'cycle_source', 'cycle_city', 'cycle_format', 'toggle_ready_only', 'pick_saved_search'}:
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-vacancies'
        if action == 'view_vacancies':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane in {'pane-match', 'pane-market', 'pane-juniors'}
        if action == 'mark_step_done':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-match' and self.client.is_authenticated and bool(self._match_open_steps)
        if action == 'unmark_step_done':
            try:
                pane = self._base().query_one('#switcher', ContentSwitcher).current
            except (NoMatches, IndexError):
                return False
            return pane == 'pane-match' and self.client.is_authenticated and bool(self._match_learned_steps)
        if action == 'run_update':
            return bool(self._available_update)
        return True

    def compose(self) -> ComposeResult:
        with Horizontal(id='hud'):
            yield Static('[bold #FAFAFA]▀▄ CF[/]  CAREERFLOW', id='hud-brand')
            yield Button(country_short(self._country, self._lang), id='hud-country-btn')
            with Horizontal(id='hud-tabs'):
                yield Button('[1] MARKET', id='tab-market', classes='tab-btn -selected')
                yield Button('[2] JUNIORS', id='tab-juniors', classes='tab-btn')
                yield Button('[3] VACANCIES', id='tab-vacancies', classes='tab-btn')
                yield Button('[4] MATCH', id='tab-match', classes='tab-btn')
                yield Button('[5] APPS', id='tab-applications', classes='tab-btn')
            yield Ticker(id='hud-ticker')

        with TabPanes(initial=self._initial_tab, id='switcher'):
            # ─── TAB 1: MARKET ────────────────────────────────────────
            with Container(id='pane-market', classes='tab-pane'):
                with Horizontal(classes='split-h'):
                    with Vertical(id='market-prof-zone', classes='zone col-left-narrow') as prof_zone:
                        prof_zone.border_title = 'PROFESSIONS'
                        yield Input(placeholder='Filter professions... (Esc to leave)', id='market-prof-search', classes='flat')
                        yield DataTable(id='market-prof-table', cursor_type='row')
                    with Vertical(classes='col-right-wide'):
                        with Horizontal(classes='toolbar'):
                            yield Button('All places', id='mf-place-all', classes='pill -selected')
                            yield Button('KZ', id='mf-place-kz', classes='pill')
                            yield Button('Remote', id='mf-place-remote', classes='pill')
                            yield Button('Junior', id='mf-level-junior', classes='pill')
                        with Horizontal(classes='kpi-row'):
                            yield Static(_kpi_markup('Open now', '—'), id='kpi-open', classes='kpi-tile')
                            yield Static(_kpi_markup('In KZ', '—'), id='kpi-kz', classes='kpi-tile')
                            yield Static(_kpi_markup('Remote', '—'), id='kpi-remote', classes='kpi-tile')
                            yield Static(_kpi_markup('Median / mo', '—'), id='kpi-salary', classes='kpi-tile kpi-tile-last')
                        with Container(id='market-trend-zone', classes='zone') as trend_zone:
                            trend_zone.border_title = tr_ui(self._lang)['chart']
                            yield Static(id='market-trend-chart')
                        with Horizontal(id='market-bottom'):
                            with VerticalScroll(id='market-skills-zone', classes='zone col-half-l') as skills_zone:
                                skills_zone.border_title = 'TOP SKILLS'
                                yield Static(id='market-skills-bars')
                            with VerticalScroll(id='market-sources-zone', classes='zone col-half-r') as src_zone:
                                src_zone.border_title = 'SOURCES & SALARIES'
                                yield Static(id='market-sources-body')

            # ─── TAB 2: JUNIORS ───────────────────────────────────────
            with Container(id='pane-juniors', classes='tab-pane'):
                with Horizontal(classes='toolbar'):
                    yield Button('Juniors only', id='jf-junior', classes='pill -selected')
                    yield Button('Plus 1-3 yrs', id='jf-1-3', classes='pill')
                    yield Button('Telegram (t)', id='jf-telegram', classes='pill pill-muted')
                with Horizontal(classes='kpi-row'):
                    yield Static(_kpi_markup('Open to juniors', '—'), id='jkpi-open', classes='kpi-tile')
                    yield Static(_kpi_markup('In KZ', '—'), id='jkpi-kz', classes='kpi-tile')
                    yield Static(_kpi_markup('Remote', '—'), id='jkpi-remote', classes='kpi-tile')
                    yield Static(_kpi_markup('1-3 yrs on hh.kz', '—'), id='jkpi-1-3', classes='kpi-tile kpi-tile-last')
                with Horizontal(classes='split-h'):
                    with Vertical(id='juniors-prof-zone', classes='zone col-half-l') as jprof_zone:
                        jprof_zone.border_title = 'WHERE ENTRY IS EASIER'
                        yield DataTable(id='juniors-prof-table', cursor_type='row')
                    with Vertical(classes='col-half-r'):
                        with VerticalScroll(id='juniors-skills-zone', classes='zone') as jskills_zone:
                            jskills_zone.border_title = 'JUNIOR SKILLS'
                            yield Static(id='juniors-skills-bars')
                        with VerticalScroll(id='juniors-meta-zone', classes='zone') as jmeta_zone:
                            jmeta_zone.border_title = 'SALARIES & EMPLOYERS'
                            yield Static(id='juniors-meta-body')

            # ─── TAB 3: VACANCIES ─────────────────────────────────────
            with Container(id='pane-vacancies', classes='tab-pane'):
                with Horizontal(classes='toolbar toolbar-tight'):
                    yield Input(placeholder='Search vacancies via server... (Enter / Esc)', id='vac-search', classes='flat')
                    yield Button('Load more', id='vac-more-btn', classes='pill')
                with Horizontal(classes='toolbar toolbar-tight'):
                    yield Button('Role: All (p)', id='vf-prof-clear', classes='pill pill-muted')
                    yield Button('✕', id='vf-prof-reset', classes='pill -hidden')
                    yield Button('City: All (c)', id='vf-city-btn', classes='pill pill-muted')
                    yield Button('Format: All (w)', id='vf-format-btn', classes='pill pill-muted')
                    yield Button('Source: All (s)', id='vf-source-btn', classes='pill pill-muted')
                    yield Button('Sort: Date', id='vf-sort-btn', classes='pill pill-muted')
                    yield Button('Saved (S)', id='vf-saved-btn', classes='pill pill-muted')
                with Horizontal(classes='toolbar'):
                    yield Button('All', id='vf-place-all', classes='pill -selected')
                    yield Button('KZ', id='vf-place-kz', classes='pill')
                    yield Button('Remote', id='vf-place-remote', classes='pill')
                    yield Button('Junior', id='vf-level-junior', classes='pill')
                    yield Button('With salary', id='vf-salary-only', classes='pill')
                    yield Button('Ready ≤1 (f)', id='vf-ready-only', classes='pill')
                with Horizontal(classes='split-h'):
                    with Vertical(id='vac-list-zone', classes='zone col-vac-list') as vlist_zone:
                        vlist_zone.border_title = 'OPEN VACANCIES'
                        yield DataTable(id='vac-table', cursor_type='row')
                    with VerticalScroll(id='vac-detail-zone', classes='zone col-vac-detail') as vdet_zone:
                        vdet_zone.border_title = 'POSTING INSPECTOR'
                        yield Static(id='vac-detail-body')
                        yield Button('Add to applications (a)', id='vac-track-btn', classes='action-btn action-btn-primary')
                        yield Button('Open original posting (o)', id='vac-open-btn', classes='action-btn')

            # ─── TAB 4: MATCH ─────────────────────────────────────────
            with Container(id='pane-match', classes='tab-pane'):
                with Horizontal(classes='toolbar'):
                    yield Input(
                        value=', '.join(self._saved_skills),
                        placeholder='Your skills, comma-separated... (Esc to leave)',
                        id='match-input',
                        classes='flat',
                    )
                    yield Button('Match', id='match-run-btn', classes='pill pill-primary')
                    yield Button('Data', id='preset-data', classes='pill')
                    yield Button('Backend', id='preset-backend', classes='pill')
                    yield Button('Frontend', id='preset-frontend', classes='pill')
                    yield Button('QA', id='preset-qa', classes='pill')
                with Horizontal(classes='split-h'):
                    with Vertical(id='match-rank-zone', classes='zone col-half-l') as mrank_zone:
                        mrank_zone.border_title = 'RANKED PROFESSIONS'
                        yield DataTable(id='match-table', cursor_type='row')
                    with VerticalScroll(id='match-gap-zone', classes='zone col-half-r') as mgap_zone:
                        mgap_zone.border_title = 'LEARNING PLAN'
                        yield Static(str(tr(self._lang)['match_hint']), id='match-gap-body')
                        yield Button('Mark done (d)', id='match-done-btn', classes='action-btn -hidden')
                        yield Button('View vacancies (v)', id='match-vac-btn', classes='action-btn action-btn-primary -hidden')

            # ─── TAB 5: APPLICATIONS ──────────────────────────────────
            with Container(id='pane-applications', classes='tab-pane'):
                with Horizontal(classes='toolbar'):
                    yield Button('All', id='af-all', classes='pill -selected')
                    yield Button('Applied', id='af-applied', classes='pill')
                    yield Button('Interview', id='af-interview', classes='pill')
                    yield Button('Offer', id='af-offer', classes='pill')
                    yield Button('Rejected', id='af-rejected', classes='pill')
                    yield Button('No reply', id='af-no_response', classes='pill')
                    yield Button('Sign out', id='apps-logout-btn', classes='pill pill-muted -hidden')
                with Horizontal(classes='kpi-row'):
                    yield Static(_kpi_markup('Tracked', '—'), id='akpi-total', classes='kpi-tile')
                    yield Static(_kpi_markup('Interviews', '—'), id='akpi-interviews', classes='kpi-tile')
                    yield Static(_kpi_markup('Offers', '—'), id='akpi-offers', classes='kpi-tile')
                    yield Static(_kpi_markup('Answer rate', '—'), id='akpi-rate', classes='kpi-tile kpi-tile-last')
                with Horizontal(classes='split-h'):
                    with Vertical(id='apps-list-zone', classes='zone col-vac-list') as alist_zone:
                        alist_zone.border_title = 'APPLICATIONS'
                        yield DataTable(id='apps-table', cursor_type='row')
                    with VerticalScroll(id='apps-detail-zone', classes='zone col-vac-detail') as adet_zone:
                        adet_zone.border_title = 'APPLICATION INSPECTOR'
                        yield Static(str(tr(self._lang)['apps_signed_out']), id='apps-detail-body')
                        yield Button('Sign in to CareerFlow (u)', id='apps-login-btn', classes='action-btn action-btn-primary')
                        with Vertical(id='apps-status-bar', classes='-hidden'):
                            with Horizontal(classes='apps-status-row'):
                                yield Button('Applied', id='ast-applied', classes='pill')
                                yield Button('Interview', id='ast-interview', classes='pill')
                                yield Button('Offer', id='ast-offer', classes='pill')
                            with Horizontal(classes='apps-status-row'):
                                yield Button('Rejected', id='ast-rejected', classes='pill')
                                yield Button('No reply', id='ast-no_response', classes='pill')
                        yield Button('Open original posting (o)', id='apps-open-btn', classes='action-btn -hidden')

        yield Static('', id='update-banner', classes='-hidden')
        yield Footer(show_command_palette=False)

    def on_mount(self) -> None:
        self._init_tables()
        self._apply_responsive(self.size.width, self.size.height)
        self._apply_language_labels()
        self._sync_default_place_pills()
        if self._show_splash:
            self._splash = SplashScreen(country=self._country)
            self.push_screen(self._splash)
        # The arrows and Enter work on the table from the start, and not on the first button, which changes the market.
        self._active_table().focus()
        self._load_initial()
        self._run_update_check()

    async def on_unmount(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def on_resize(self, event: Resize) -> None:
        self._apply_responsive(event.size.width, event.size.height)

    def _apply_responsive(self, width: int, height: int) -> None:
        self._width = width  # `self.size` is still the previous one while a resize is handled
        self._narrow = width < 120
        self._tiny = width < 84
        self._short = height < 36
        base = self._base()
        base.set_class(self._narrow, '-narrow')
        base.set_class(self._tiny, '-tiny')
        base.set_class(self._short, '-short')
        if self.is_mounted:
            self._update_hud_chrome()
            self._update_vac_filter_pills()
            self._render_ticker()

    def redraw_after_resize(self) -> None:
        """The charts and the tables are drawn to the size of their panels, which is known after the layout."""
        if self.is_mounted:
            self.call_after_refresh(self._redraw_pane)

    def _redraw_pane(self) -> None:
        """Draw the open tab again from the data it already has: after a resize, a tab switch or a change of language."""
        pane = self._base().query_one('#switcher', ContentSwitcher).current
        if pane == 'pane-market':
            if self._all_professions:
                self._populate_professions_table()
            if self._latest_history is not None:
                self._render_market_data(self._latest_history, self._latest_salary)
        elif pane == 'pane-juniors' and self._latest_juniors is not None:
            self._render_juniors_data(self._latest_juniors)
        elif pane == 'pane-vacancies' and self._vac_items:
            self._render_vacancies_table()
        elif pane == 'pane-match' and self._match_result is not None:
            self._populate_match_table()
            if self._match_selected_prof:
                self._render_match_plan(self._match_selected_prof)
        elif pane == 'pane-applications' and self._apps_loaded:
            self._render_applications()

    def _update_hud_chrome(self) -> None:
        base = self._base()
        strings = tr(self._lang)
        tabs_dict = strings['tabs_short'] if self._narrow else strings['tabs']
        assert isinstance(tabs_dict, dict)
        compact_brand = self._narrow or self._width < 136
        brand = '[bold #FAFAFA]▀▄ CF[/]' if compact_brand else '[bold #FAFAFA]▀▄ CF[/]  CAREERFLOW'
        brand_widget = base.query_one('#hud-brand', Static)
        brand_widget.update(brand)
        for btn_id, key in (
            ('tab-market', 'market'),
            ('tab-juniors', 'juniors'),
            ('tab-vacancies', 'vacancies'),
            ('tab-match', 'match'),
            ('tab-applications', 'applications'),
        ):
            num = ('market', 'juniors', 'vacancies', 'match', 'applications').index(key) + 1
            btn = base.query_one(f'#{btn_id}', Button)
            new_label = f'[{num}]' if self._width < 64 else f'[{num}]{tabs_dict[key]}' if self._narrow else f'[{num}] {tabs_dict[key]}'
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)
        self._update_vac_ready_pill()
        self._render_ticker()

    def _apply_footer_labels(self) -> None:
        keys = tr(self._lang)['keys']
        assert isinstance(keys, dict)
        bindings = self._bindings.key_to_bindings
        for key, bound in bindings.items():
            bindings[key] = [
                dataclasses.replace(item, description=str(keys[_FOOTER_KEYS[item.action]])) if item.action in _FOOTER_KEYS else item
                for item in bound
            ]
        self.refresh_bindings()

    def _apply_language_labels(self) -> None:
        strings = tr(self._lang)
        zones = strings['zones']
        assert isinstance(zones, dict)
        self._update_hud_chrome()
        self._apply_footer_labels()
        self._show_loading()
        if self._vac_selected is None:
            self.query_one('#vac-detail-body', Static).update(Text(tr_ui(self._lang)['pick'], style=TEXT_MUTED))
            self.query_one('#vac-list-zone', Vertical).border_title = tr_ui(self._lang)['vacancies']
        self.query_one('#market-prof-zone', Vertical).border_title = str(zones['professions'])
        self.query_one('#market-skills-zone', VerticalScroll).border_title = str(zones['skills'])
        self.query_one('#market-sources-zone', VerticalScroll).border_title = str(zones['sources'])
        self.query_one('#juniors-prof-zone', Vertical).border_title = str(zones['juniors_prof'])
        self.query_one('#juniors-skills-zone', VerticalScroll).border_title = str(zones['juniors_skills'])
        self.query_one('#juniors-meta-zone', VerticalScroll).border_title = str(zones['juniors_meta'])
        self.query_one('#vac-detail-zone', VerticalScroll).border_title = str(zones['vac_detail'])
        self.query_one('#match-rank-zone', Vertical).border_title = str(zones['match_rank'])
        self.query_one('#match-gap-zone', VerticalScroll).border_title = str(zones['match_gap'])
        self.query_one('#apps-list-zone', Vertical).border_title = str(zones['apps_list'])
        self.query_one('#apps-detail-zone', VerticalScroll).border_title = str(zones['apps_detail'])

        self.query_one('#market-prof-search', Input).placeholder = str(strings['prof_placeholder'])
        self.query_one('#vac-search', Input).placeholder = str(strings['vac_placeholder'])
        self.query_one('#match-input', Input).placeholder = str(strings['match_placeholder'])
        for btn_id, key in (
            ('#match-run-btn', 'match_btn'),
            ('#mf-place-all', 'all_places'),
            ('#mf-place-remote', 'remote'),
            ('#mf-level-junior', 'junior'),
            ('#jf-junior', 'juniors_only'),
            ('#jf-1-3', 'plus_1_3'),
            ('#jf-telegram', 'telegram_btn'),
            ('#vf-place-all', 'all_places'),
            ('#vf-place-remote', 'remote'),
            ('#vf-level-junior', 'junior'),
            ('#vf-salary-only', 'salary_only'),
            ('#vf-saved-btn', 'saved_btn'),
            ('#vac-more-btn', 'load_more'),
            ('#vac-track-btn', 'track_btn'),
            ('#vac-open-btn', 'open_btn'),
            ('#apps-open-btn', 'open_btn'),
            ('#apps-login-btn', 'login_btn'),
            ('#apps-logout-btn', 'logout_btn'),
        ):
            btn = self.query_one(btn_id, Button)
            new_label = str(strings[key])
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)
        self._update_country_chrome()
        self._update_match_vac_btn()
        self._update_match_done_btn()
        self._sync_apps_auth_ui()
        if not self._apps_loaded:
            compact_kpi = self._short or self._narrow
            self.query_one('#akpi-total', Static).update(_kpi_markup(str(strings['apps_total']), '—', compact=compact_kpi))
            self.query_one('#akpi-interviews', Static).update(_kpi_markup(str(strings['apps_interviews']), '—', compact=compact_kpi))
            self.query_one('#akpi-offers', Static).update(_kpi_markup(str(strings['apps_offers']), '—', compact=compact_kpi))
            self.query_one('#akpi-rate', Static).update(_kpi_markup(str(strings['apps_answer_rate']), '—', compact=compact_kpi))
        for suffix, key in (
            ('all', 'apps_all'),
            ('applied', 'apps_applied'),
            ('interview', 'apps_interview'),
            ('offer', 'apps_offer'),
            ('rejected', 'apps_rejected'),
            ('no_response', 'apps_no_response'),
        ):
            new_label = str(strings[key])
            af_btn = self.query_one(f'#af-{suffix}', Button)
            if str(af_btn.label) != new_label:
                af_btn.label = new_label
                af_btn.refresh(layout=True)
            if suffix != 'all':
                ast_btn = self.query_one(f'#ast-{suffix}', Button)
                if str(ast_btn.label) != new_label:
                    ast_btn.label = new_label
                    ast_btn.refresh(layout=True)
        self._update_vac_prof_pill()
        self._update_vac_city_pill()
        self._update_vac_format_pill()
        self._update_vac_level_pill()
        self._update_vac_source_pill()
        self._update_vac_ready_pill()
        self._update_vac_sort_pill()
        self._update_table_headers()
        self._render_update_banner()

    def _update_country_chrome(self) -> None:
        base = self._base()
        label = country_short(self._country, self._lang)
        for btn_id in ('#hud-country-btn', '#mf-place-kz', '#vf-place-kz'):
            with contextlib.suppress(NoMatches):
                btn = base.query_one(btn_id, Button)
                if str(btn.label) != label:
                    btn.label = label
                    btn.refresh(layout=True)

    @work(exclusive=True, group='update-check')
    async def _run_update_check(self) -> None:
        if self._skip_update_check or update_check_disabled():
            return
        latest = await check_for_update()
        if latest:
            self._available_update = latest
            self._render_update_banner()
            self.refresh_bindings()

    def action_run_update(self) -> None:
        if self._available_update:
            self.exit(('update', self._available_update))

    def _init_tables(self) -> None:
        for selector, key in (
            ('#market-prof-table', 'market_prof'),
            ('#juniors-prof-table', 'juniors_prof'),
            ('#vac-table', 'vac'),
            ('#match-table', 'match'),
            ('#apps-table', 'apps'),
        ):
            table = self.query_one(selector, DataTable)
            table.cursor_foreground_priority = 'renderable'  # the row under the cursor keeps the colours of its bars
            self._start_table(table, key)

    def _update_table_headers(self) -> None:
        tables = tr(self._lang)['tables']
        assert isinstance(tables, dict)
        for table_id, key in (
            ('#market-prof-table', 'market_prof'),
            ('#juniors-prof-table', 'juniors_prof'),
            ('#vac-table', 'vac'),
            ('#match-table', 'match'),
            ('#apps-table', 'apps'),
        ):
            with contextlib.suppress(NoMatches):
                tbl = self._base().query_one(table_id, DataTable)
                labels = tables[key]
                changed = False
                for col in tbl.ordered_columns:
                    label = str(labels[int(str(col.key.value))])
                    if str(col.label) != label:
                        col.label = Text(label, justify=col.label.justify)
                        changed = True
                if changed:
                    tbl.refresh(layout=True)

    # ─── Key handling (Esc leaves Input cleanly!) ─────────────────────
    def on_key(self, event: Key) -> None:
        if event.key == 'escape' and isinstance(self.focused, Input):
            event.stop()
            self._active_table().focus()

    # ─── Navigation & global bindings ─────────────────────────────────
    def action_switch_tab(self, pane_id: str, *, skip_vac_autoload: bool = False) -> None:
        switcher = self.query_one('#switcher', ContentSwitcher)
        switcher.current = pane_id
        mapping = {
            'pane-market': 'tab-market',
            'pane-juniors': 'tab-juniors',
            'pane-vacancies': 'tab-vacancies',
            'pane-match': 'tab-match',
            'pane-applications': 'tab-applications',
        }
        for pid, btn_id in mapping.items():
            self.query_one(f'#{btn_id}', Button).set_class(pid == pane_id, '-selected')
        self.refresh_bindings()
        if pane_id == 'pane-vacancies':
            if not self._saved_skills and self.client.is_authenticated and not self._profile_skills_checked:
                self._load_profile_skills_for_match(auto_run_match=False)
            if self.client.is_authenticated and not self._apps_loaded and not self._applied_map_checked:
                self._prefetch_applied_map()
            if not self._vac_items and not skip_vac_autoload:
                self._load_vacancies(reset=True)
        if pane_id == 'pane-match':
            if self._saved_skills and self._match_result is None:
                self._run_match(', '.join(self._saved_skills))
            elif not self._saved_skills and self.client.is_authenticated and not self._profile_skills_checked:
                self._load_profile_skills_for_match()
        if pane_id == 'pane-applications':
            self._load_applications(fresh=not self._apps_loaded)
        self._active_table().focus()
        self.call_after_refresh(self._redraw_pane)

    def action_cursor_down(self) -> None:
        if isinstance(self.focused, Input):
            return
        self._active_table().action_cursor_down()

    def action_cursor_up(self) -> None:
        if isinstance(self.focused, Input):
            return
        self._active_table().action_cursor_up()

    def action_focus_search(self) -> None:
        pane = self.query_one('#switcher', ContentSwitcher).current
        target = {
            'pane-market': '#market-prof-search',
            'pane-vacancies': '#vac-search',
            'pane-match': '#match-input',
        }.get(pane or '')
        if target:
            self.query_one(target, Input).focus()

    def action_show_help(self) -> None:
        if isinstance(self.focused, Input):
            return
        self.push_screen(HelpScreen(self._lang))

    def action_pick_skill(self) -> None:
        if not isinstance(self.focused, Input):
            self._pick_skill()

    @work(exclusive=True, group='skill')
    async def _pick_skill(self) -> None:
        while True:
            country = self._country
            try:
                skills = (await self.client.market_skills(country=country)).get('items') or []
            except ApiError as error:
                self.notify(format_api_error(error, self._lang, default_url=self.client.base_url), severity='error')
                return
            if country == self._country:
                break  # else the market was changed meanwhile, and this is the list of the other one
        if len(self.screen_stack) > 1:  # another window was opened while the list was loading
            return
        picked = await self.push_screen_wait(SkillPickerScreen(skills, lang=self._lang))
        if picked:
            self.push_screen(SkillScreen(self.client, picked, country=country, lang=self._lang))

    def action_toggle_country(self) -> None:
        if isinstance(self.focused, Input):
            return
        self._switch_country('ru' if self._country == 'kz' else 'kz')

    def _switch_country(self, target: str, *, notify: bool = True, reload_vacancies: bool = True) -> None:
        normalized = normalize_country(target)
        if normalized == self._country:
            return
        self._country = normalized
        self._vac_city = ''
        self._vac_api_cities = []
        self._selected_profession = None
        self._juniors_selected_prof = None
        self._vac_items = []
        self._vac_total = 0
        self._vac_selected = None
        self._latest_history = None
        self._latest_salary = None
        self._latest_juniors = None
        # Nothing of the other market stays on the screen, whether or not the new one answers.
        self._all_professions = []
        self._market_professions = []
        self._ticker_counts = (0, 0, '')
        self._match_result = None  # the match is made again for the new market when its tab is open
        self._populate_professions_table()
        self._base().query_one('#juniors-prof-table', DataTable).clear()
        self._render_vacancies_table()
        self._render_ticker()
        self._show_loading()
        self._update_country_chrome()
        self._update_vac_city_pill()
        self._update_vac_source_pill()
        if notify:
            self.notify(
                str(tr(self._lang)['market_switched']).format(
                    market=country_market_label(self._country, self._lang)
                )
            )
        self._load_initial()
        if reload_vacancies:
            with contextlib.suppress(NoMatches):
                if self.query_one('#switcher', ContentSwitcher).current == 'pane-vacancies':
                    self._load_vacancies(reset=True)
        with contextlib.suppress(NoMatches):
            if self.query_one('#switcher', ContentSwitcher).current == 'pane-match' and self._saved_skills:
                self._run_match(', '.join(self._saved_skills))

    def action_cycle_lang(self) -> None:
        if isinstance(self.focused, Input):
            return
        idx = (LANGS.index(self._lang) + 1) % len(LANGS)
        self._lang = LANGS[idx]
        self._config.lang = self._lang
        try:
            save_config(self._config)
        except OSError:
            pass
        self._apply_language_labels()
        self._redraw_pane()
        if self._match_result is not None and self._match_selected_prof:
            self._select_match_profession(self._match_selected_prof)
        self.notify(tr_ui(self._lang)['n_language'].format(lang=self._lang.upper()))

    def action_refresh_data(self) -> None:
        self.client.clear_cache()
        self.notify(tr_ui(self._lang)['n_refresh'])
        self._load_initial(fresh=True)
        pane = self.query_one('#switcher', ContentSwitcher).current
        if pane == 'pane-vacancies':
            self._load_vacancies(reset=True, fresh=True)
        elif pane == 'pane-applications':
            self._load_applications(fresh=True)

    def action_view_vacancies(self) -> None:
        if isinstance(self.focused, Input):
            return
        pane = self.query_one('#switcher', ContentSwitcher).current
        if pane == 'pane-match':
            if not self._match_selected_prof:
                self.notify(tr_ui(self._lang)['n_match_first'], severity='warning')
                return
            self._open_vacancies_for(self._match_selected_prof)
        elif pane == 'pane-market':
            self._open_vacancies_for(self._selected_profession)
        elif pane == 'pane-juniors':
            self._open_vacancies_for(self._juniors_selected_prof, level='junior')

    def action_open_account(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.client.is_authenticated:
            self.action_switch_tab('pane-applications')
        else:
            self._open_login_modal()

    def _open_login_modal(self) -> None:
        def _after_login(signed_in: bool | None) -> None:
            if not signed_in:
                return
            self._apps_loaded = False
            self._profile_skills_checked = False
            self._sync_apps_auth_ui()
            self.notify(tr_ui(self._lang)['n_signed_in'])
            self._load_applications(fresh=True)
            if self._match_result is not None and self._match_selected_prof:
                self._render_match_plan(self._match_selected_prof)
            if not self._saved_skills:
                self._load_profile_skills_for_match()

        self.push_screen(LoginScreen(self.client, lang=self._lang), callback=_after_login)

    @work(exclusive=True, group='tui-logout')
    async def _logout_from_tui(self) -> None:
        if self.client.is_authenticated:
            with contextlib.suppress(ApiError):
                await self.client.cli_auth_logout()
        clear_token(self.client.base_url)
        self.client.set_token(None)
        self._apps_loaded = False
        self._applied_map = {}
        self._applied_map_checked = False
        self._apps_items = []
        self._apps_summary = {}
        self._apps_selected = None
        self._sync_apps_auth_ui()
        self._load_applications(fresh=True)
        if self._match_result is not None and self._match_selected_prof:
            self._render_match_plan(self._match_selected_prof)
        self.notify(tr_ui(self._lang)['n_signed_out'])

    def action_open_selected(self) -> None:
        pane = self.query_one('#switcher', ContentSwitcher).current
        url: str | None = None
        if pane == 'pane-vacancies' and self._vac_selected:
            url = self._vac_selected.get('url')
        elif pane == 'pane-applications' and self._apps_selected:
            url = self._apps_selected.get('url')
        elif pane == 'pane-match' and self._match_primary_url:
            url = self._match_primary_url
        elif pane == 'pane-juniors':
            experience = '1-3' if self._juniors_experience == '1-3' else None
            url = site_url(self.client.base_url, '/juniors', self._country, experience=experience)
        elif pane == 'pane-market':
            if self._selected_profession:
                url = site_url(self.client.base_url, f'/professions/{profession_slug(self._selected_profession)}', self._country)
            else:
                url = site_url(self.client.base_url, '/market', self._country)
        if url:
            webbrowser.open(url)
            self.notify(tr_ui(self._lang)['n_opened'].format(url=url))

    # ─── Initial & Market loading ─────────────────────────────────────
    @work(exclusive=True, group='init')
    async def _load_initial(self, fresh: bool = False) -> None:
        market = self._country
        history, juniors = await asyncio.gather(
            self.client.market_history(
                place=self._market_place or None,
                level=self._market_level or None,
                country=self._country,
                fresh=fresh,
            ),
            self.client.market_juniors(
                experience=self._juniors_experience or None,
                country=self._country,
                fresh=fresh,
            ),
            return_exceptions=True,
        )
        if market != self._country:
            return
        # One half that did not load does not take the other one with it.
        errors = [answer for answer in (history, juniors) if isinstance(answer, BaseException)]
        for error in errors:
            if not isinstance(error, ApiError):
                raise error
        if isinstance(history, dict):
            self._all_professions = list(history.get('professions') or [])
            self._market_professions = list(self._all_professions)
            self._populate_professions_table()
            self._render_market_data(history, salary=None)
        if isinstance(juniors, dict):
            self._render_juniors_data(juniors)
        if errors and isinstance(errors[0], ApiError):
            self._show_loading(self._load_error_text(errors[0]))
        if not isinstance(history, dict):
            if self._splash and isinstance(errors[0], ApiError):
                err_text = format_api_error(errors[0], self._lang, default_url=self.client.base_url)
                self._splash.set_status(f'{err_text} · {tr_ui(self._lang)["splash"]}')
            return

        open_total = int((history.get('snapshot') or {}).get('open', 0))
        jun_total = int(juniors.get('junior', 0)) if isinstance(juniors, dict) else 0
        updated = str(history.get('updated') or '')
        self._ticker_counts = (open_total, jun_total, updated)
        self._render_ticker()

        if self._splash:
            self._splash.set_status(
                f'{fmt_count(open_total)} open · {fmt_count(jun_total)} junior · {self._country.upper()} · {tr_ui(self._lang)["splash"]}'
            )
            self.set_timer(SPLASH_SECONDS, self._dismiss_splash)

    def _dismiss_splash(self) -> None:
        if self._splash and self._splash.is_current:
            self._splash.dismiss(None)

    # ─── Event handlers ───────────────────────────────────────────────
    @on(Button.Pressed)
    def _on_button(self, event: Button.Pressed) -> None:
        bid = event.button.id or ''
        tab_map = {
            'tab-market': 'pane-market',
            'tab-juniors': 'pane-juniors',
            'tab-vacancies': 'pane-vacancies',
            'tab-match': 'pane-match',
            'tab-applications': 'pane-applications',
        }
        if bid in tab_map:
            self.action_switch_tab(tab_map[bid])
            return
        if bid == 'hud-country-btn':
            self.action_toggle_country()
            return

        if bid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
            self._market_place = {'mf-place-all': '', 'mf-place-kz': 'country', 'mf-place-remote': 'remote'}[bid]
            for pid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == bid, '-selected')
            self._active_table().focus()
            self._schedule_market_load(immediate=True, refresh_professions=True)
        elif bid == 'mf-level-junior':
            self._market_level = '' if self._market_level == 'junior' else 'junior'
            event.button.set_class(self._market_level == 'junior', '-selected')
            self._active_table().focus()
            self._schedule_market_load(immediate=True, refresh_professions=True)
        elif bid in ('jf-junior', 'jf-1-3'):
            self._juniors_experience = '' if bid == 'jf-junior' else '1-3'
            self.query_one('#jf-junior', Button).set_class(bid == 'jf-junior', '-selected')
            self.query_one('#jf-1-3', Button).set_class(bid == 'jf-1-3', '-selected')
            self._active_table().focus()
            self._load_juniors()
        elif bid == 'jf-telegram':
            self.action_open_telegram()
        elif bid == 'vf-prof-clear':
            self._open_profession_picker()
        elif bid == 'vf-prof-reset':
            self._vac_profession = None
            self._active_table().focus()
            self._update_vac_prof_pill()
            self._load_vacancies(reset=True)
        elif bid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
            self._vac_place = {'vf-place-all': '', 'vf-place-kz': 'country', 'vf-place-remote': 'remote'}[bid]
            for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == bid, '-selected')
            self._active_table().focus()
            self._load_vacancies(reset=True)
        elif bid == 'vf-level-junior':
            choices = ('', *VACANCY_LEVELS)
            idx = (choices.index(self._vac_level) + 1) % len(choices) if self._vac_level in choices else 0
            self._vac_level = choices[idx]
            self._update_vac_level_pill()
            self._active_table().focus()
            self._load_vacancies(reset=True)
        elif bid == 'vf-city-btn':
            self.action_cycle_city()
        elif bid == 'vf-format-btn':
            self.action_cycle_format()
        elif bid == 'vf-salary-only':
            self._vac_salary_only = not self._vac_salary_only
            event.button.set_class(self._vac_salary_only, '-selected')
            self._active_table().focus()
            self._load_vacancies(reset=True)
        elif bid == 'vf-ready-only':
            self.action_toggle_ready_only()
        elif bid == 'vf-saved-btn':
            self.action_pick_saved_search()
        elif bid == 'vf-source-btn':
            self.action_cycle_source()
        elif bid == 'vf-sort-btn':
            idx = (VAC_SORTS.index(self._vac_sort) + 1) % len(VAC_SORTS)
            self._vac_sort = VAC_SORTS[idx]
            self._update_vac_sort_pill()
            self._active_table().focus()
            self._load_vacancies(reset=True)
        elif bid == 'vac-more-btn':
            self._load_vacancies(reset=False)
        elif bid == 'vac-track-btn':
            self.action_track_vacancy()
        elif bid in ('vac-open-btn', 'apps-open-btn'):
            self.action_open_selected()
        elif bid == 'apps-login-btn':
            self._open_login_modal()
        elif bid == 'apps-logout-btn':
            self._logout_from_tui()
        elif bid.startswith('af-'):
            target_status = '' if bid == 'af-all' else bid[3:]
            self._apps_status_filter = target_status
            for suffix in ('all', 'applied', 'interview', 'offer', 'rejected', 'no_response'):
                self.query_one(f'#af-{suffix}', Button).set_class(f'af-{suffix}' == bid, '-selected')
            self._active_table().focus()
            self._render_applications()
        elif bid.startswith('ast-'):
            if self._apps_selected:
                self._update_application_status(str(self._apps_selected['id']), bid[4:])
        elif bid == 'match-run-btn':
            self._run_match(self.query_one('#match-input', Input).value)
        elif bid == 'match-done-btn':
            self.action_mark_step_done()
        elif bid == 'match-vac-btn':
            if self._match_selected_prof:
                self._open_vacancies_for(self._match_selected_prof)
        elif bid in PRESETS:
            inp = self.query_one('#match-input', Input)
            inp.value = PRESETS[bid]
            self._run_match(inp.value)
