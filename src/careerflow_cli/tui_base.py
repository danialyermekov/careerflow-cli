"""What the tabs of the terminal dashboard share: their state and the parts of the screen around them."""
import contextlib
from typing import TYPE_CHECKING, Any

from rich.style import Style
from rich.text import Text
from textual.app import App
from textual.css.query import NoMatches
from textual.screen import Screen
from textual.timer import Timer
from textual.widgets import ContentSwitcher, DataTable, Static

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.charts import (
    RED,
    TEXT,
    TEXT_MUTED,
    TEXT_SOFT,
    fmt_count,
    pixel_bars,
    scale_label,
    share_limit,
    skill_label,
)
from careerflow_cli.config import LANGS, UserConfig, load_config, normalize_country
from careerflow_cli.fit import normalize_skill
from careerflow_cli.i18n import country_in_short, fmt_short_day, format_api_error, tr, tr_ui
from careerflow_cli.tui_common import _NUMBER_COLUMNS, _kpi_markup, _money
from careerflow_cli.tui_screens import SplashScreen
from careerflow_cli.update_check import format_update_notice


class TuiBase(App[tuple[str, str] | None]):
    """State of every tab. CareerFlowApp in app.py adds the tabs, the keys and the layout."""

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
        self._tiny: bool = False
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
        self._width: int = 80

    def _base(self) -> Screen[Any]:
        return self.screen_stack[0]

    def _zone_size(self, selector: str, width: float, height: float) -> tuple[int, int]:
        """The room inside a panel, in cells; for a tab that has not been laid out yet, a share of the window."""
        size = self._base().query_one(selector).scrollable_content_region.size
        if size.width > 0 and size.height > 0:
            return size.width, size.height
        return max(16, int(self.size.width * width) - 4), max(4, int(self.size.height * height) - 2)

    def _table_room(self, selector: str, width: float, columns: int) -> int:
        """The cells left for the text of a table: its panel without the padding of the columns and the scrollbar."""
        return self._zone_size(selector, width, 0.6)[0] - columns * 2 - 1

    def _render_ticker(self) -> None:
        open_n, jun_n, updated = self._ticker_counts
        if not open_n and not updated:
            self._base().query_one('#hud-ticker', Static).update('')
            return
        ui = tr_ui(self._lang)
        number = Style(color='#FAFAFA', bold=True)
        parts = [Text.assemble((fmt_count(count), number), f' {ui[name]}') for count, name in ((open_n, 'hud_open'), (jun_n, 'hud_junior'))]
        if day := fmt_short_day(updated, self._lang):
            parts.append(Text(day))
        ticker = self._base().query_one('#hud-ticker', Static)
        choices = [Text(' · ').join(parts[:count]) for count in range(len(parts), 0, -1)] + [Text(fmt_count(open_n), style=number)]
        # The tabs take their width first, and it depends on the language: a number cut in half would be another number.
        ticker.update(next((text for text in choices if text.cell_len <= ticker.content_region.width), ''))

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

    def _render_update_banner(self) -> None:
        with contextlib.suppress(NoMatches):
            banner = self._base().query_one('#update-banner', Static)
            if self._available_update:
                banner.update(format_update_notice(self._available_update, lang=self._lang, tui=True))
                banner.remove_class('-hidden')
            else:
                banner.add_class('-hidden')

    def _start_table(self, table: DataTable[Any], key: str, columns: tuple[int, ...] | None = None) -> None:
        """Empty a table and give it the columns to show (indexes into i18n `tables`), numbers aligned to the right."""
        tables = tr(self._lang)['tables']
        assert isinstance(tables, dict)
        names = tables[key]
        table.clear(columns=True)
        for index in range(len(names)) if columns is None else columns:
            right = index in _NUMBER_COLUMNS.get(key, ())
            table.add_column(Text(str(names[index]), justify='right' if right else 'left'), key=str(index))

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

    if TYPE_CHECKING:  # what a tab calls in another one
        def _render_vacancies_table(self) -> None: ...
        def _track_selected_vacancy(self, item: dict[str, Any]) -> Any: ...
        def _switch_country(self, target: str, *, notify: bool = True, reload_vacancies: bool = True) -> None: ...
        def action_switch_tab(self, pane_id: str, *, skip_vac_autoload: bool = False) -> None: ...
