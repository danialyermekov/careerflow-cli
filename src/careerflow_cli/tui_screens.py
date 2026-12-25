"""The windows of the terminal dashboard: splash, help, pickers and sign-in."""
import asyncio
import contextlib
import time
import webbrowser
from typing import Any, ClassVar
from urllib.parse import urlencode

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.events import Click, Key, Resize
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, DataTable, Input, Static

from careerflow_cli import __version__
from careerflow_cli.analytics import skill_view
from careerflow_cli.api import ApiError, CareerFlowClient, city_label, source_name
from careerflow_cli.art import render_splash_logo
from careerflow_cli.auth_store import save_token
from careerflow_cli.charts import GREEN, RED, TEXT_MUTED, fmt_count, skill_label
from careerflow_cli.config import normalize_country
from careerflow_cli.fit import normalize_skill
from careerflow_cli.i18n import country_market_label, country_name, country_short, format_api_error, tr, tr_cli, tr_ui
from careerflow_cli.personal import course_lines, default_device_name
from careerflow_cli.professions import (
    ALIASES,
    LANGUAGE_ALIASES,
    LANGUAGES,
    PROFESSIONS,
    format_professions,
    local_profession,
    profession_slug,
)
from careerflow_cli.tui_common import ALL_PROFESSIONS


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


def _help_text(body: str) -> Group:
    """The keys and what they do in two columns, so that a long line wraps under itself in a narrow window."""
    keys, _, rest = body.partition('\n\n')
    table = Table.grid(padding=(0, 2))
    table.add_column(no_wrap=True)
    table.add_column()
    for line in keys.splitlines():
        key, _, does = line.strip().partition('   ')
        table.add_row(Text(f'  {key}'), Text(does.strip()))
    return Group(table, Text(f'\n{rest}'))


class HelpScreen(ModalScreen[None]):
    """Keyboard shortcut reference overlay opened with `?`."""

    def __init__(self, lang: str = 'en') -> None:
        super().__init__()
        self._lang = lang

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='help-box'):
            yield Static(str(strings['help_title']), id='help-title')
            with VerticalScroll(id='help-scroll'):
                yield Static(_help_text(str(strings['help_body'])), id='help-body')
            yield Static(str(strings['help_close_hint']), id='help-hint')

    def on_resize(self, event: Resize) -> None:
        # The title, the hint and the frame around the text take eight lines.
        self.query_one('#help-scroll', VerticalScroll).styles.max_height = max(3, event.size.height - 8)

    def on_mount(self) -> None:
        self.query_one('#help-scroll', VerticalScroll).focus()  # so the arrows, Page Down and End move the text

    def on_key(self, event: Key) -> None:
        if event.key in {'j', 'k'}:
            scroll = self.query_one('#help-scroll', VerticalScroll)
            (scroll.scroll_down if event.key == 'j' else scroll.scroll_up)()
        if event.key in {'escape', 'question_mark', 'q'}:
            event.stop()
            self.dismiss(None)

    def on_click(self, event: Click) -> None:
        event.stop()
        self.dismiss(None)


class ProfessionPickerScreen(ModalScreen[str | None]):
    """Fast searchable profession picker modal for filtering Vacancies (`p`)."""

    TEXTS: ClassVar[dict[str, str]] = {'title': 'picker_title', 'placeholder': 'picker_placeholder', 'columns': 'picker'}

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
        for name in PROFESSIONS + LANGUAGES:  # a language has no count here: it is counted in its professions
            if name not in by_name:
                ordered.append(name)
        self._entries: list[tuple[str, int]] = [(name, by_name.get(name, 0)) for name in ordered]
        self._row_keys: list[str] = []

    def compose(self) -> ComposeResult:
        strings = tr(self._lang)
        with Vertical(id='picker-box'):
            yield Static(str(strings[self.TEXTS['title']]), id='picker-title')
            yield Input(placeholder=str(strings[self.TEXTS['placeholder']]), id='picker-input')
            yield DataTable(id='picker-table', cursor_type='row')
            yield Static(str(strings['picker_hint']), id='picker-hint')

    def on_mount(self) -> None:
        table = self.query_one('#picker-table', DataTable)
        tables = tr(self._lang)['tables']
        assert isinstance(tables, dict)
        table.add_columns(*tables[self.TEXTS['columns']])
        self._populate('')
        self.query_one('#picker-input', Input).focus()

    def _populate(self, query: str) -> None:
        table = self.query_one('#picker-table', DataTable)
        table.clear()
        self._row_keys = []
        needle = query.strip().lower()
        alias_target = (ALIASES | LANGUAGE_ALIASES).get(needle)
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


class SkillPickerScreen(ProfessionPickerScreen):
    """The skills of the market, the most wanted first (`n`). A skill that is not listed can be typed in full."""

    # The site gives these no page of their own, because their developers have one, so its list of skills leaves them out.
    UNLISTED: ClassVar[tuple[str, ...]] = ('java', 'go', 'c#', 'c++', 'php', '1c', 'swift', 'rust', 'ruby', 'scala', 'c', 'r')

    TEXTS: ClassVar[dict[str, str]] = {'title': 'skill_picker_title', 'placeholder': 'skill_picker_placeholder', 'columns': 'skill_picker'}

    def __init__(self, skills: list[dict[str, Any]], *, lang: str = 'en') -> None:
        super().__init__([], lang=lang)
        self._entries = [(str(row['skill']), int(row.get('open') or 0)) for row in skills if row.get('skill')]
        listed = {name for name, _ in self._entries}
        self._entries += [(name, 0) for name in self.UNLISTED if name not in listed]

    def _populate(self, query: str) -> None:
        table = self.query_one('#picker-table', DataTable)
        table.clear()
        needle = query.strip().lower()
        same = normalize_skill(needle) if needle else ''  # k8s finds Kubernetes
        found = [(0 if normalize_skill(name) == same else 1 if skill_label(name).lower().startswith(needle) else 2, name, count)
                 for name, count in self._entries
                 if normalize_skill(name) == same or needle in name or needle in skill_label(name).lower()]
        self._row_keys = []
        for _, name, count in sorted(found, key=lambda row: row[0]):
            table.add_row(skill_label(name), fmt_count(count) if count else '—', key=name)
            self._row_keys.append(name)
        if found and needle and not any(rank == 0 for rank, _, _ in found):  # what was typed stays within reach, below what it is like
            table.add_row(query.strip(), '—', key=query.strip())
            self._row_keys.append(query.strip())
        if self._row_keys:
            table.move_cursor(row=0)

    def _select_highlighted(self) -> None:
        typed = self.query_one('#picker-input', Input).value.strip()
        if self._row_keys:
            super()._select_highlighted()
        elif typed:
            self.dismiss(typed)


class SkillScreen(HelpScreen):
    """One skill: who asks for it, along with what, what it pays and where to learn it.

    Textual calls the handlers of HelpScreen after these: the focus, the scrolling and the closing are its own."""

    def __init__(self, client: CareerFlowClient, skill: str, *, country: str, lang: str = 'en') -> None:
        super().__init__(lang)
        self._client, self._skill, self._country = client, skill, country
        self._courses: list[dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id='help-box'):
            yield Static(f"{tr(self._lang)['skill_picker_title']} · {country_market_label(self._country, self._lang)}", id='help-title')
            with VerticalScroll(id='help-scroll'):
                yield Static(tr_ui(self._lang)['loading'], id='help-body')
            yield Static(str(tr(self._lang)['skill_hint']), id='help-hint')

    def on_mount(self) -> None:
        self._load()

    @work(exclusive=True, group='skill')
    async def _load(self) -> None:
        body = self.query_one('#help-body', Static)
        cli = tr_cli(self._lang)
        try:
            data = await self._client.market_skill(self._skill, country=self._country)
        except ApiError as error:
            unknown = error.status_code == 404 and error.kind != 'not_offered'
            body.update(Text(cli['skill_unknown'].format(skill=self._skill) if unknown
                             else format_api_error(error, self._lang, default_url=self._client.base_url), style=TEXT_MUTED))
            return
        self._skill = str(data['skill'])
        view = [Text.from_markup(part) if isinstance(part, str) else part for part in skill_view(data, self._lang, self._country)]
        body.update(Group(*view))
        with contextlib.suppress(ApiError):  # the numbers are worth showing without the courses
            found = (await self._client.skill_courses(self._skill, lang=self._lang)).get('items') or []
            self._courses = [{**course, 'course_url': course.get('url'), 'price_type': 'free'} for course in found if course.get('url')]
        if self._courses:
            title = Text(f"\n{cli['courses_title'].format(skill=skill_label(self._skill))}", style='bold #FAFAFA')
            body.update(Group(*view, title, *course_lines(self._courses, self._lang)))
            strings = tr(self._lang)
            keys = '1' if len(self._courses) == 1 else f'1-{len(self._courses)}'
            self.query_one('#help-hint', Static).update(f"{str(strings['skill_hint_courses']).format(keys=keys)} · {strings['skill_hint']}")

    def on_click(self, event: Click) -> None:
        event.stop()
        event.prevent_default()  # the help closes on any click, and here a course is opened by one
        if event.widget is self:
            self.dismiss(None)

    def on_key(self, event: Key) -> None:
        url = ''
        if event.key in {'1', '2', '3'} and int(event.key) <= len(self._courses):
            url = str(self._courses[int(event.key) - 1]['course_url'])
        elif event.key == 'o':
            query = urlencode({'skill': self._skill, **({'country': self._country} if self._country != 'kz' else {})})
            url = f'{self._client.base_url}/market?{query}'
        if url:
            event.stop()
            with contextlib.suppress(webbrowser.Error, OSError):
                webbrowser.open(url)
            self.notify(tr_ui(self._lang)['n_opened'].format(url=url))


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
            self.query_one('#login-prompt', Static).update(Text(msg, style=RED))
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
                self.query_one('#login-status', Static).update(Text(tr_cli(self._lang)['login_denied'], style=RED))
                return
            self.query_one('#login-status', Static).update(Text(tr_cli(self._lang)['login_expired'], style=RED))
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
