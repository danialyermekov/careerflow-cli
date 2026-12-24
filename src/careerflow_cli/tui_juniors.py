"""The Juniors tab."""
import webbrowser
from typing import Any

from rich.text import Text
from textual import on, work
from textual.widgets import Button, ContentSwitcher, DataTable, Static

from careerflow_cli.api import ApiError
from careerflow_cli.charts import TEXT, TEXT_MUTED, TEXT_SOFT, bar_line, fmt_count, share_limit
from careerflow_cli.i18n import country_in_short, country_market_label, country_short, tr, tr_ui
from careerflow_cli.professions import local_profession
from careerflow_cli.tui_base import TuiBase
from careerflow_cli.tui_common import TELEGRAM_JUNIORS_URL, _clip, _kpi_markup, _number, row_key


class JuniorsTab(TuiBase):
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

    @on(DataTable.RowSelected, '#juniors-prof-table')
    @on(DataTable.RowHighlighted, '#juniors-prof-table')
    def _on_juniors_prof_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = row_key(event)
        if key is not None:
            self._juniors_selected_prof = str(key)
