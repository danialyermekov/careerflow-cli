"""The list of vacancies in the terminal: a table with as many columns as fit, or two lines per posting in a narrow window."""
import textwrap
from collections.abc import Callable
from datetime import datetime
from typing import Any

from rich import box
from rich.console import Console
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import source_name
from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED, TEXT_SOFT, skill_label
from careerflow_cli.export import (
    applied_status_for,
    applied_to_same_job,
    format_vacancy_age,
    format_vacancy_eligibility,
    format_vacancy_level,
    format_vacancy_place,
    format_vacancy_salary,
)
from careerflow_cli.fit import VacancyFit
from careerflow_cli.i18n import fmt_app_status, tr_cli
from careerflow_cli.personal import STATUS_STYLES

LIST_BELOW = 72
_WIDEST = {'title': 40, 'company': 20, 'url': 60}


def fit_style(fit: VacancyFit, missing_max: int = 1) -> str:
    if fit.total == 0:
        return TEXT_MUTED
    if len(fit.missing) <= missing_max:
        return f'bold {GREEN}'
    return AMBER if fit.matched > 0 else TEXT_MUTED


def _missing(fit: VacancyFit, limit: int) -> str:
    extra = f' +{len(fit.missing) - limit}' if len(fit.missing) > limit else ''
    return ', '.join(skill_label(skill) for skill in fit.missing[:limit]) + extra or '—'


def _source(item: dict[str, Any], country: str | None) -> str:
    label = source_name(item.get('source'), url=item.get('url'), country=item.get('location_country') or country)
    also_on = item.get('also_on')
    return ' + '.join([label, *(str(name) for name in also_on if str(name))]) if isinstance(also_on, list) else label


def _salary_cell(item: dict[str, Any]) -> Text:
    salary = format_vacancy_salary(item)
    return Text(salary, style=GREEN if salary != '—' else TEXT_MUTED)


def print_vacancy_rows(
    console: Console,
    items: list[dict[str, Any]],
    *,
    title: str,
    lang: str = 'en',
    fits: list[VacancyFit] | None = None,
    applied_map: dict[str, str] | None = None,
    show_urls: bool = False,
    start_index: int = 1,
    country: str | None = None,
    now: datetime | None = None,
    missing_limit: int = 4,
    style_of_fit: Callable[[VacancyFit], str] = fit_style,
) -> None:
    cli = tr_cli(lang)
    width = console.width
    as_list = width < LIST_BELOW or (show_urls and width < 130)

    def title_cell(item: dict[str, Any]) -> Text:
        url = str(item.get('url') or '')
        cell = Text(str(item.get('title') or ''), style=f'link {url}' if url and not show_urls else '')
        status = applied_status_for(item, applied_map)
        if status:
            cell.append(f' [{fmt_app_status(status, lang)}]', style=f'bold {STATUS_STYLES.get(status, TEXT_MUTED)}')
        elif same := applied_to_same_job(item, applied_map):
            cell.append(f' [{cli["vac_same_job"].format(status=fmt_app_status(same, lang))}]', style=TEXT_MUTED)
        return cell

    if as_list:
        console.print(Text(title, style='bold'))
        for index, item in enumerate(items):
            number = f'{index + start_index}. '
            indent = (0, 0, 0, len(number))
            console.print(Text(number, style=TEXT_MUTED).append_text(title_cell(item)))
            facts = [str(item.get('company') or '—'), format_vacancy_place(item, lang=lang), format_vacancy_salary(item)]
            line = Text(' · '.join(fact for fact in facts if fact != '—'), style=TEXT_SOFT)
            if fits is not None:
                line.append(' · ', style=TEXT_MUTED).append(fits[index].label, style=style_of_fit(fits[index]))
            console.print(Padding(line, indent))
            if show_urls and item.get('url'):
                console.print(Text(' ' * len(number) + str(item['url']), style=TEXT_MUTED), soft_wrap=True)
        return

    # Every column with the room it needs, in the order in which they join while the table fits the window.
    ages = [format_vacancy_age(item.get('published_at'), lang, now=now) for item in items]
    columns: dict[str, tuple[str, int, list[Any]]] = {
        'number': ('#', len(str(len(items) + start_index - 1)), [str(index + start_index) for index in range(len(items))]),
        'title': (cli['col_title'], 22, [title_cell(item) for item in items]),
        'salary': (cli['vac_col_salary'], 8, [_salary_cell(item) for item in items]),
    }
    if fits is not None:
        columns['fit'] = (cli['vac_col_fit'], 5, [Text(fit.label, style=style_of_fit(fit)) for fit in fits])
    columns['company'] = (cli['col_company'], 10, [Text(str(item.get('company') or '—')) for item in items])
    columns['place'] = (cli['col_place'], 10, [format_vacancy_place(item, lang=lang) for item in items])
    if show_urls:
        columns['url'] = ('URL', 24, [str(item.get('url') or '') for item in items])
    columns['source'] = (cli['col_source'], 9, [_source(item, country) for item in items])
    columns['age'] = (cli['vac_col_age'], 5, ages)
    if fits is not None:
        columns['missing'] = (cli['vac_col_missing'], 20, [_missing(fit, missing_limit) for fit in fits])
    columns['level'] = (cli['vac_col_level'], 4, [format_vacancy_level(item) for item in items])
    if any(format_vacancy_eligibility(item, lang) for item in items):
        columns['eligibility'] = (cli['vac_col_eligibility'], 6, [format_vacancy_eligibility(item, lang) or '—' for item in items])

    shown: dict[str, int] = {}  # column -> its width
    leasts: dict[str, int] = {}
    used = 1
    for name, (header, least, cells) in columns.items():
        if name in ('salary', 'fit', 'age', 'level'):  # never broken into two lines
            least = max(least, *(len(str(cell)) for cell in cells), 0)
        least = max(least, *(len(word) for word in header.split()))
        if used + least + 3 > width:
            break
        leasts[name] = least
        shown[name] = max(least, min(_WIDEST.get(name, 24), max((len(str(cell)) for cell in cells), default=0)))
        used += least + 3
    excess = sum(shown.values()) + 3 * len(shown) + 1 - width
    for name in ('missing', 'company', 'place', 'title', 'source', 'eligibility', 'url'):
        if name in shown and excess > 0:
            cut = min(excess, shown[name] - leasts[name])
            shown[name] -= cut
            excess -= cut

    table = Table(title=Text(title), border_style='#27272A', header_style='bold #A1A1AA', box=box.HEAVY_HEAD if width >= 100 else box.SIMPLE_HEAD)
    order = ('number', 'title', 'company', 'level', 'place', 'eligibility', 'salary', 'age', 'fit', 'missing', 'source', 'url')
    names = [name for name in order if name in shown]
    for name in names:
        table.add_column(
            columns[name][0],
            justify='right' if name in ('number', 'salary', 'age', 'fit') else 'left',
            style=TEXT_MUTED if name in ('number', 'level', 'eligibility', 'age', 'missing', 'url') else '',
            width=shown[name],
            overflow='fold' if name == 'url' else 'ellipsis',
        )

    def cell(name: str, index: int) -> Text:
        value = columns[name][2][index]
        if name == 'company':  # a long legal name does not make the row taller than the title does
            return Text('\n'.join(textwrap.wrap(str(value), shown[name], max_lines=2, placeholder='…', break_long_words=False)))
        if name == 'title' and fits is not None and 'missing' not in shown and fits[index].missing:
            lines = [f"{cli['vac_col_missing']}: {_missing(fits[index], limit)}" for limit in (3, 2, 1)]
            line = next((line for line in lines if len(line) <= shown['title']), lines[-1])
            return value.copy().append(f'\n{line}', style=TEXT_MUTED)
        return value if isinstance(value, Text) else Text(value)

    for index in range(len(items)):
        table.add_row(*(cell(name, index) for name in names))
    console.print(table)
