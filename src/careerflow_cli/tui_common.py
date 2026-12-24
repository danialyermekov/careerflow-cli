"""Constants and formatting used by every part of the terminal dashboard."""
from rich.text import Text
from textual.widgets import DataTable

from careerflow_cli.charts import TEXT, TEXT_MUTED, TEXT_SOFT, fmt_money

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


def row_key(event: DataTable.RowSelected | DataTable.RowHighlighted) -> str | None:
    """The key of the row under the cursor. An empty table reports row -1, which has no key at all."""
    return event.row_key.value if event.row_key is not None else None


def _clip(text: str, width: int) -> Text:
    """A table cell cut to the width. Text, because a table reads square brackets in a plain string as markup."""
    return Text(text if len(text) <= width else text[:max(1, width - 1)].rstrip() + '…')


def _number(text: str, style: str = '') -> Text:
    """A table cell with a number: right-aligned, so that digits of the same rank stand under each other."""
    return Text(text, style=style, justify='right')


# The columns of i18n `tables` that hold numbers.
_NUMBER_COLUMNS = {'market_prof': (1, 2), 'juniors_prof': (1, 2), 'vac': (2, 3), 'match': (0, 2)}
