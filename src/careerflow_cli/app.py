"""CareerFlow multi-zone pixel TUI powered by Textual and careerflow.live."""
import asyncio
import contextlib
import dataclasses
import time
import webbrowser
from typing import Any, ClassVar

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.events import Click, Key, Resize
from textual.screen import ModalScreen, Screen
from textual.timer import Timer
from textual.widgets import Button, ContentSwitcher, DataTable, Footer, Input, Static

from careerflow_cli import __version__
from careerflow_cli.api import (
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
    ApiError,
    CareerFlowClient,
    city_label,
    source_name,
)
from careerflow_cli.art import render_splash_logo
from careerflow_cli.auth_store import clear_token, save_token
from careerflow_cli.charts import (
    AMBER,
    GREEN,
    RED,
    TEXT,
    TEXT_MUTED,
    TEXT_SOFT,
    bar_line,
    fmt_count,
    fmt_money,
    fmt_signed,
    pixel_bars,
    pixel_line_chart,
    scale_label,
    share_limit,
    skill_label,
)
from careerflow_cli.config import LANGS, UserConfig, load_config, normalize_country, save_config
from careerflow_cli.export import (
    applied_status_for,
    build_applied_map,
    format_vacancy_age,
    format_vacancy_eligibility,
    format_vacancy_place,
    format_vacancy_salary,
    format_work_format,
    salary_sort_key,
)
from careerflow_cli.fit import compute_fit, fit_sort_key, normalize_skill
from careerflow_cli.i18n import (
    country_in_short,
    country_market_label,
    country_name,
    country_short,
    fmt_app_status,
    fmt_short_day,
    fmt_vacancies_gain,
    format_api_error,
    tr,
    tr_cli,
    tr_ui,
)
from careerflow_cli.personal import (
    STATUS_STYLES,
    default_device_name,
    extract_profile_skills,
    extract_roadmap,
    main_course,
    order_steps,
    step_dates,
)
from careerflow_cli.professions import ALIASES, PROFESSIONS, format_professions, local_profession, profession_slug
from careerflow_cli.searches import load_searches
from careerflow_cli.update_check import check_for_update, format_update_notice, update_check_disabled

ALL_PROFESSIONS = '__all__'
TELEGRAM_JUNIORS_URL = 'https://t.me/careerflow_live_bot?start=juniors'
PRESETS: dict[str, str] = {
    'preset-data': 'python, sql, pandas, power bi, statistics',
    'preset-backend': 'python, sql, fastapi, postgresql, docker, git',
    'preset-frontend': 'javascript, typescript, react, html, css, git',
    'preset-qa': 'manual testing, sql, postman, selenium, jira, git',
}
VAC_SORTS = ('date', 'salary', 'match')
TUI_CITIES = ('', 'astana', 'almaty', 'shymkent')
TUI_CITIES_BY_COUNTRY: dict[str, tuple[str, ...]] = {
    'kz': ('', 'astana', 'almaty', 'shymkent'),
    'ru': ('', 'moscow', 'saint-petersburg', 'novosibirsk', 'yekaterinburg', 'kazan'),
}


def _kpi_markup(label: str, value: str, sub: str = '', *, accent: str = TEXT, compact: bool = False) -> Text:
    out = Text()
    out.append(label + '\n', style=TEXT_MUTED)
    out.append(value, style=f'bold {accent}')
    if sub and not compact:
        out.append('\n' + sub, style=TEXT_SOFT)
    return out


def _money(amount: float, currency: str) -> str:
    return fmt_money(amount, currency).replace('KZT', '₸')


def _clip(text: str, width: int) -> Text:
    """A table cell cut to the width. Text, because a table reads square brackets in a plain string as markup."""
    return Text(text if len(text) <= width else text[:max(1, width - 1)].rstrip() + '…')


def _number(text: str, style: str = '') -> Text:
    """A table cell with a number: right-aligned, so that digits of the same rank stand under each other."""
    return Text(text, style=style, justify='right')


# The columns of i18n `tables` that hold numbers.
_NUMBER_COLUMNS = {'market_prof': (1, 2), 'juniors_prof': (1, 2), 'vac': (2, 3), 'match': (0, 2)}

# The footer shows the keys in the language of the screen (action -> key in i18n `keys`).
_FOOTER_KEYS = {
    'focus_search': 'search', 'open_selected': 'open', 'pick_profession': 'role', 'cycle_city': 'city', 'cycle_format': 'format',
    'cycle_source': 'source', 'toggle_ready_only': 'ready', 'pick_saved_search': 'saved', 'view_vacancies': 'vacancies',
    'track_vacancy': 'track', 'mark_step_done': 'done', 'unmark_step_done': 'undo', 'toggle_experience': 'exp',
    'open_telegram': 'telegram', 'open_account': 'login', 'run_update': 'update', 'toggle_country': 'country',
    'cycle_lang': 'lang', 'show_help': 'help', 'refresh_data': 'refresh', 'quit': 'quit',
}

SPLASH_SECONDS = 0.85  # how long the logo stays once the numbers are here; any key closes it earlier


class SplashScreen(Screen[None]):
    """Full-screen monochrome pixel CF logo splash shown on launch."""

    def __init__(self, status: str = 'connecting to careerflow.live...', *, country: str = 'kz') -> None:
        super().__init__()
        self._status_text = status
        self._country = normalize_country(country)

    def compose(self) -> ComposeResult:
        with Vertical(id='splash-box'):
            yield Static(render_splash_logo(), id='splash-logo')
            yield Static('C A R E E R F L O W', id='splash-title')
            market_hdr = country_name(self._country, 'en').upper()
            yield Static(f'{market_hdr} IT JOB MARKET · TERMINAL v{__version__}', id='splash-sub')
            yield Static(self._status_text, id='splash-status')

    def on_mount(self) -> None:
        self.query_one('#splash-status', Static).update(self._status_text)

    def set_status(self, message: str) -> None:
        self._status_text = message
        if self.is_mounted:
            with contextlib.suppress(NoMatches):
                self.query_one('#splash-status', Static).update(message)

    def on_key(self, event: Key) -> None:
        event.stop()
        self.dismiss(None)

    def on_click(self, event: Click) -> None:
        event.stop()
        self.dismiss(None)


class HelpScreen(ModalScreen[None]):
    """Keyboard shortcut reference overlay opened with `?`."""

    def __init__(self, lang: str = 'en') -> None:
        super().__init__()
        self._lang = lang

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='help-box'):
            yield Static(str(strings['help_title']), id='help-title')
            yield Static(str(strings['help_body']), id='help-body')
            yield Static(str(strings['help_close_hint']), id='help-hint')

    def on_key(self, event: Key) -> None:
        if event.key in {'escape', 'question_mark', 'q'}:
            event.stop()
            self.dismiss(None)

    def on_click(self, event: Click) -> None:
        event.stop()
        self.dismiss(None)


class ProfessionPickerScreen(ModalScreen[str | None]):
    """Fast searchable profession picker modal for filtering Vacancies (`p`)."""

    def __init__(
        self,
        professions: list[dict[str, Any]],
        *,
        current: str | None = None,
        lang: str = 'en',
    ) -> None:
        super().__init__()
        self._lang = lang
        self._current = current
        by_name = {str(row['profession']): int(row.get('open', 0)) for row in professions if row.get('profession')}
        ordered = [str(row['profession']) for row in professions if row.get('profession')]
        for name in PROFESSIONS:
            if name not in by_name:
                ordered.append(name)
        self._entries: list[tuple[str, int]] = [(name, by_name.get(name, 0)) for name in ordered]
        self._row_keys: list[str] = []

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='picker-box'):
            yield Static(str(strings['picker_title']), id='picker-title')
            yield Input(placeholder=str(strings['picker_placeholder']), id='picker-input')
            yield DataTable(id='picker-table', cursor_type='row')
            yield Static(str(strings['picker_hint']), id='picker-hint')

    def on_mount(self) -> None:
        table = self.query_one('#picker-table', DataTable)
        tables = tr(self._lang)['tables']
        assert isinstance(tables, dict)
        table.add_columns(*tables['picker'])
        self._populate('')
        self.query_one('#picker-input', Input).focus()

    def _populate(self, query: str) -> None:
        table = self.query_one('#picker-table', DataTable)
        table.clear()
        self._row_keys = []
        needle = query.strip().lower()
        alias_target = ALIASES.get(needle)
        all_label = str(tr(self._lang)['all_professions'])
        total_open = sum(cnt for _, cnt in self._entries)
        if not needle or all_label.lower().startswith(needle) or 'all'.startswith(needle):
            table.add_row(all_label, fmt_count(total_open) if total_open else '—', key=ALL_PROFESSIONS)
            self._row_keys.append(ALL_PROFESSIONS)
        ranked: list[tuple[int, str, str, int]] = []
        for canonical, count in self._entries:
            display = local_profession(canonical, self._lang)
            slug = profession_slug(canonical)
            if needle:
                if alias_target == canonical:
                    prio = 0
                elif canonical.lower().startswith(needle) or display.lower().startswith(needle) or slug.startswith(needle):
                    prio = 1
                elif needle in canonical.lower() or needle in display.lower() or needle in slug:
                    prio = 2
                else:
                    continue
            else:
                prio = 3
            ranked.append((prio, canonical, display, count))
        ranked.sort(key=lambda item: (item[0], -item[3], item[1]))
        for _, canonical, display, count in ranked:
            marker = '● ' if canonical == self._current else ''
            table.add_row(f'{marker}{display}', fmt_count(count) if count else '—', key=canonical)
            self._row_keys.append(canonical)
        if self._row_keys:
            table.move_cursor(row=0)

    def _select_highlighted(self) -> None:
        table = self.query_one('#picker-table', DataTable)
        if not self._row_keys:
            return
        idx = max(0, min(table.cursor_row, len(self._row_keys) - 1))
        self.dismiss(self._row_keys[idx])

    @on(Input.Changed, '#picker-input')
    def _on_filter(self, event: Input.Changed) -> None:
        self._populate(event.value)

    @on(Input.Submitted, '#picker-input')
    def _on_submit(self) -> None:
        self._select_highlighted()

    @on(DataTable.RowSelected, '#picker-table')
    def _on_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.row_key.value is not None:
            self.dismiss(str(event.row_key.value))

    def on_key(self, event: Key) -> None:
        if event.key == 'escape':
            event.stop()
            self.dismiss(None)
            return
        table = self.query_one('#picker-table', DataTable)
        if event.key == 'down':
            event.stop()
            table.action_cursor_down()
        elif event.key == 'up':
            event.stop()
            table.action_cursor_up()
        elif not isinstance(self.focused, Input):
            if event.key == 'j':
                event.stop()
                table.action_cursor_down()
            elif event.key == 'k':
                event.stop()
                table.action_cursor_up()


def _format_saved_search_summary(spec: dict[str, Any], lang: str) -> str:
    parts: list[str] = []
    spec_country = normalize_country(str(spec.get('country') or 'kz'))
    if spec_country != 'kz':
        parts.append(country_short(spec_country, lang))
    if spec.get('profession'):
        parts.append(format_professions(spec['profession'], lang))
    if spec.get('query'):
        parts.append(f'q="{spec["query"]}"')
    if spec.get('place'):
        parts.append(country_short(spec_country, lang) if spec['place'] == 'country' else str(spec['place']))
    if spec.get('city'):
        parts.append(city_label(str(spec['city']), lang))
    if spec.get('level'):
        parts.append(str(spec['level']))
    if spec.get('source'):
        parts.append(source_name(str(spec['source']), country=spec_country))
    if spec.get('salary_only'):
        parts.append('salary')
    if spec.get('missing_max') is not None:
        parts.append(f'<={spec["missing_max"]}')
    return ' · '.join(parts) or '(all)'


class SavedSearchPickerScreen(ModalScreen[str | None]):
    """Modal picker to load a saved search from searches.json into the Vacancies tab (`S`)."""

    def __init__(self, searches: dict[str, dict[str, Any]], *, lang: str = 'en') -> None:
        super().__init__()
        self._searches = searches
        self._lang = lang
        self._row_keys: list[str] = []

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='picker-box'):
            yield Static(str(strings['saved_picker_title']), id='picker-title')
            if self._searches:
                yield DataTable(id='picker-table', cursor_type='row')
            else:
                yield Static(str(strings['saved_picker_empty']), id='saved-empty')
            yield Static(str(strings['picker_hint']), id='picker-hint')

    def on_mount(self) -> None:
        if not self._searches:
            return
        table = self.query_one('#picker-table', DataTable)
        tables = tr(self._lang)['tables']
        assert isinstance(tables, dict)
        table.add_columns(*tables['saved_picker'])
        for name, spec in self._searches.items():
            table.add_row(Text(name), Text(_format_saved_search_summary(spec, self._lang)), key=name)
            self._row_keys.append(name)
        table.focus()
        if self._row_keys:
            table.move_cursor(row=0)

    @on(DataTable.RowSelected, '#picker-table')
    def _on_row_selected(self, event: DataTable.RowSelected) -> None:
        if event.row_key.value is not None:
            self.dismiss(str(event.row_key.value))

    def on_key(self, event: Key) -> None:
        if event.key == 'escape':
            event.stop()
            self.dismiss(None)
            return
        if not self._searches:
            return
        table = self.query_one('#picker-table', DataTable)
        if event.key in {'down', 'j'}:
            event.stop()
            table.action_cursor_down()
        elif event.key in {'up', 'k'}:
            event.stop()
            table.action_cursor_up()
        elif event.key == 'enter' and self._row_keys:
            event.stop()
            idx = max(0, min(table.cursor_row, len(self._row_keys) - 1))
            self.dismiss(self._row_keys[idx])


class LoginScreen(ModalScreen[bool]):
    """In-TUI device-code login modal backed by POST /cli/auth/start and /cli/auth/poll."""

    def __init__(self, client: CareerFlowClient, *, lang: str = 'en', open_browser: bool = True) -> None:
        super().__init__()
        self._client = client
        self._lang = lang
        self._open_browser = open_browser
        self._verify_url: str = ''

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='login-box'):
            yield Static(str(strings['login_title']), id='login-title')
            yield Static(str(strings['login_connecting']), id='login-prompt')
            yield Static('---- ----', id='login-code')
            yield Static('', id='login-status')
            with Horizontal(id='login-actions'):
                yield Button(str(strings['login_open_browser']), id='login-open-btn', classes='action-btn action-btn-primary -hidden')
                yield Button(str(strings['login_cancel']), id='login-cancel-btn', classes='action-btn')

    def on_mount(self) -> None:
        self._start_and_poll()

    @work(exclusive=True, group='tui-login')
    async def _start_and_poll(self) -> None:
        strings = tr(self._lang)
        try:
            started = await self._client.cli_auth_start(default_device_name())
        except ApiError as error:
            msg = str(strings['login_unavailable']) if error.status_code in {404, 405} else str(error)
            self.query_one('#login-prompt', Static).update(f'[{RED}]{msg}[/]')
            self.query_one('#login-code', Static).update('—')
            return

        user_code = str(started['user_code'])
        device_code = str(started['device_code'])
        url = str(started.get('verification_uri_complete') or f'{self._client.base_url}/cli?code={user_code}')
        interval = max(1, int(started.get('interval') or 5))
        expires_in = max(30, int(started.get('expires_in') or 600))
        self._verify_url = url

        self.query_one('#login-prompt', Static).update(str(strings['login_prompt']))
        self.query_one('#login-code', Static).update(user_code)
        self.query_one('#login-open-btn', Button).remove_class('-hidden')
        status_text = Text()
        status_text.append(url, style=f'underline {GREEN} link {url}')
        status_text.append('\n' + str(strings['login_waiting']), style=TEXT_MUTED)
        self.query_one('#login-status', Static).update(status_text)
        if self._open_browser:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(url)

        deadline = time.monotonic() + expires_in
        while time.monotonic() < deadline:
            await asyncio.sleep(interval)
            try:
                polled = await self._client.cli_auth_poll(device_code)
            except ApiError as error:
                self.query_one('#login-status', Static).update(Text(str(error), style=RED))
                return
            status = polled.get('status')
            if status == 'pending':
                continue
            if status == 'approved' and polled.get('token'):
                token = str(polled['token'])
                save_token(token, self._client.base_url)
                self._client.set_token(token)
                self.dismiss(True)
                return
            if status == 'denied':
                self.query_one('#login-status', Static).update(f'[{RED}]Sign-in declined in browser.[/]')
                return
            self.query_one('#login-status', Static).update(f'[{RED}]Sign-in code expired.[/]')
            return

    @on(Button.Pressed, '#login-open-btn')
    def _on_open_browser(self) -> None:
        if self._verify_url:
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(self._verify_url)

    @on(Button.Pressed, '#login-cancel-btn')
    def _on_cancel(self) -> None:
        self.dismiss(False)

    def on_key(self, event: Key) -> None:
        if event.key == 'escape':
            event.stop()
            self.dismiss(False)


class CareerFlowApp(App[tuple[str, str] | None]):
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
        Binding('slash', 'focus_search', 'Search'),
        Binding('o', 'open_selected', 'Open URL'),
        Binding('p', 'pick_profession', 'Role'),
        Binding('c', 'cycle_city', 'City'),
        Binding('w', 'cycle_format', 'Format'),
        Binding('s', 'cycle_source', 'Source'),
        Binding('f', 'toggle_ready_only', 'Ready ≤1'),
        Binding('S', 'pick_saved_search', 'Saved'),
        Binding('v', 'view_vacancies', 'Vacancies'),
        Binding('a', 'track_vacancy', 'Track'),
        Binding('d', 'mark_step_done', 'Done'),
        Binding('D', 'unmark_step_done', 'Undo step', show=False),
        Binding('e', 'toggle_experience', '1-3 yrs'),
        Binding('t', 'open_telegram', 'Telegram'),
        Binding('u', 'open_account', 'Login'),
        Binding('U', 'run_update', 'Update', show=False),
        Binding('g', 'toggle_country', 'Market'),
        Binding('l', 'cycle_lang', 'Lang'),
        Binding('question_mark', 'show_help', 'Help'),
        Binding('r', 'refresh_data', 'Refresh'),
        Binding('q', 'quit', 'Quit'),
    ]

    def __init__(
        self,
        *,
        client: CareerFlowClient | None = None,
        api_url: str | None = None,
        token: str | None = None,
        show_splash: bool = True,
        initial_tab: str = 'pane-market',
        lang: str | None = None,
        country: str | None = None,
        config: UserConfig | None = None,
        skip_update_check: bool = False,
    ) -> None:
        super().__init__()
        self._config = config or load_config()
        self._lang = lang if lang in LANGS else self._config.lang
        self._country = normalize_country(country or self._config.country)
        resolved_url = api_url or self._config.api_url or None
        self._owns_client = client is None
        self.client = client or CareerFlowClient(base_url=resolved_url, token=token)
        self._show_splash = show_splash
        self._initial_tab = initial_tab
        self._splash: SplashScreen | None = None

        # Layout state
        self._narrow: bool = False
        self._short: bool = False
        self._latest_history: dict[str, Any] | None = None
        self._latest_salary: dict[str, Any] | None = None
        self._latest_juniors: dict[str, Any] | None = None
        self._ticker_counts: tuple[int, int, str] = (0, 0, '')

        # Market tab state
        self._all_professions: list[dict[str, Any]] = []
        self._market_professions: list[dict[str, Any]] = []
        self._populating_profs: bool = False
        self._selected_profession: str | None = None
        self._market_place: str = self._config.default_place
        self._market_level: str = ''
        self._prof_filter: str = ''
        self._market_debounce: Timer | None = None

        # Juniors tab state
        self._juniors_experience: str = ''
        self._juniors_selected_prof: str | None = None

        # Vacancies tab state (decoupled from Market selection!)
        self._vac_profession: str | None = None
        self._vac_place: str = self._config.default_place
        self._vac_city: str = ''
        self._vac_api_cities: list[str] = []
        self._vac_format: str = ''
        self._vac_level: str = ''
        self._vac_salary_only: bool = False
        self._vac_ready_only: bool = False
        self._vac_source: str = ''
        self._vac_sort: str = 'date'
        self._vac_query: str = ''
        self._vac_search_debounce: Timer | None = None
        self._vac_items: list[dict[str, Any]] = []
        self._vac_total: int = 0
        self._vac_selected: dict[str, Any] | None = None

        # Match tab state
        self._saved_skills: list[str] = list(self._config.skills)
        self._match_result: dict[str, Any] | None = None
        self._match_professions: list[tuple[str, float]] = []
        self._match_selected_prof: str | None = None
        self._match_primary_url: str | None = None
        self._match_session_id: str | None = None
        self._match_progress: dict[str, Any] = {}
        self._match_paths: dict[tuple[str, str], dict[str, Any] | None] = {}
        self._match_impacts: dict[str, dict[str, Any]] = {}
        self._match_open_steps: list[dict[str, Any]] = []
        self._match_learned_steps: list[dict[str, Any]] = []
        self._match_current_roadmap: dict[str, Any] = {}
        self._profile_skills_checked: bool = False

        # Applications tab state
        self._apps_items: list[dict[str, Any]] = []
        self._apps_summary: dict[str, Any] = {}
        self._apps_status_filter: str = ''
        self._apps_selected: dict[str, Any] | None = None
        self._apps_loaded: bool = False
        self._applied_map: dict[str, str] = {}
        self._applied_map_checked: bool = False
        self._available_update: str | None = None
        self._skip_update_check: bool = skip_update_check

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
            yield Static(id='hud-ticker')

        with ContentSwitcher(initial=self._initial_tab, id='switcher'):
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
        self._load_initial()
        self._run_update_check()

    async def on_unmount(self) -> None:
        if self._owns_client:
            await self.client.aclose()

    def on_resize(self, event: Resize) -> None:
        self._apply_responsive(event.size.width, event.size.height)

    def _base(self) -> Screen[Any]:
        return self.screen_stack[0]

    def _apply_responsive(self, width: int, height: int) -> None:
        self._narrow = width < 120
        self._short = height < 36
        base = self._base()
        base.set_class(self._narrow, '-narrow')
        base.set_class(self._short, '-short')
        if self.is_mounted:
            self._update_hud_chrome()
            self._update_vac_filter_pills()
            # The charts and the tables are drawn to the size of their panels, which is known after the layout.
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

    def _zone_size(self, selector: str, width: float, height: float) -> tuple[int, int]:
        """The room inside a panel, in cells; for a tab that has not been laid out yet, a share of the window."""
        size = self._base().query_one(selector).scrollable_content_region.size
        if size.width > 0 and size.height > 0:
            return size.width, size.height
        return max(16, int(self.size.width * width) - 4), max(4, int(self.size.height * height) - 2)

    def _table_room(self, selector: str, width: float, columns: int) -> int:
        """The cells left for the text of a table: its panel without the padding of the columns and the scrollbar."""
        return self._zone_size(selector, width, 0.6)[0] - columns * 2 - 1

    def _update_hud_chrome(self) -> None:
        base = self._base()
        strings = tr(self._lang)
        tabs_dict = strings['tabs_short'] if self._narrow else strings['tabs']
        assert isinstance(tabs_dict, dict)
        compact_brand = self._narrow or self.size.width < 136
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
            new_label = f'[{num}]{tabs_dict[key]}' if self._narrow else f'[{num}] {tabs_dict[key]}'
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)
        self._update_vac_ready_pill()
        self._render_ticker()

    def _render_ticker(self) -> None:
        open_n, jun_n, updated = self._ticker_counts
        if not open_n and not updated:
            return
        ui = tr_ui(self._lang)
        day = fmt_short_day(updated, self._lang)
        parts = [f'[bold #FAFAFA]{fmt_count(open_n)}[/] {ui["hud_open"]}']
        if self.size.width >= 96:
            parts.append(f'[bold #FAFAFA]{fmt_count(jun_n)}[/] {ui["hud_junior"]}')
        if day and (self.size.width >= 150 or 112 <= self.size.width < 120):
            parts.append(day)
        self._base().query_one('#hud-ticker', Static).update(' · '.join(parts))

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

    def notify(self, message: str, *, markup: bool = False, **options: Any) -> None:
        # Messages carry names, links and server errors, where a square bracket is not markup.
        super().notify(message, markup=markup, **options)

    def _load_error_text(self, error: ApiError) -> Text:
        message = format_api_error(error, self._lang, default_url=self.client.base_url)
        return Text(message, style=RED).append('\n' + tr_ui(self._lang)['retry'], style=TEXT_SOFT)

    def _show_load_error(self, error: ApiError) -> None:
        self.notify(format_api_error(error, self._lang, default_url=self.client.base_url), severity='error')
        self._show_loading(self._load_error_text(error))

    def _show_loading(self, text: Text | None = None) -> None:
        """Say in every empty panel that the data is on its way, or why it is not there."""
        text = text or Text(tr_ui(self._lang)['loading'], style=TEXT_MUTED)
        base = self._base()
        empty = []
        if self._latest_history is None:
            empty += ['#market-trend-chart', '#market-skills-bars', '#market-sources-body']
        if self._latest_juniors is None:
            empty += ['#juniors-skills-bars', '#juniors-meta-body']
        for selector in empty:
            base.query_one(selector, Static).update(text)
        strings = tr(self._lang)
        in_country = country_in_short(self._country, self._lang)
        if self._latest_history is None:
            for tile, name in (('open', strings['open_now']), ('kz', in_country), ('remote', strings['remote']), ('salary', strings['professions'])):
                base.query_one(f'#kpi-{tile}', Static).update(_kpi_markup(str(name), '—'))
        if self._latest_juniors is None:
            for tile, name in (('open', strings['open_juniors']), ('kz', in_country), ('remote', strings['remote']), ('1-3', strings['one_to_three'])):
                base.query_one(f'#jkpi-{tile}', Static).update(_kpi_markup(str(name), '—'))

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

    def _render_update_banner(self) -> None:
        with contextlib.suppress(NoMatches):
            banner = self._base().query_one('#update-banner', Static)
            if self._available_update:
                banner.update(format_update_notice(self._available_update, lang=self._lang, tui=True))
                banner.remove_class('-hidden')
            else:
                banner.add_class('-hidden')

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

    def _sync_default_place_pills(self) -> None:
        if not self._market_place:
            return
        mp = {'country': 'mf-place-kz', 'remote': 'mf-place-remote'}.get(self._market_place, 'mf-place-all')
        for pid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
            self.query_one(f'#{pid}', Button).set_class(pid == mp, '-selected')
        vp = {'country': 'vf-place-kz', 'remote': 'vf-place-remote'}.get(self._vac_place, 'vf-place-all')
        for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
            self.query_one(f'#{pid}', Button).set_class(pid == vp, '-selected')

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

    def _start_table(self, table: DataTable[Any], key: str, columns: tuple[int, ...] | None = None) -> None:
        """Empty a table and give it the columns to show (indexes into i18n `tables`), numbers aligned to the right."""
        tables = tr(self._lang)['tables']
        assert isinstance(tables, dict)
        names = tables[key]
        table.clear(columns=True)
        for index in range(len(names)) if columns is None else columns:
            right = index in _NUMBER_COLUMNS.get(key, ())
            table.add_column(Text(str(names[index]), justify='right' if right else 'left'), key=str(index))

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

    def _active_table(self) -> DataTable[Any]:
        pane = self.query_one('#switcher', ContentSwitcher).current
        table_id = {
            'pane-market': '#market-prof-table',
            'pane-juniors': '#juniors-prof-table',
            'pane-vacancies': '#vac-table',
            'pane-match': '#match-table',
            'pane-applications': '#apps-table',
        }.get(pane or '', '#market-prof-table')
        return self.query_one(table_id, DataTable)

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

    def action_track_vacancy(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        if not self._vac_selected:
            self.notify(tr_ui(self._lang)['n_select'], severity='warning')
            return
        self._track_selected_vacancy(self._vac_selected)

    def action_pick_profession(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        self._open_profession_picker()

    def action_cycle_source(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        choices = ('', *VACANCY_SOURCES)
        idx = (choices.index(self._vac_source) + 1) % len(choices)
        self._vac_source = choices[idx]
        self._update_vac_source_pill()
        self._active_table().focus()
        self._load_vacancies(reset=True)

    def action_cycle_city(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        choices = ('', *self._vac_api_cities) if self._vac_api_cities else TUI_CITIES_BY_COUNTRY.get(self._country, TUI_CITIES)
        idx = (choices.index(self._vac_city) + 1) % len(choices) if self._vac_city in choices else 0
        self._vac_city = choices[idx]
        self._update_vac_city_pill()
        self._active_table().focus()
        self._load_vacancies(reset=True)

    def action_cycle_format(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        choices = ('', *WORK_FORMATS)
        idx = (choices.index(self._vac_format) + 1) % len(choices)
        self._vac_format = choices[idx]
        self._update_vac_format_pill()
        self._active_table().focus()
        self._load_vacancies(reset=True)

    def action_toggle_ready_only(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        if not self._vac_ready_only and not self._saved_skills:
            self.notify(str(tr(self._lang)['ready_no_skills']), severity='warning')
            return
        self._vac_ready_only = not self._vac_ready_only
        self._update_vac_ready_pill()
        self._active_table().focus()
        self._render_vacancies_table()

    def action_pick_saved_search(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-vacancies':
            return
        searches = load_searches()

        def _apply_choice(choice: str | None) -> None:
            if choice is None or choice not in searches:
                return
            self._apply_saved_search(choice, searches[choice])

        self.push_screen(SavedSearchPickerScreen(searches, lang=self._lang), callback=_apply_choice)

    def _apply_saved_search(self, name: str, spec: dict[str, Any]) -> None:
        spec_country = normalize_country(str(spec.get('country') or 'kz'))
        if spec_country != self._country:
            self._switch_country(spec_country, notify=False, reload_vacancies=False)
        raw_prof = spec.get('profession')
        if isinstance(raw_prof, list):
            self._vac_profession = str(raw_prof[0]) if raw_prof else None
        else:
            self._vac_profession = str(raw_prof) if raw_prof else None
        self._vac_place = str(spec.get('place') or '')
        self._vac_city = str(spec.get('city') or '')
        self._vac_format = str(spec.get('work_format') or '')
        self._vac_level = str(spec.get('level') or '')
        self._vac_source = str(spec.get('source') or '')
        self._vac_salary_only = bool(spec.get('salary_only'))
        self._vac_query = str(spec.get('query') or '')
        if spec.get('skills'):
            self._saved_skills = [s.strip() for s in str(spec['skills']).replace(';', ',').split(',') if s.strip()]
        m_max = spec.get('missing_max')
        self._vac_ready_only = bool(m_max is not None and int(m_max) <= 1 and self._saved_skills)
        sort_raw = str(spec.get('sort') or ('match' if spec.get('fit') else 'date'))
        self._vac_sort = 'match' if sort_raw in {'fit', 'match'} else (sort_raw if sort_raw in VAC_SORTS else 'date')

        with contextlib.suppress(NoMatches):
            self.query_one('#vac-search', Input).value = self._vac_query
            vp = {'country': 'vf-place-kz', 'remote': 'vf-place-remote'}.get(self._vac_place, 'vf-place-all')
            for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
                self.query_one(f'#{pid}', Button).set_class(pid == vp, '-selected')
            self.query_one('#vf-salary-only', Button).set_class(self._vac_salary_only, '-selected')
        self._update_vac_prof_pill()
        self._update_vac_city_pill()
        self._update_vac_format_pill()
        self._update_vac_level_pill()
        self._update_vac_source_pill()
        self._update_vac_ready_pill()
        self._update_vac_sort_pill()
        self.notify(str(tr(self._lang)['saved_loaded_notify']).format(name=name))
        self._load_vacancies(reset=True)

    def _open_profession_picker(self) -> None:
        def _apply_choice(choice: str | None) -> None:
            if choice is None:
                return
            self._vac_profession = None if choice == ALL_PROFESSIONS else choice
            self._update_vac_prof_pill()
            self._load_vacancies(reset=True)

        self.push_screen(
            ProfessionPickerScreen(self._all_professions, current=self._vac_profession, lang=self._lang),
            callback=_apply_choice,
        )

    def _open_vacancies_for(self, profession: str | None, *, level: str | None = None) -> None:
        self._vac_profession = profession
        if level is not None:
            self._vac_level = level
            self.query_one('#vf-level-junior', Button).set_class(self._vac_level == 'junior', '-selected')
        self._update_vac_prof_pill()
        self.action_switch_tab('pane-vacancies', skip_vac_autoload=True)
        self._load_vacancies(reset=True)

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

    def action_toggle_experience(self) -> None:
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-juniors':
            return
        next_exp = '' if self._juniors_experience == '1-3' else '1-3'
        self._juniors_experience = next_exp
        self.query_one('#jf-junior', Button).set_class(next_exp == '', '-selected')
        self.query_one('#jf-1-3', Button).set_class(next_exp == '1-3', '-selected')
        self._load_juniors()

    def action_open_telegram(self) -> None:
        webbrowser.open(TELEGRAM_JUNIORS_URL)
        self.notify(tr_ui(self._lang)['n_opened'].format(url=TELEGRAM_JUNIORS_URL))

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

    def _sync_apps_auth_ui(self) -> None:
        base = self._base()
        authed = self.client.is_authenticated
        has_sel = authed and self._apps_selected is not None
        with contextlib.suppress(NoMatches):
            base.query_one('#apps-login-btn', Button).set_class(authed, '-hidden')
            base.query_one('#apps-logout-btn', Button).set_class(not authed, '-hidden')
            base.query_one('#apps-status-bar', Vertical).set_class(not has_sel, '-hidden')
            base.query_one('#apps-open-btn', Button).set_class(not has_sel, '-hidden')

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
            suffix = '?experience=1-3' if self._juniors_experience == '1-3' else ''
            url = f'{self.client.base_url}/juniors{suffix}'
        elif pane == 'pane-market':
            if self._selected_profession:
                url = f'{self.client.base_url}/professions/{profession_slug(self._selected_profession)}'
            else:
                url = f'{self.client.base_url}/market'
        if url:
            webbrowser.open(url)
            self.notify(tr_ui(self._lang)['n_opened'].format(url=url))

    # ─── Initial & Market loading ─────────────────────────────────────
    @work(exclusive=True, group='init')
    async def _load_initial(self, fresh: bool = False) -> None:
        try:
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
            )
        except ApiError as error:
            err_text = format_api_error(error, self._lang, default_url=self.client.base_url)
            if self._splash:
                self._splash.set_status(f'{err_text} · {tr_ui(self._lang)["splash"]}')
            self._show_loading(self._load_error_text(error))
            return

        self._all_professions = list(history.get('professions') or [])
        self._market_professions = list(self._all_professions)
        self._populate_professions_table()
        self._render_market_data(history, salary=None)
        self._render_juniors_data(juniors)

        open_total = int((history.get('snapshot') or {}).get('open', 0))
        jun_total = int(juniors.get('junior', 0))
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

    def _end_prof_populate(self) -> None:
        self._populating_profs = False

    def _populate_professions_table(self) -> None:
        self._populating_profs = True
        table = self._base().query_one('#market-prof-table', DataTable)
        needle = self._prof_filter.strip().lower()
        strings = tr(self._lang)
        all_label = str(strings['all_professions'])
        rows = self._market_professions or self._all_professions
        has_changes = any(int(row.get('change', 0)) for row in rows)
        self._start_table(table, 'market_prof', None if has_changes else (0, 1))
        max_name = max(10, self._table_room('#market-prof-table', 0.3, 3 if has_changes else 2) - (12 if has_changes else 6))
        total_open = sum(int(row.get('open', 0)) for row in rows)
        row_keys: list[str] = []
        if not needle or all_label.lower().startswith(needle) or 'all professions'.startswith(needle):
            table.add_row(_clip(all_label, max_name), _number(fmt_count(total_open)), *([''] if has_changes else []), key=ALL_PROFESSIONS)
            row_keys.append(ALL_PROFESSIONS)
        for row in rows:
            canonical = str(row['profession'])
            display = local_profession(canonical, self._lang)
            if needle and needle not in canonical.lower() and needle not in display.lower():
                continue
            delta_str, delta_color = fmt_signed(int(row.get('change', 0)))
            table.add_row(
                _clip(display, max_name),
                _number(fmt_count(row.get('open', 0))),
                *([_number(delta_str, delta_color)] if has_changes else []),
                key=canonical,
            )
            row_keys.append(canonical)
        target_key = self._selected_profession or ALL_PROFESSIONS
        if target_key in row_keys:
            table.move_cursor(row=row_keys.index(target_key))
        self.call_after_refresh(self._end_prof_populate)

    def _schedule_market_load(self, immediate: bool = False, *, refresh_professions: bool = False) -> None:
        if self._market_debounce is not None:
            self._market_debounce.stop()
            self._market_debounce = None
        if immediate:
            self._load_market_view(refresh_professions=refresh_professions)
        else:
            self._market_debounce = self.set_timer(0.25, lambda: self._load_market_view(refresh_professions=refresh_professions))

    @work(exclusive=True, group='market-detail')
    async def _load_market_view(self, *, refresh_professions: bool = False) -> None:
        try:
            if self._selected_profession:
                if refresh_professions:
                    history, salary, all_hist = await asyncio.gather(
                        self.client.market_history(
                            profession=self._selected_profession,
                            place=self._market_place or None,
                            level=self._market_level or None,
                            country=self._country,
                        ),
                        self.client.market_salaries(self._selected_profession, country=self._country),
                        self.client.market_history(
                            profession=None,
                            place=self._market_place or None,
                            level=self._market_level or None,
                            country=self._country,
                        ),
                    )
                    self._market_professions = list(all_hist.get('professions') or [])
                    self._populate_professions_table()
                else:
                    history, salary = await asyncio.gather(
                        self.client.market_history(
                            profession=self._selected_profession,
                            place=self._market_place or None,
                            level=self._market_level or None,
                            country=self._country,
                        ),
                        self.client.market_salaries(self._selected_profession, country=self._country),
                    )
            else:
                history = await self.client.market_history(
                    profession=None,
                    place=self._market_place or None,
                    level=self._market_level or None,
                    country=self._country,
                )
                salary = None
                if history.get('professions') is not None:
                    self._market_professions = list(history.get('professions') or [])
                    self._populate_professions_table()
        except ApiError as error:
            self._show_load_error(error)
            return
        self._render_market_data(history, salary=salary)

    def _render_skill_bars(self, zone_id: str, body_id: str, title_key: str, rows: list[dict[str, Any]]) -> None:
        """As many of the most wanted skills as the panel holds, on a round scale that its title states."""
        base = self._base()
        ui = tr_ui(self._lang)
        zones = tr(self._lang)['zones']
        assert isinstance(zones, dict)
        width, height = self._zone_size(zone_id, 0.33, 0.35)
        shown = rows[:max(5, height)]
        shares = [float(row.get('share', 0.0)) for row in shown]
        limit = share_limit(shares)
        own = {normalize_skill(skill) for skill in self._saved_skills}
        items = [(skill_label(row['skill']), share, f'{round(share * 100)}%') for row, share in zip(shown, shares, strict=True)]
        owned = [skill_label(row['skill']) for row in shown if normalize_skill(str(row['skill'])) in own]
        label_w = min(max((len(label) for label, _, _ in items), default=8), max(8, width // 2 - 3))
        zone = base.query_one(zone_id)
        zone.border_title = f'{zones[title_key]} · {scale_label(limit)}' if items else str(zones[title_key])
        zone.border_subtitle = ui['yours'] if owned else None
        base.query_one(body_id, Static).update(
            pixel_bars(items, label_width=label_w, bar_width=max(4, width - label_w - 6), max_value=limit, highlight=owned, empty=ui['no_data'])
        )

    def _count_bars(self, zone_id: str, items: list[tuple[str, float, str]]) -> Text:
        """Bars of plain counts (sources, employers) across the whole width of a panel."""
        width = self._zone_size(zone_id, 0.33, 0.35)[0]
        label_w = min(max((len(label) for label, _, _ in items), default=8), max(8, width // 2 - 3))
        value_w = max((len(display) for _, _, display in items), default=1)
        return pixel_bars(items, label_width=label_w, bar_width=max(4, width - label_w - value_w - 3), empty=tr_ui(self._lang)['no_data'])

    def _salary_lines(self, groups: list[dict[str, Any]]) -> Text:
        out = Text()
        for group in groups:
            out.append(_money(group['median'], group['currency']), style=f'bold {TEXT}')
            out.append(f"  {fmt_count(group['p25'])}–{fmt_count(group['p75'])} · n={group['count']}\n", style=TEXT_SOFT)
        return out

    def _render_market_data(self, history: dict[str, Any], salary: dict[str, Any] | None) -> None:
        self._latest_history = history
        self._latest_salary = salary
        base = self._base()
        strings = tr(self._lang)
        snap = history.get('snapshot') or {}
        series = history.get('series') or []
        label = local_profession(self._selected_profession, self._lang) if self._selected_profession else str(strings['all_professions'])

        ui = tr_ui(self._lang)
        base.query_one('#market-trend-zone', Container).border_title = f'{ui["chart"]} · {label.upper()}'

        compact_kpi = self._short or self._narrow
        upd_day = fmt_short_day(history.get('updated'), self._lang)
        open_for = ui['open_for'].format(country=country_short(self._country, self._lang))
        base.query_one('#kpi-open', Static).update(
            _kpi_markup(str(strings['open_now']), fmt_count(snap.get('open', 0)), upd_day, compact=compact_kpi)
        )
        base.query_one('#kpi-kz', Static).update(
            _kpi_markup(country_in_short(self._country, self._lang), fmt_count(snap.get('country', 0)), ui['on_site'], compact=compact_kpi)
        )
        base.query_one('#kpi-remote', Static).update(
            _kpi_markup(str(strings['remote']), fmt_count(snap.get('remote', 0)), open_for, compact=compact_kpi)
        )

        groups = (salary or {}).get('groups') or []
        if groups:
            top = groups[0]
            base.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    str(strings['median_salary']),
                    _money(top['median'], top['currency']),
                    f"{fmt_count(top['p25'])}–{fmt_count(top['p75'])}",
                    compact=compact_kpi,
                )
            )
        elif self._selected_profession:
            base.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    str(strings['median_salary']),
                    ui['few'],
                    ui['with_salary'].format(count=(salary or {}).get('with_salary', 0)),
                    accent=TEXT_MUTED,
                    compact=compact_kpi,
                )
            )
        else:
            base.query_one('#kpi-salary', Static).update(
                _kpi_markup(
                    str(strings['professions']),
                    str(len(self._all_professions)),
                    str(strings['select_role']),
                    compact=compact_kpi,
                )
            )

        chart_w, chart_h = self._zone_size('#market-trend-zone', 0.65, 0.3)
        base.query_one('#market-trend-chart', Static).update(
            pixel_line_chart(series, width=chart_w, height=max(3, chart_h - 1), lang=self._lang, empty=ui['no_series'])
        )
        self._render_skill_bars('#market-skills-zone', '#market-skills-bars', 'skills', history.get('skills') or [])

        # Sources & salaries panel (dynamic from snapshot['sources']!)
        sources = snap.get('sources') or {}
        ordered_sources = sorted(sources.items(), key=lambda kv: -kv[1])
        src_items = [(source_name(src, country=self._country), float(cnt), fmt_count(cnt)) for src, cnt in ordered_sources]
        body = Text()
        if int(snap.get('open') or 0) == 0 and not ordered_sources and not series:
            body.append(
                str(strings['no_market_data']).format(market=country_market_label(self._country, self._lang)),
                style=TEXT_MUTED,
            )
            base.query_one('#market-sources-body', Static).update(body)
            return
        body.append(ui['sources'] + '\n', style='bold #A1A1AA')
        body.append_text(self._count_bars('#market-sources-zone', src_items))
        if groups:
            body.append(f"\n\n{ui['salaries']}\n", style='bold #A1A1AA')
            body.append_text(self._salary_lines(groups))
        elif self._selected_profession:
            body.append('\n\n' + ui['few_salaries'].format(count=(salary or {}).get('with_salary', 0)), style=TEXT_MUTED)
        base.query_one('#market-sources-body', Static).update(body)

    # ─── Juniors tab ──────────────────────────────────────────────────
    @work(exclusive=True, group='juniors')
    async def _load_juniors(self) -> None:
        try:
            data = await self.client.market_juniors(
                experience=self._juniors_experience or None,
                country=self._country,
            )
        except ApiError as error:
            self._show_load_error(error)
            return
        self._render_juniors_data(data)

    def _render_juniors_data(self, data: dict[str, Any]) -> None:
        self._latest_juniors = data
        base = self._base()
        strings = tr(self._lang)
        exp = data.get('experience') or {}
        compact_kpi = self._short or self._narrow
        ui = tr_ui(self._lang)
        title_lbl = str(strings['open_juniors_plus'] if self._juniors_experience == '1-3' else strings['open_juniors'])
        base.query_one('#jkpi-open', Static).update(
            _kpi_markup(title_lbl, fmt_count(data.get('junior', 0)), ui['of_open'].format(count=fmt_count(data.get('open', 0))), compact=compact_kpi)
        )
        base.query_one('#jkpi-kz', Static).update(
            _kpi_markup(
                country_in_short(self._country, self._lang),
                fmt_count(data.get('in_country', 0)),
                ui['no_experience'].format(count=fmt_count(exp.get('none', 0))),
                compact=compact_kpi,
            )
        )
        open_for = ui['open_for'].format(country=country_short(self._country, self._lang))
        base.query_one('#jkpi-remote', Static).update(
            _kpi_markup(str(strings['remote']), fmt_count(data.get('remote', 0)), open_for, compact=compact_kpi)
        )
        base.query_one('#jkpi-1-3', Static).update(
            _kpi_markup(str(strings['one_to_three']), fmt_count(exp.get('one_to_three', 0)), ui['toggle'], compact=compact_kpi)
        )

        table = base.query_one('#juniors-prof-table', DataTable)
        self._start_table(table, 'juniors_prof')
        profs = data.get('professions') or []
        limit = share_limit([float(p.get('share', 0.0)) for p in profs])
        room = self._table_room('#juniors-prof-table', 0.5, 4) - 12  # without the two columns of counts
        names = [local_profession(str(row['profession']), self._lang) for row in profs]
        max_name = max(12, min(max((len(name) for name in names), default=12), max(20, room // 2), room - 10))
        bar_cells = max(4, min(24, room - max_name - 5))
        for row, name in zip(profs, names, strict=True):
            share = float(row.get('share', 0.0))
            bar = bar_line(share, limit, bar_cells, TEXT_SOFT).append(f' {round(share * 100):>3}%', style=TEXT)
            table.add_row(
                _clip(name, max_name), _number(fmt_count(row['junior'])), _number(fmt_count(row['open'])), bar, key=str(row['profession'])
            )
        if profs and self._juniors_selected_prof is None:
            self._juniors_selected_prof = str(profs[0]['profession'])

        self._render_skill_bars('#juniors-skills-zone', '#juniors-skills-bars', 'juniors_skills', data.get('skills') or [])

        meta = Text()
        if int(data.get('open') or 0) == 0 and not profs and self._country != 'kz':
            meta.append(
                str(strings['no_market_data']).format(market=country_market_label(self._country, self._lang)) + '\n',
                style=TEXT_MUTED,
            )
            base.query_one('#juniors-meta-body', Static).update(meta)
            return
        groups = (data.get('salary') or {}).get('groups') or []
        meta.append(ui['junior_salaries'] + '\n', style='bold #A1A1AA')
        if groups:
            meta.append_text(self._salary_lines(groups))
        else:
            meta.append(ui['few_salaries'].format(count=(data.get('salary') or {}).get('with_salary', 0)) + '\n', style=TEXT_MUTED)

        meta_h = self._zone_size('#juniors-meta-zone', 0.5, 0.3)[1]
        companies = (data.get('companies') or [])[:max(5, meta_h - len(groups) - 6)]
        if companies:
            meta.append('\n' + ui['employers'] + '\n', style='bold #A1A1AA')
            comp_items = [(str(c['company']), float(c['open']), fmt_count(c['open'])) for c in companies]
            meta.append_text(self._count_bars('#juniors-meta-zone', comp_items))
        meta.append(f"\n\n{ui['digest']}: ", style=TEXT_MUTED)
        meta.append('t.me/careerflow_live_bot', style=f'underline {TEXT_SOFT} link {TELEGRAM_JUNIORS_URL}')
        base.query_one('#juniors-meta-body', Static).update(meta)

    # ─── Vacancies tab ────────────────────────────────────────────────
    def _pill_label(self, key: str) -> str:
        """The label of a filter that is not set: on a narrow screen only its name, so that the whole row fits."""
        label = str(tr(self._lang)[key])
        return label.split(':')[0].split(' (')[0] if self._narrow else label

    def _update_vac_filter_pills(self) -> None:
        self._update_vac_prof_pill()
        self._update_vac_city_pill()
        self._update_vac_format_pill()
        self._update_vac_source_pill()
        self._update_vac_ready_pill()

    def _update_vac_prof_pill(self) -> None:
        btn = self.query_one('#vf-prof-clear', Button)
        reset_btn = self.query_one('#vf-prof-reset', Button)
        if self._vac_profession:
            btn.label = f'{local_profession(self._vac_profession, self._lang)} (p)'
            btn.add_class('-selected')
            reset_btn.remove_class('-hidden')
        else:
            btn.label = self._pill_label('clear_prof')
            btn.remove_class('-selected')
            reset_btn.add_class('-hidden')
        btn.refresh(layout=True)

    def _update_match_vac_btn(self) -> None:
        btn = self.query_one('#match-vac-btn', Button)
        strings = tr(self._lang)
        if self._match_selected_prof:
            role = local_profession(self._match_selected_prof, self._lang)
            btn.label = str(strings['match_vac_btn']).format(role=role)
            btn.remove_class('-hidden')
        else:
            btn.label = str(strings['match_vac_btn_default'])
            btn.add_class('-hidden')
        btn.refresh(layout=True)

    def _update_match_done_btn(self) -> None:
        btn = self.query_one('#match-done-btn', Button)
        strings = tr(self._lang)
        if self.client.is_authenticated and self._match_open_steps:
            first_skill = skill_label(self._match_open_steps[0]['skill'])
            btn.label = str(strings['plan_mark_done_btn']).format(skill=first_skill)
            btn.remove_class('-hidden')
        else:
            btn.add_class('-hidden')
        btn.refresh(layout=True)

    def _update_vac_city_pill(self) -> None:
        strings = tr(self._lang)
        with contextlib.suppress(NoMatches):
            btn = self._base().query_one('#vf-city-btn', Button)
            if self._vac_city:
                new_label = str(strings['city_btn']).format(city=city_label(self._vac_city, self._lang))
                btn.add_class('-selected')
            else:
                new_label = self._pill_label('city_all')
                btn.remove_class('-selected')
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)

    def _update_vac_format_pill(self) -> None:
        strings = tr(self._lang)
        with contextlib.suppress(NoMatches):
            btn = self._base().query_one('#vf-format-btn', Button)
            if self._vac_format:
                new_label = str(strings['format_btn']).format(fmt=format_work_format(self._vac_format, self._lang))
                btn.add_class('-selected')
            else:
                new_label = self._pill_label('format_all')
                btn.remove_class('-selected')
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)

    def _update_vac_level_pill(self) -> None:
        strings = tr(self._lang)
        with contextlib.suppress(NoMatches):
            btn = self._base().query_one('#vf-level-junior', Button)
            if not self._vac_level:
                new_label = str(strings['junior'])
                btn.remove_class('-selected')
            elif self._vac_level == 'junior':
                new_label = str(strings['junior'])
                btn.add_class('-selected')
            else:
                new_label = str(strings['level_btn']).format(lvl=self._vac_level)
                btn.add_class('-selected')
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)

    def _update_vac_source_pill(self) -> None:
        strings = tr(self._lang)
        btn = self.query_one('#vf-source-btn', Button)
        if self._vac_source:
            btn.label = str(strings['source_btn']).format(src=source_name(self._vac_source, country=self._country))
            btn.add_class('-selected')
        else:
            btn.label = self._pill_label('source_all')
            btn.remove_class('-selected')
        btn.refresh(layout=True)

    def _update_vac_ready_pill(self) -> None:
        strings = tr(self._lang)
        with contextlib.suppress(NoMatches):
            btn = self._base().query_one('#vf-ready-only', Button)
            new_label = str(strings['ready_only_short'] if self._narrow else strings['ready_only'])
            if str(btn.label) != new_label:
                btn.label = new_label
                btn.refresh(layout=True)
            btn.set_class(self._vac_ready_only, '-selected')

    def _update_vac_sort_pill(self) -> None:
        strings = tr(self._lang)
        key = {'date': 'sort_date', 'salary': 'sort_salary', 'match': 'sort_match'}[self._vac_sort]
        btn = self.query_one('#vf-sort-btn', Button)
        btn.label = str(strings[key])
        btn.refresh(layout=True)

    def _schedule_vac_search(self, *, immediate: bool = False) -> None:
        if self._vac_search_debounce is not None:
            self._vac_search_debounce.stop()
            self._vac_search_debounce = None
        if immediate:
            self._load_vacancies(reset=True)
        else:
            self._vac_search_debounce = self.set_timer(0.3, lambda: self._load_vacancies(reset=True))

    @work(exclusive=True, group='vacancies')
    async def _load_vacancies(self, *, reset: bool = False, fresh: bool = False) -> None:
        offset = 0 if reset else len(self._vac_items)
        try:
            data = await self.client.market_vacancies(
                profession=self._vac_profession,
                place=self._vac_place or None,
                level=self._vac_level or None,
                city=self._vac_city or None,
                work_format=self._vac_format or None,
                q=self._vac_query or None,
                has_salary=True if self._vac_salary_only else None,
                source=self._vac_source or None,
                country=self._country,
                offset=offset,
                limit=25,
                fresh=fresh,
            )
        except ApiError as error:
            self._show_load_error(error)
            if not self._vac_items:
                self.query_one('#vac-detail-body', Static).update(self._load_error_text(error))
            return
        raw_cities = data.get('cities')
        if isinstance(raw_cities, list) and (not self._vac_city or not self._vac_api_cities):
            parsed_cities: list[str] = []
            for entry in raw_cities:
                slug = str(entry.get('city') if isinstance(entry, dict) else entry or '').strip().lower()
                if slug and slug not in parsed_cities:
                    parsed_cities.append(slug)
            if parsed_cities:
                self._vac_api_cities = parsed_cities
        self._vac_total = int(data.get('total', 0))
        items = list(data.get('items') or [])
        self._vac_items = items if reset else [*self._vac_items, *items]
        self._render_vacancies_table()

    def _vacancy_cells(self, item: dict[str, Any]) -> list[Text | str]:
        """One posting in the order of i18n `tables.vac`: title, company, salary, skills, place, format, source."""
        title = str(item.get('title') or '')
        if applied_status_for(item, self._applied_map):
            title = f'✓ {title}'
        salary = format_vacancy_salary(item).replace('KZT', '₸')
        fit = compute_fit(item.get('skills'), self._saved_skills)
        if not self._saved_skills or fit.total == 0:
            fit_cell = _number('—', TEXT_MUTED)
        elif len(fit.missing) <= 1:
            fit_cell = _number(fit.label, f'bold {GREEN}')
        else:
            fit_cell = _number(fit.label, TEXT if fit.matched else TEXT_MUTED)
        place, _, work_format = format_vacancy_place(item, lang=self._lang).partition(' · ')
        eligibility = format_vacancy_eligibility(item, lang=self._lang)
        raw_eligibility = str(item.get('eligibility') or '').strip().lower()
        country_only = place in {'KZ', 'RU', 'Kazakhstan', 'Russia', 'Казахстан', 'Россия', 'Қазақстан', 'Ресей'}
        if eligibility and (raw_eligibility in {'worldwide', 'kz_listed', 'ru_listed'} or (raw_eligibility in {'kz', 'ru'} and country_only)):
            place = eligibility
        source = source_name(item.get('source'), url=item.get('url'), country=item.get('location_country') or self._country)
        return [title, str(item.get('company') or '—'), _number(salary, TEXT if salary != '—' else TEXT_MUTED), fit_cell, place, work_format, source]

    def _render_vacancies_table(self) -> None:
        table = self.query_one('#vac-table', DataTable)
        indexed: list[tuple[int, dict[str, Any]]] = list(enumerate(self._vac_items))

        if self._vac_ready_only and self._saved_skills:
            indexed = [
                pair for pair in indexed
                if (fit := compute_fit(pair[1].get('skills'), self._saved_skills)).total > 0 and len(fit.missing) <= 1
            ]

        if self._vac_sort == 'salary':
            indexed.sort(key=lambda pair: salary_sort_key(pair[1]), reverse=True)
        elif self._vac_sort == 'match':
            indexed.sort(
                key=lambda pair: fit_sort_key(compute_fit(pair[1].get('skills'), self._saved_skills)),
                reverse=True,
            )

        rows = [self._vacancy_cells(item) for _, item in indexed]
        # The title and the salary are always there; the other columns join in this order while the title keeps its room.
        # The inspector next to the table shows the whole posting.
        room = self._zone_size('#vac-table', 0.6, 0.6)[0] - 1
        columns, widths = [0], {0: 0}
        used = 0
        for index, cap, enough in ((2, 14, 14), (3, 6, 14), (4, 14, 18), (1, 16, 20), (5, 10, 24), (6, 12, 28)):
            if index == 3 and not self._saved_skills:
                continue
            width = min(cap, max((len(str(row[index])) for row in rows), default=6))
            width = max(width, 7)  # the column headers
            if index != 2 and room - used - width - 4 < enough:
                break
            columns.append(index)
            widths[index] = width
            used += width + 2
        widths[0] = max(12, room - used - 2)
        columns.sort()
        self._start_table(table, 'vac', tuple(columns))
        for (idx, _), row in zip(indexed, rows, strict=True):
            cells = [cell if isinstance(cell, Text) else _clip(cell, widths[index]) for index, cell in enumerate(row) if index in widths]
            table.add_row(*cells, key=str(idx))
        first_item = indexed[0][1] if indexed else None

        ui = tr_ui(self._lang)
        zone = self.query_one('#vac-list-zone', Vertical)
        scope = local_profession(self._vac_profession, self._lang) if self._vac_profession else str(tr(self._lang)['all_professions'])
        shown = ui['shown'].format(shown=len(indexed), total=fmt_count(self._vac_total))
        zone.border_title = f'{ui["vacancies"]} · {shown} · {scope.upper()}'
        if first_item:
            self._show_vacancy_detail(first_item)
        else:
            self._vac_selected = None
            has_filters = any([
                self._vac_profession,
                self._vac_place,
                self._vac_city,
                self._vac_format,
                self._vac_level,
                self._vac_query,
                self._vac_salary_only,
                self._vac_source,
                self._vac_ready_only,
            ])
            if self._vac_total == 0 and not has_filters and self._country != 'kz':
                empty_msg = str(tr(self._lang)['no_market_data']).format(
                    market=country_market_label(self._country, self._lang)
                )
            else:
                empty_msg = str(tr(self._lang)['no_vacancies'])
            self.query_one('#vac-detail-body', Static).update(Text(empty_msg, style=TEXT_SOFT))

    def _show_vacancy_detail(self, item: dict[str, Any]) -> None:
        self._vac_selected = item
        ui = tr_ui(self._lang)
        out = Text()
        out.append(str(item.get('title') or '') + '\n', style='bold #FAFAFA')
        place_label = format_vacancy_place(item, lang=self._lang)
        if place_label == 'KZ':
            place_label = country_name('kz', self._lang)
        meta = [
            item.get('company') or '',
            local_profession(str(item.get('profession') or ''), self._lang),
            place_label,
            item.get('seniority') or '',
        ]
        out.append(' · '.join(p for p in meta if p) + '\n', style=TEXT_SOFT)
        elig_label = format_vacancy_eligibility(item, lang=self._lang)
        if elig_label:
            out.append(f"{tr_cli(self._lang)['vac_detail_eligibility']} ", style=TEXT_MUTED)
            out.append(f'{elig_label}\n', style=TEXT)
        app_status = applied_status_for(item, self._applied_map)
        if app_status:
            st_style = STATUS_STYLES.get(app_status, TEXT_MUTED)
            out.append(f"{ui['tracked']}: ", style=TEXT_MUTED)
            out.append(f'{fmt_app_status(app_status, self._lang)}\n', style=f'bold {st_style}')

        sal_compact = format_vacancy_salary(item).replace('KZT', '₸')
        if sal_compact != '—':
            out.append(f"{ui['salary']}: ", style=TEXT_MUTED)
            out.append(sal_compact + '\n', style=f'bold {TEXT}')

        skills = item.get('skills') or []
        if skills:
            user_set = {normalize_skill(s) for s in self._saved_skills}
            if user_set:
                fit = compute_fit(skills, self._saved_skills)
                have = [skill_label(str(raw)) for raw in skills if normalize_skill(str(raw)) in user_set]
                missing = [skill_label(str(raw)) for raw in skills if normalize_skill(str(raw)) not in user_set]
                out.append('\n' + ui['skills_have'].format(matched=fit.matched, total=fit.total) + '\n', style=f'bold {TEXT}')
                if have:
                    out.append(f"{ui['have']}: ", style=TEXT_MUTED)
                    out.append(', '.join(have) + '\n', style=GREEN)
                if missing:
                    out.append(f"{ui['missing']}: ", style=TEXT_MUTED)
                    out.append(', '.join(missing) + '\n', style=TEXT)
            else:
                out.append(f"\n{ui['skills']}: ", style=TEXT_MUTED)
                out.append(', '.join(skill_label(str(s)) for s in skills) + '\n', style=TEXT)

        pub = str(item.get('published_at') or '')
        src_label = source_name(
            item.get('source'),
            url=item.get('url'),
            country=item.get('location_country') or self._country,
        )
        out.append(f"\n{ui['source']}: ", style=TEXT_MUTED)
        out.append(src_label, style=TEXT_SOFT)
        if pub:
            age = format_vacancy_age(pub, self._lang)
            day = fmt_short_day(pub[:10], self._lang)
            age_part = f' ({age})' if age != '—' else ''
            out.append(f' · {day}{age_part}', style=TEXT_MUTED)
        url = str(item.get('url') or '')
        if url:
            out.append(f"\n{ui['link']}: ", style=TEXT_MUTED)
            out.append(url, style=f'underline #A1A1AA link {url}')
        self.query_one('#vac-detail-body', Static).update(out)

    # ─── Match tab ────────────────────────────────────────────────────
    def _populate_match_table(self) -> None:
        table = self.query_one('#match-table', DataTable)
        self._start_table(table, 'match')
        names = [local_profession(name, self._lang) for name, _ in self._match_professions]
        room = self._table_room('#match-table', 0.5, 4) - 8  # without the place and the index
        max_name = max(10, min(max((len(name) for name in names), default=12), room - 7))
        bar_cells = max(7, min(24, room - max_name))
        best = max((score for _, score in self._match_professions), default=1.0)
        row_keys: list[str] = []
        for rank, ((name, score), display) in enumerate(zip(self._match_professions, names, strict=True), start=1):
            bar = bar_line(score, best, bar_cells, TEXT_SOFT)
            table.add_row(_number(str(rank)), _clip(display, max_name), _number(str(round(score * 100))), bar, key=name)
            row_keys.append(name)
        if self._match_selected_prof and self._match_selected_prof in row_keys:
            table.move_cursor(row=row_keys.index(self._match_selected_prof))

    @work(exclusive=True, group='match')
    async def _run_match(self, raw_skills: str) -> None:
        skills = [s.strip() for s in raw_skills.replace(';', ',').split(',') if s.strip()]
        if not skills:
            self.notify(tr_ui(self._lang)['n_skills'], severity='warning')
            return
        self._saved_skills = skills
        self._config.skills = skills
        try:
            save_config(self._config)
        except OSError:
            pass
        self.query_one('#match-gap-body', Static).update(str(tr(self._lang)['plan_loading']))
        try:
            result = await self.client.recommend(skills, lang=self._lang)
        except ApiError as error:
            self.query_one('#match-gap-body', Static).update(
                f'[#EF4444]{format_api_error(error, self._lang, default_url=self.client.base_url)}[/]'
            )
            return
        self._match_result = result
        self._match_session_id = str(result.get('session_id') or '') or None
        self._match_progress = {}
        self._match_paths = {}
        self._match_impacts = {}
        if self.client.is_authenticated and self._match_session_id:
            with contextlib.suppress(ApiError):
                state = await self.client.recommendation_state(self._match_session_id, fresh=True)
                if isinstance(state.get('progress'), dict):
                    self._match_progress = dict(state['progress'])

        scores = result.get('final_scores') or {}
        ranked = sorted(scores.items(), key=lambda kv: -float(kv[1]))
        self._match_professions = [(name, float(score)) for name, score in ranked]
        self._match_selected_prof = self._match_professions[0][0] if self._match_professions else None
        self._populate_match_table()
        if self._match_selected_prof:
            top_prof = self._match_selected_prof
            path: dict[str, Any] | None = None
            with contextlib.suppress(ApiError):
                fetched = await self.client.learning_path(top_prof, skills, lang=self._lang)
                if isinstance(fetched, dict) and fetched.get('profession') == top_prof:
                    path = fetched
            self._match_paths[(top_prof, self._lang)] = path
            self._render_match_plan(top_prof)

    def _select_match_profession(self, profession: str) -> None:
        if not self._match_result:
            return
        self._match_selected_prof = profession
        self._render_match_plan(profession)
        if (profession, self._lang) not in self._match_paths:
            self._load_match_path(profession, self._lang)

    @work(exclusive=True, group='match-path')
    async def _load_match_path(self, profession: str, lang: str) -> None:
        path: dict[str, Any] | None = None
        with contextlib.suppress(ApiError):
            fetched = await self.client.learning_path(profession, list(self._saved_skills), lang=lang)
            if isinstance(fetched, dict) and fetched.get('profession') == profession:
                path = fetched
        self._match_paths[(profession, lang)] = path
        if self._match_selected_prof == profession and self._lang == lang:
            self._render_match_plan(profession)

    def _render_match_plan(self, profession: str) -> None:
        if not self._match_result:
            return
        self._match_selected_prof = profession
        self._match_primary_url = None
        strings = tr(self._lang)

        roadmaps = self._match_result.get('roadmaps_by_profession') or {}
        entry = roadmaps.get(profession) or {}
        gap_groups = entry.get('gap') or {}
        full_groups = entry.get('full') or {}
        missing_set = {str(s).lower() for items in gap_groups.values() for s in (items or [])}
        matched = [
            str(skill) for items in full_groups.values() for skill in (items or []) if str(skill).lower() not in missing_set
        ]

        roadmap = extract_roadmap(self._match_result, profession)
        self._match_current_roadmap = roadmap
        path_cached = (profession, self._lang) in self._match_paths
        path = self._match_paths.get((profession, self._lang))
        priority = list(self._match_progress.get('priority') or [])
        steps = order_steps(roadmap, (path or {}).get('steps') or [], priority)

        done_set = set(self._match_progress.get('doneSkills') or [])
        open_steps = [step for step in steps if step['key'] not in done_set]
        learned = [step for step in steps if step['key'] in done_set]
        self._match_open_steps = open_steps
        self._match_learned_steps = learned

        weekly = self._match_progress.get('weeklyHours') if isinstance(self._match_progress.get('weeklyHours'), int) else None
        dates = step_dates(open_steps, weekly)
        impact = self._match_impacts.get(profession)

        places = [name for name, _ in self._match_professions]
        demand = (self._match_result.get('demand_scores') or {}).get(profession) or {}

        out = Text()
        out.append(f'{local_profession(profession, self._lang)}  ', style='bold #FAFAFA')
        if profession in places:
            out.append(tr_ui(self._lang)['rank'].format(rank=places.index(profession) + 1, total=len(places)), style=TEXT_SOFT)
        if demand.get('vacancies') is not None:
            out.append(f" · {fmt_count(demand['vacancies'])} {strings['plan_open_short']}", style=TEXT_SOFT)
        if steps and (self.client.is_authenticated or learned):
            done_text = str(strings['plan_done_count']).format(done=len(learned), total=len(steps))
            out.append(f' · {done_text}', style=GREEN)
        out.append('\n')

        if path and path.get('steps'):
            hours = sum(int((step['path'] or {}).get('hours') or 0) for step in open_steps)
            before = path.get('ready_before', 0)
            total = path.get('total', 0)
            after = path['steps'][-1].get('ready_after', before)
            summary_tpl = str(strings['plan_summary'])
            out.append(summary_tpl.format(before=before, total=total, after=after, hours=hours) + '\n', style=TEXT_SOFT)
        elif path_cached and path is None and steps:
            out.append(str(strings['plan_fallback_order']) + '\n', style=TEXT_MUTED)

        if impact and impact.get('ready_vacancies_after') is not None:
            out.append(
                str(strings['plan_impact']).format(
                    before=impact.get('ready_vacancies_before', 0),
                    after=impact['ready_vacancies_after'],
                ) + '\n',
                style=f'bold {GREEN}',
            )

        if weekly and dates and open_steps:
            end_day = fmt_short_day(dates[open_steps[-1]['key']], self._lang)
            out.append(str(strings['plan_pace_end']).format(weekly=weekly, day=end_day) + '\n', style=TEXT_MUTED)

        def step_meta(step: dict[str, Any], *, include_unlocks: bool) -> str:
            info = step['path'] or {}
            parts: list[str] = []
            if info.get('gain'):
                parts.append(fmt_vacancies_gain(int(info['gain']), self._lang))
            elif info.get('share'):
                parts.append(str(strings['plan_asked_in']).format(pct=round(float(info['share']) * 100)))
            if include_unlocks and info.get('unlocks'):
                parts.append(str(strings['plan_only_gap']).format(n=info['unlocks']))
            if info.get('hours'):
                parts.append(str(strings['plan_hours']).format(h=info['hours']))
            if step['key'] in dates:
                parts.append(str(strings['plan_by_date']).format(day=fmt_short_day(dates[step['key']], self._lang)))
            return ' · '.join(parts)

        if open_steps:
            first = open_steps[0]
            out.append('\n' + str(strings['plan_next_step']).format(total=len(open_steps)) + '\n', style=f'bold {GREEN}')
            out.append(f"  {skill_label(first['skill'])}", style='bold #FAFAFA')
            first_meta = step_meta(first, include_unlocks=not self._narrow)
            if first_meta:
                out.append(f'  {first_meta}', style=TEXT_MUTED)
            out.append('\n')

            course = main_course(first['info'])
            if course:
                raw_title = str(course.get('title') or '')
                max_title = 30 if self._narrow else 46
                title = raw_title if len(raw_title) <= max_title else raw_title[:max_title - 1].rstrip() + '…'
                url = str(course.get('course_url') or '')
                plat = str(course.get('platform') or '')
                out.append('  → ', style=TEXT_MUTED)
                out.append(title, style=f'underline {TEXT} link {url}' if url else TEXT)
                if plat:
                    out.append(f' ({plat})', style=TEXT_MUTED)
                out.append('\n')
                if url:
                    self._match_primary_url = url
            elif first['skill'].lower() == 'sql':
                practice_url = f'{self.client.base_url}/learn'
                out.append('  → ', style=TEXT_MUTED)
                out.append('SQL Practice', style=f'underline {GREEN} link {practice_url}')
                out.append('\n')
                self._match_primary_url = practice_url
            elif first['skill'].lower() == 'python':
                practice_url = f'{self.client.base_url}/learn/python'
                out.append('  → ', style=TEXT_MUTED)
                out.append('Python Practice', style=f'underline {GREEN} link {practice_url}')
                out.append('\n')
                self._match_primary_url = practice_url
            else:
                out.append('  ' + str(strings['plan_no_free_course']) + '\n', style=TEXT_MUTED)

            if len(open_steps) > 1:
                out.append('\n' + str(strings['plan_then']) + '\n', style='bold #A1A1AA')
                for number, step in enumerate(open_steps[1:], start=2):
                    out.append(f'  {number:>2}. ', style=TEXT_MUTED)
                    out.append(skill_label(step['skill']), style=TEXT)
                    meta_str = step_meta(step, include_unlocks=False)
                    if meta_str:
                        out.append(f'  {meta_str}', style=TEXT_MUTED)
                    out.append('\n')
        elif steps:
            out.append('\n' + str(strings['plan_all_done']) + '\n', style=f'bold {GREEN}')
        else:
            out.append('\n' + str(strings['plan_all_covered']) + '\n', style=GREEN)

        if learned:
            out.append('\n' + str(strings['plan_learned']) + '  ', style='bold #A1A1AA')
            for i, step in enumerate(learned):
                if i:
                    out.append(', ', style=TEXT_MUTED)
                out.append('✓ ', style=GREEN)
                out.append(skill_label(step['skill']), style=TEXT_SOFT)
            out.append('\n')

        if matched:
            out.append('\n' + str(strings['plan_matched']) + ': ', style=f'bold {GREEN}')
            out.append(', '.join(skill_label(s) for s in dict.fromkeys(matched)) + '\n', style=TEXT_SOFT)

        hints: list[str] = []
        if self._match_primary_url:
            hints.append(str(strings['plan_hint_course']))
        if self.client.is_authenticated and (open_steps or learned):
            hints.append(str(strings['plan_hint_done']))
        if hints:
            out.append('\n' + ' · '.join(hints), style=TEXT_MUTED)

        self.query_one('#match-gap-body', Static).update(out)
        self._update_match_done_btn()
        self._update_match_vac_btn()
        self.refresh_bindings()

    def action_mark_step_done(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-match':
            return
        if not self.client.is_authenticated or not self._match_open_steps:
            return
        self._toggle_match_step(self._match_open_steps[0], mark_done=True)

    def action_unmark_step_done(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.query_one('#switcher', ContentSwitcher).current != 'pane-match':
            return
        if not self.client.is_authenticated or not self._match_learned_steps:
            return
        self._toggle_match_step(self._match_learned_steps[-1], mark_done=False)

    @work(exclusive=True, group='match-progress')
    async def _toggle_match_step(self, step: dict[str, Any], *, mark_done: bool) -> None:
        profession = self._match_selected_prof
        if not profession:
            return
        strings = tr(self._lang)
        session_id = self._match_session_id
        if not session_id:
            with contextlib.suppress(ApiError):
                history = await self.client.recommendation_history(limit=1, fresh=True)
                items = history.get('items') or []
                if items:
                    session_id = str(items[0]['id'])
                    self._match_session_id = session_id
        if not session_id:
            self.notify(str(strings['plan_no_session']), severity='warning')
            return

        done_skills = list(self._match_progress.get('doneSkills') or [])
        key = str(step['key'])
        if mark_done:
            if key not in done_skills:
                done_skills.append(key)
        else:
            if key in done_skills:
                done_skills.remove(key)

        payload: dict[str, Any] = {
            'doneSkills': done_skills,
            'categoryOrder': list(self._match_progress.get('categoryOrder') or list(self._match_current_roadmap.keys())),
            'skillOrders': dict(self._match_progress.get('skillOrders') or {}),
            'selectedProfession': profession,
        }
        try:
            saved = await self.client.save_roadmap_progress(session_id, payload)
        except ApiError as error:
            self.notify(format_api_error(error, self._lang, default_url=self.client.base_url), severity='error')
            return

        returned = saved.get('progress')
        if isinstance(returned, dict):
            self._match_progress = {**self._match_progress, **returned}
        else:
            self._match_progress = {**self._match_progress, **payload}

        impact: dict[str, Any] | None = None
        if mark_done and done_skills:
            with contextlib.suppress(ApiError):
                impact = await self.client.progress_impact(profession, list(self._saved_skills), done_skills)
            if impact:
                self._match_impacts[profession] = impact
        elif not done_skills:
            self._match_impacts.pop(profession, None)

        self._render_match_plan(profession)
        label = skill_label(step['skill'])
        if mark_done and impact and impact.get('ready_vacancies_after') is not None:
            self.notify(
                str(strings['plan_marked_impact_notify']).format(
                    skill=label,
                    before=impact.get('ready_vacancies_before', 0),
                    after=impact['ready_vacancies_after'],
                )
            )
        elif mark_done:
            self.notify(str(strings['plan_marked_notify']).format(skill=label))
        else:
            self.notify(str(strings['plan_unmarked_notify']).format(skill=label))

    @work(exclusive=True, group='profile-skills')
    async def _load_profile_skills_for_match(self, *, auto_run_match: bool = True) -> None:
        self._profile_skills_checked = True
        try:
            skills = await extract_profile_skills(self.client)
        except ApiError:
            return
        if not skills:
            return
        self._saved_skills = skills
        joined = ', '.join(skills)
        with contextlib.suppress(NoMatches):
            self._base().query_one('#match-input', Input).value = joined
        if self._vac_items:
            self._render_vacancies_table()
        if auto_run_match and self._match_result is None:
            self._run_match(joined)

    # ─── Applications tab & tracking ──────────────────────────────────
    @work(exclusive=True, group='track-vacancy')
    async def _track_selected_vacancy(self, item: dict[str, Any]) -> None:
        if not self.client.is_authenticated:
            self.notify(tr_ui(self._lang)['n_sign_in'], severity='warning')
            return
        payload: dict[str, Any]
        if item.get('source') and item.get('source_id'):
            payload = {'source': item['source'], 'source_id': str(item['source_id']), 'status': 'applied'}
        else:
            payload = {
                'title': str(item.get('title') or ''),
                'company': item.get('company'),
                'url': item.get('url'),
                'status': 'applied',
            }
        try:
            saved, created = await self.client.add_application(payload)
        except ApiError as error:
            self.notify(format_api_error(error, self._lang, default_url=self.client.base_url), severity='error')
            return
        self._apps_loaded = False
        self._applied_map.update(build_applied_map([saved, {**item, 'status': saved.get('status') or 'applied'}]))
        if self._vac_items:
            self._render_vacancies_table()
        self.notify(tr_ui(self._lang)['n_added' if created else 'n_tracked'].format(title=saved.get('title')))

    @work(exclusive=True, group='prefetch-apps')
    async def _prefetch_applied_map(self) -> None:
        self._applied_map_checked = True
        if not self.client.is_authenticated:
            return
        with contextlib.suppress(ApiError):
            data = await self.client.list_applications(fresh=False)
            self._applied_map = build_applied_map(list(data.get('items') or []))
            if self._vac_items:
                self._render_vacancies_table()

    @work(exclusive=True, group='applications')
    async def _load_applications(self, *, fresh: bool = False) -> None:
        base = self._base()
        strings = tr(self._lang)
        if not self.client.is_authenticated:
            self._apps_items = []
            self._apps_summary = {}
            self._apps_selected = None
            base.query_one('#apps-table', DataTable).clear()
            base.query_one('#apps-detail-body', Static).update(str(strings['apps_signed_out']))
            self._sync_apps_auth_ui()
            return
        try:
            data = await self.client.list_applications(fresh=fresh)
        except ApiError as error:
            base.query_one('#apps-detail-body', Static).update(
                f'[{RED}]{format_api_error(error, self._lang, default_url=self.client.base_url)}[/]'
            )
            return
        self._apps_loaded = True
        self._apps_items = list(data.get('items') or [])
        self._apps_summary = dict(data.get('summary') or {})
        self._applied_map = build_applied_map(self._apps_items)
        self._render_applications()

    def _render_applications(self) -> None:
        base = self._base()
        strings = tr(self._lang)
        compact_kpi = self._short or self._narrow
        summary = self._apps_summary
        reached = summary.get('reached') or {}
        ans = summary.get('answer_rate')
        ans_str = f'{round(float(ans) * 100)}%' if isinstance(ans, (int, float)) else '—'
        base.query_one('#akpi-total', Static).update(
            _kpi_markup(str(strings['apps_total']), fmt_count(summary.get('total', len(self._apps_items))), compact=compact_kpi)
        )
        base.query_one('#akpi-interviews', Static).update(
            _kpi_markup(str(strings['apps_interviews']), fmt_count(reached.get('interview', 0)), accent='#3B82F6', compact=compact_kpi)
        )
        base.query_one('#akpi-offers', Static).update(
            _kpi_markup(str(strings['apps_offers']), fmt_count(reached.get('offer', 0)), accent=GREEN, compact=compact_kpi)
        )
        base.query_one('#akpi-rate', Static).update(
            _kpi_markup(str(strings['apps_answer_rate']), ans_str, compact=compact_kpi)
        )

        table = base.query_one('#apps-table', DataTable)
        self._start_table(table, 'apps')
        filtered = [
            item for item in self._apps_items
            if not self._apps_status_filter or item.get('status') == self._apps_status_filter
        ]
        room = self._table_room('#apps-table', 0.6, 4) - 22  # without the status and the date
        comp_w = max(8, min(20, room // 3))
        title_w = max(12, room - comp_w)
        first: dict[str, Any] | None = None
        for item in filtered:
            raw_t = str(item.get('title') or '')
            raw_c = str(item.get('company') or '—')
            st = str(item.get('status') or '')
            upd = fmt_short_day(str(item.get('updated_at') or ''), self._lang) or '—'
            status = Text(fmt_app_status(st, self._lang), style=STATUS_STYLES.get(st, TEXT))
            table.add_row(_clip(raw_t, title_w), _clip(raw_c, comp_w), status, upd, key=str(item['id']))
            if first is None:
                first = item
        zone = base.query_one('#apps-list-zone', Vertical)
        shown = tr_ui(self._lang)['shown'].format(shown=len(filtered), total=len(self._apps_items))
        zones = strings['zones']
        assert isinstance(zones, dict)
        zone.border_title = f'{zones["apps_list"]} · {shown}'
        if first:
            self._show_application_detail(first)
        else:
            self._apps_selected = None
            base.query_one('#apps-detail-body', Static).update(str(strings['apps_empty']))
            self._sync_apps_auth_ui()

    def _show_application_detail(self, item: dict[str, Any]) -> None:
        self._apps_selected = item
        ui = tr_ui(self._lang)
        out = Text()
        out.append(str(item.get('title') or '') + '\n', style='bold #FAFAFA')
        meta = [item.get('company') or '', local_profession(str(item.get('profession') or ''), self._lang)]
        out.append(' · '.join(p for p in meta if p) + '\n\n', style=TEXT_SOFT)
        st = str(item.get('status') or '')
        out.append(f"{ui['status']}: ", style=TEXT_MUTED)
        out.append(fmt_app_status(st, self._lang) + '\n', style=f'bold {STATUS_STYLES.get(st, TEXT)}')
        if item.get('reason'):
            out.append(f"{ui['reason']}: {item['reason']}\n", style=AMBER)
        if item.get('note'):
            out.append(f"\n{ui['note']}:\n  {item['note']}\n", style=TEXT)
        skills = item.get('skills') or []
        if skills:
            out.append(f"\n{ui['skills']}: ", style=TEXT_MUTED)
            out.append(', '.join(skill_label(str(s)) for s in skills[:10]) + '\n', style=TEXT_SOFT)
        history = item.get('history') or []
        if history:
            steps = ' → '.join(fmt_app_status(str(ev.get('status') or ''), self._lang) for ev in history)
            out.append(f"\n{ui['history']}: {steps}\n", style=TEXT_MUTED)
        url = str(item.get('url') or '')
        if url:
            out.append(f"\n{ui['link']}: ", style=TEXT_MUTED)
            out.append(url, style=f'underline #A1A1AA link {url}')
        missing = (self._apps_summary.get('missing_in_rejections') or [])[:4]
        if missing:
            out.append(f"\n\n{ui['rejections']}: ", style=AMBER)
            out.append(', '.join(f"{skill_label(m['skill'])} ({m['rejections']})" for m in missing), style=TEXT_SOFT)
        self._base().query_one('#apps-detail-body', Static).update(out)
        self._sync_apps_auth_ui()
        for status_key in ('applied', 'interview', 'offer', 'rejected', 'no_response'):
            with contextlib.suppress(NoMatches):
                self._base().query_one(f'#ast-{status_key}', Button).set_class(status_key == st, '-selected')

    @work(exclusive=True, group='app-status')
    async def _update_application_status(self, app_id: str, new_status: str) -> None:
        try:
            updated = await self.client.update_application(app_id, {'status': new_status})
        except ApiError as error:
            self.notify(format_api_error(error, self._lang, default_url=self.client.base_url), severity='error')
            return
        self.notify(tr_ui(self._lang)['n_status'].format(status=fmt_app_status(str(updated.get('status') or ''), self._lang)))
        self._load_applications(fresh=True)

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
            self._render_vacancies_table()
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

    @on(Input.Changed, '#market-prof-search')
    def _on_prof_search(self, event: Input.Changed) -> None:
        self._prof_filter = event.value
        self._populate_professions_table()

    @on(Input.Changed, '#vac-search')
    def _on_vac_search(self, event: Input.Changed) -> None:
        self._vac_query = event.value
        self._schedule_vac_search(immediate=False)

    @on(Input.Submitted, '#vac-search')
    def _on_vac_search_submit(self, event: Input.Submitted) -> None:
        self._vac_query = event.value
        self._schedule_vac_search(immediate=True)
        self._active_table().focus()

    @on(Input.Submitted, '#match-input')
    def _on_match_submit(self, event: Input.Submitted) -> None:
        self._run_match(event.value)
        self._active_table().focus()

    @on(DataTable.RowHighlighted, '#market-prof-table')
    def _on_market_prof_highlight(self, event: DataTable.RowHighlighted) -> None:
        if self._populating_profs:
            return
        key = event.row_key.value
        if key is None:
            return
        picked = None if key == ALL_PROFESSIONS else str(key)
        if picked != self._selected_profession:
            self._selected_profession = picked
            self._schedule_market_load(immediate=False)

    @on(DataTable.RowSelected, '#market-prof-table')
    def _on_market_prof_select(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value
        if key is None:
            return
        self._selected_profession = None if key == ALL_PROFESSIONS else str(key)
        self._schedule_market_load(immediate=True)

    @on(DataTable.RowSelected, '#juniors-prof-table')
    @on(DataTable.RowHighlighted, '#juniors-prof-table')
    def _on_juniors_prof_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is not None:
            self._juniors_selected_prof = str(key)

    @on(DataTable.RowSelected, '#vac-table')
    @on(DataTable.RowHighlighted, '#vac-table')
    def _on_vac_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is None:
            return
        idx = int(str(key))
        if 0 <= idx < len(self._vac_items):
            self._show_vacancy_detail(self._vac_items[idx])

    @on(DataTable.RowSelected, '#match-table')
    @on(DataTable.RowHighlighted, '#match-table')
    def _on_match_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is not None:
            self._select_match_profession(str(key))

    @on(DataTable.RowSelected, '#apps-table')
    @on(DataTable.RowHighlighted, '#apps-table')
    def _on_app_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = event.row_key.value
        if key is None:
            return
        found = next((item for item in self._apps_items if str(item.get('id')) == str(key)), None)
        if found:
            self._show_application_detail(found)
