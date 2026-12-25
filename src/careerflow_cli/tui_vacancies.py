"""The Vacancies tab: the list, its filters and saved searches."""
import contextlib
from typing import Any

from rich.text import Text
from textual import on, work
from textual.containers import Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, ContentSwitcher, DataTable, Input, Static

from careerflow_cli.api import VACANCY_SOURCES, WORK_FORMATS, ApiError, city_label, salary_sort_key, source_name
from careerflow_cli.charts import GREEN, TEXT, TEXT_MUTED, TEXT_SOFT, fmt_count, skill_label
from careerflow_cli.config import normalize_country
from careerflow_cli.export import (
    applied_status_for,
    applied_to_same_job,
    format_vacancy_age,
    format_vacancy_eligibility,
    format_vacancy_place,
    format_vacancy_salary,
    format_work_format,
)
from careerflow_cli.fit import VacancyFit, fit_from_match_item, fit_sort_key, normalize_skill
from careerflow_cli.i18n import country_market_label, country_name, fmt_app_status, fmt_short_day, tr, tr_cli, tr_ui
from careerflow_cli.personal import STATUS_STYLES
from careerflow_cli.professions import local_profession
from careerflow_cli.searches import load_searches
from careerflow_cli.tui_base import TuiBase
from careerflow_cli.tui_common import (
    ALL_PROFESSIONS,
    TUI_CITIES,
    TUI_CITIES_BY_COUNTRY,
    VAC_SORTS,
    _clip,
    _number,
    row_key,
)
from careerflow_cli.tui_screens import ProfessionPickerScreen, SavedSearchPickerScreen


def _filters_not_shown(spec: dict[str, Any]) -> list[str]:
    """The filters of a saved search this tab has no control for: `careerflow search run` applies them."""
    names = [f'--{key.replace("_", "-")}' for key in ('eligibility', 'min_salary', 'exclude', 'since', 'dedupe', 'hide_applied') if spec.get(key)]
    if isinstance(spec.get('profession'), list) and len(spec['profession']) > 1:
        names.append('--profession')
    if spec.get('missing_max') is not None and int(spec['missing_max']) != 1:
        names.append('--missing-max')
    return names


class VacanciesTab(TuiBase):
    def _sync_default_place_pills(self) -> None:
        if not self._market_place:
            return
        mp = {'country': 'mf-place-kz', 'remote': 'mf-place-remote'}.get(self._market_place, 'mf-place-all')
        for pid in ('mf-place-all', 'mf-place-kz', 'mf-place-remote'):
            self.query_one(f'#{pid}', Button).set_class(pid == mp, '-selected')
        vp = {'country': 'vf-place-kz', 'remote': 'vf-place-remote'}.get(self._vac_place, 'vf-place-all')
        for pid in ('vf-place-all', 'vf-place-kz', 'vf-place-remote'):
            self.query_one(f'#{pid}', Button).set_class(pid == vp, '-selected')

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
        idx = (choices.index(self._vac_source) + 1) % len(choices) if self._vac_source in choices else 0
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
        idx = (choices.index(self._vac_format) + 1) % len(choices) if self._vac_format in choices else 0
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
        self._load_vacancies(reset=True)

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
        if left_out := _filters_not_shown(spec):
            self.notify(str(tr(self._lang)['saved_left_out']).format(filters=', '.join(left_out)), severity='warning', timeout=10)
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
        query: dict[str, Any] = {
            'profession': self._vac_profession,
            'place': self._vac_place or None,
            'level': self._vac_level or None,
            'city': self._vac_city or None,
            'work_format': self._vac_format or None,
            'q': self._vac_query or None,
            'has_salary': True if self._vac_salary_only else None,
            'source': self._vac_source or None,
            'country': self._country,
            'offset': 0 if reset else len(self._vac_items),
            'limit': 25,
            'fresh': fresh,
        }
        ready_only = self._vac_ready_only and bool(self._saved_skills)
        by_skills = bool(self._saved_skills) and (ready_only or self._vac_sort == 'match')
        try:
            data = await self._matching_vacancies(query, ready_only=ready_only) if by_skills else None
            if data is None:
                data = await self.client.market_vacancies(sort=self._vac_sort, **query)
        except ApiError as error:
            self._show_load_error(error)
            if reset:  # the rows on the screen answer other filters
                self._vac_items = []
                self._vac_total = 0
                self._render_vacancies_table()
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

    async def _matching_vacancies(self, query: dict[str, Any], *, ready_only: bool) -> dict[str, Any] | None:
        """The page of the whole market in the order of the skills; None from a server that cannot match them."""
        try:
            return await self.client.market_vacancies_match(
                skills=self._saved_skills,
                sort={'date': 'newest', 'match': 'fit'}.get(self._vac_sort, self._vac_sort),
                missing_max=1 if ready_only else None,
                **query,
            )
        except ApiError as error:
            if error.status_code not in {404, 405}:
                raise
            return None

    def _vacancy_fit(self, item: dict[str, Any]) -> VacancyFit:
        return fit_from_match_item(item, self._saved_skills)

    def _vacancy_cells(self, item: dict[str, Any]) -> list[Text | str]:
        """One posting in the order of i18n `tables.vac`: title, company, salary, skills, place, format, source."""
        title = str(item.get('title') or '')
        if applied_status_for(item, self._applied_map):
            title = f'✓ {title}'
        elif applied_to_same_job(item, self._applied_map):
            title = f'≈ {title}'
        salary = format_vacancy_salary(item).replace('KZT', '₸')
        fit = self._vacancy_fit(item)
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
                if (fit := self._vacancy_fit(pair[1])).total > 0 and len(fit.missing) <= 1
            ]

        if self._vac_sort == 'salary':
            indexed.sort(key=lambda pair: salary_sort_key(pair[1]), reverse=True)
        elif self._vac_sort == 'match':
            indexed.sort(
                key=lambda pair: fit_sort_key(self._vacancy_fit(pair[1])),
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
        elif same := applied_to_same_job(item, self._applied_map):
            out.append(f"{ui['tracked']}: ", style=TEXT_MUTED)
            out.append(f"{ui['tracked_same'].format(status=fmt_app_status(same, self._lang))}\n", style=TEXT_SOFT)

        sal_compact = format_vacancy_salary(item).replace('KZT', '₸')
        if sal_compact != '—':
            out.append(f"{ui['salary']}: ", style=TEXT_MUTED)
            out.append(sal_compact + '\n', style=f'bold {TEXT}')

        skills = item.get('skills') or []
        if skills:
            if self._saved_skills:
                fit = self._vacancy_fit(item)
                lacking = {normalize_skill(name) for name in fit.missing}
                have = [skill_label(str(raw)) for raw in skills if normalize_skill(str(raw)) not in lacking]
                missing = [skill_label(str(raw)) for raw in skills if normalize_skill(str(raw)) in lacking]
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

    @on(Input.Changed, '#vac-search')
    def _on_vac_search(self, event: Input.Changed) -> None:
        self._vac_query = event.value
        self._schedule_vac_search(immediate=False)

    @on(Input.Submitted, '#vac-search')
    def _on_vac_search_submit(self, event: Input.Submitted) -> None:
        self._vac_query = event.value
        self._schedule_vac_search(immediate=True)
        self._active_table().focus()

    @on(DataTable.RowSelected, '#vac-table')
    @on(DataTable.RowHighlighted, '#vac-table')
    def _on_vac_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = row_key(event)
        if key is None:
            return
        idx = int(str(key))
        if 0 <= idx < len(self._vac_items):
            self._show_vacancy_detail(self._vac_items[idx])
