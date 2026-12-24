"""The Applications tab and marking vacancies as applied to."""
import contextlib
from typing import Any

from rich.text import Text
from textual import on, work
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Static

from careerflow_cli.api import ApiError
from careerflow_cli.charts import AMBER, GREEN, RED, TEXT, TEXT_MUTED, TEXT_SOFT, fmt_count, skill_label
from careerflow_cli.export import build_applied_map
from careerflow_cli.i18n import fmt_app_status, fmt_short_day, format_api_error, tr, tr_ui
from careerflow_cli.personal import STATUS_STYLES
from careerflow_cli.professions import local_profession
from careerflow_cli.tui_base import TuiBase
from careerflow_cli.tui_common import _clip, _kpi_markup, row_key


class ApplicationsTab(TuiBase):
    def _sync_apps_auth_ui(self) -> None:
        base = self._base()
        authed = self.client.is_authenticated
        has_sel = authed and self._apps_selected is not None
        with contextlib.suppress(NoMatches):
            base.query_one('#apps-login-btn', Button).set_class(authed, '-hidden')
            base.query_one('#apps-logout-btn', Button).set_class(not authed, '-hidden')
            base.query_one('#apps-status-bar', Vertical).set_class(not has_sel, '-hidden')
            base.query_one('#apps-open-btn', Button).set_class(not has_sel, '-hidden')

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
                Text(format_api_error(error, self._lang, default_url=self.client.base_url), style=RED)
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

    @on(DataTable.RowSelected, '#apps-table')
    @on(DataTable.RowHighlighted, '#apps-table')
    def _on_app_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = row_key(event)
        if key is None:
            return
        found = next((item for item in self._apps_items if str(item.get('id')) == str(key)), None)
        if found:
            self._show_application_detail(found)
