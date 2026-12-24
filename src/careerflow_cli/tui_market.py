"""The Market tab: professions, open vacancies over time, skills and salaries."""
import asyncio
from typing import Any

from rich.text import Text
from textual import on, work
from textual.containers import Container
from textual.widgets import DataTable, Input, Static

from careerflow_cli.api import ApiError, source_name
from careerflow_cli.charts import TEXT_MUTED, fmt_count, fmt_signed, pixel_line_chart
from careerflow_cli.i18n import country_in_short, country_market_label, country_short, fmt_short_day, tr, tr_ui
from careerflow_cli.professions import local_profession
from careerflow_cli.tui_base import TuiBase
from careerflow_cli.tui_common import ALL_PROFESSIONS, _clip, _kpi_markup, _money, _number


class MarketTab(TuiBase):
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

    @on(Input.Changed, '#market-prof-search')
    def _on_prof_search(self, event: Input.Changed) -> None:
        self._prof_filter = event.value
        self._populate_professions_table()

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
