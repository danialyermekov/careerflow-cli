"""The Match tab: professions for your skills and the learning plan."""
import contextlib
from typing import Any

from rich.text import Text
from textual import on, work
from textual.css.query import NoMatches
from textual.widgets import Button, ContentSwitcher, DataTable, Input, Static

from careerflow_cli.api import ApiError
from careerflow_cli.charts import AMBER, GREEN, TEXT, TEXT_MUTED, TEXT_SOFT, bar_line, fmt_count, skill_label
from careerflow_cli.config import save_config
from careerflow_cli.i18n import fmt_short_day, fmt_vacancies_gain, format_api_error, tr, tr_ui
from careerflow_cli.personal import (
    extract_profile_skills,
    extract_roadmap,
    main_course,
    match_notes,
    order_steps,
    result_country,
    step_dates,
)
from careerflow_cli.professions import local_profession
from careerflow_cli.tui_base import TuiBase
from careerflow_cli.tui_common import _clip, _number, row_key


class MatchTab(TuiBase):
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
            result = await self.client.recommend(skills, lang=self._lang, country=self._country)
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
                fetched = await self.client.learning_path(top_prof, skills, lang=self._lang, country=result_country(result))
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
            fetched = await self.client.learning_path(profession, list(self._saved_skills), lang=lang, country=result_country(self._match_result))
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
        for note in match_notes(self._match_result, self._saved_skills, self._lang)[0]:
            out.append(note + '\n', style=AMBER)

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
                impact = await self.client.progress_impact(profession, list(self._saved_skills), done_skills,
                                                           country=result_country(self._match_result))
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

    @on(Input.Submitted, '#match-input')
    def _on_match_submit(self, event: Input.Submitted) -> None:
        self._run_match(event.value)
        self._active_table().focus()

    @on(DataTable.RowSelected, '#match-table')
    @on(DataTable.RowHighlighted, '#match-table')
    def _on_match_pick(self, event: DataTable.RowSelected | DataTable.RowHighlighted) -> None:
        key = row_key(event)
        if key is not None:
            self._select_match_profession(str(key))
