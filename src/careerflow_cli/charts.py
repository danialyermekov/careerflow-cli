"""Terminal charts: Braille line plots and thin line bars, both on scales with round marks.

Zero heavy plotting dependencies: renders cleanly in any modern terminal using CareerFlow's
monochrome zinc palette + green (#16A34A) and amber (#D97706) data accents.
"""
import math
from collections.abc import Collection, Sequence
from itertools import pairwise
from typing import Any

from rich.text import Text

from careerflow_cli.i18n import fmt_short_day, tr_cli

GREEN = '#16A34A'
GREEN_DIM = '#15803D'
AMBER = '#D97706'
RED = '#EF4444'
TEXT = '#FAFAFA'
TEXT_SOFT = '#A1A1AA'
TEXT_MUTED = '#8E8E99'  # 5.7:1 on the panels
TRACK = '#27272A'

# Braille dot bit masks for a 2x4 sub-pixel cell: (col 0..1, row 0..3) -> bit value.
_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


def fmt_count(value: float) -> str:
    return f'{round(value):,}'.replace(',', ' ')


def fmt_money(amount: float, currency: str) -> str:
    cur = currency.strip().upper()
    if cur == 'RUB':
        return f'{fmt_count(amount)} ₽'
    return f'{fmt_count(amount)} {cur or currency}'


def comparable_since(days: Sequence[str], compared_from: str | None) -> int | None:
    """Where the days that compare with the last one begin: before it a source was missing or vacancies were counted by other
    rules, so a change across it is no growth. None when only the last day is left; 0 for a server that does not say."""
    start = next((index for index, day in enumerate(days) if day >= compared_from), len(days)) if compared_from else 0
    return start if len(days) - start >= 2 else None


def new_in_week(series: Sequence[dict[str, Any]] | None) -> int | None:
    """Vacancies first seen in the last seven days; None until all seven were really counted (as on careerflow.live)."""
    week = [day for day in series or [] if isinstance(day, dict)][-7:]
    return sum(int(day.get('new') or 0) for day in week) if len(week) == 7 and not any(day.get('reconstructed') for day in week) else None


def fmt_signed(value: int) -> tuple[str, str]:
    if value > 0:
        return f'+{fmt_count(value)}', GREEN
    if value < 0:
        return f'-{fmt_count(-value)}', RED
    return '0', TEXT_MUTED


_SKILL_LABELS: dict[str, str] = {
    'sql': 'SQL', 'aws': 'AWS', 'gcp': 'GCP', 'llm': 'LLM', 'dbt': 'dbt', 'php': 'PHP',
    'c#': 'C#', 'c++': 'C++', 'powerbi': 'Power BI', 'power bi': 'Power BI',
    'react.js': 'React', 'vue.js': 'Vue', 'angular.js': 'Angular', 'node.js': 'Node.js',
    'next.js': 'Next.js', 'postgresql': 'PostgreSQL', 'mongodb': 'MongoDB',
    'javascript': 'JavaScript', 'typescript': 'TypeScript', 'ci/cd': 'CI/CD', 'ios': 'iOS',
    'android': 'Android', 'rest api': 'REST API', 'rag': 'RAG', 'numpy': 'NumPy',
    'pytorch': 'PyTorch', 'tensorflow': 'TensorFlow', 'scikit-learn': 'scikit-learn',
    'fastapi': 'FastAPI', 'graphql': 'GraphQL', 'grpc': 'gRPC', 'api': 'API', 'ml': 'ML',
    'mlops': 'MLOps', 'ai': 'AI', 'nosql': 'NoSQL', 'no-sql': 'NoSQL', 'html': 'HTML',
    'css': 'CSS', 'xml': 'XML', 'json': 'JSON', 'soap': 'SOAP', 'go': 'Go', 'mysql': 'MySQL',
    'etl': 'ETL', 'nlp': 'NLP', '1c': '1C', 'bi': 'BI', 'a/b testing': 'A/B testing',
    'bpmn': 'BPMN', 'uml': 'UML', 'vpn': 'VPN', 'itil': 'ITIL', 'tcp/ip': 'TCP/IP',
    'bigquery': 'BigQuery', 'clickhouse': 'ClickHouse', 'iam': 'IAM', 'iso 27001': 'ISO 27001',
    'ms project': 'MS Project', 'owasp': 'OWASP', 'pmp': 'PMP', 'rabbitmq': 'RabbitMQ',
    'react native': 'React Native', 'ruby on rails': 'Ruby on Rails', 'sap': 'SAP',
    'siem': 'SIEM', 'soc': 'SOC', 'ux research': 'UX research', 'vmware': 'VMware',
    'windows server': 'Windows Server', 'active directory': 'Active Directory',
    'adobe illustrator': 'Adobe Illustrator', 'adobe indesign': 'Adobe InDesign',
    'adobe photoshop': 'Adobe Photoshop', 'microsoft 365': 'Microsoft 365',
    'adobe after effects': 'Adobe After Effects', 'bitrix': '1C-Bitrix', 'datalens': 'DataLens', 'dlp': 'DLP',
    'dwh': 'DWH', 'entity framework': 'Entity Framework', 'fpga': 'FPGA', 'fstec': 'FSTEC / 152-FZ',
    'jmeter': 'JMeter', 'ms sql server': 'MS SQL Server', 'nestjs': 'NestJS', 'nginx': 'nginx',
    'pc hardware': 'PC hardware', 'plc': 'PLC / SCADA', 'pytest': 'pytest',
    'requirements': 'Requirements analysis', 'sas': 'SAS', 'unreal engine': 'Unreal Engine', 'vba': 'VBA',
    'voip': 'VoIP', 'yandex cloud': 'Yandex Cloud',
}


def skill_label(skill: str) -> str:
    return _SKILL_LABELS.get(skill.lower(), skill[:1].upper() + skill[1:])


def axis_ticks(low: float, high: float, count: int = 3) -> list[int]:
    """Round axis marks that cover the values, e.g. [4000, 4200, 4400, 4600, 4800] for 4 090 to 4 639.

    The first and the last mark are the edges of the plot, so a value is drawn where its number stands on the axis.
    An axis starts from zero unless the values change by less than half of the largest one.
    """
    bottom = 0.0 if low < high / 2 else low
    span = max(high - bottom, 1)
    magnitude = 10 ** math.floor(math.log10(span / count))
    sizes = [size * magnitude for size in (1, 2, 2.5, 5, 10)]
    step = max(1, int(next((size for size in sizes if span / size <= count and float(size).is_integer()), 10 * magnitude)))
    ticks = [int(bottom // step) * step]
    while ticks[-1] < high or len(ticks) < 2:
        ticks.append(ticks[-1] + step)
    return ticks


def salary_line(group: dict, cli: dict[str, str]) -> str:
    """A currency's median and middle half in one line of markup."""
    return cli['salary_line'].format(
        median=f"[bold #FAFAFA]{fmt_money(group['median'], group['currency'])}[/]",
        low=fmt_count(group['p25']),
        high=fmt_count(group['p75']),
        count=group['count'],
    )


def share_limit(shares: Collection[float]) -> float:
    """The scale of a list of share bars: from zero to a round share just above the largest."""
    largest = max(shares, default=0.0)
    return next((limit for limit in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8) if largest <= limit), 1.0)


def scale_label(limit: float) -> str:
    return f'0–{round(limit * 100)}%'


def pixel_line_chart(
    points: Sequence[dict],
    *,
    width: int = 44,
    height: int = 7,
    accent: str = GREEN,
    lang: str = 'en',
    empty: str = 'No daily series available yet.',
    notes: Collection[dict[str, Any]] = (),
) -> Text:
    """Draw a high-resolution Braille line chart of the open vacancies by day, `width` cells wide with its axis. `notes` are
    the days when a source was added or the counting rules changed: each is a vertical line, explained in the last line."""
    out = Text(no_wrap=True)
    if not points:
        out.append(empty, style=TEXT_MUTED)
        return out

    values = [int(point.get('open', 0)) for point in points]
    ticks = axis_ticks(min(values), max(values), count=max(1, min(4, (height - 1) // 2)))
    low, high = ticks[0], ticks[-1]
    label_w = max(len(fmt_count(tick)) for tick in ticks)
    plot_w = max(8, width - label_w - 2)
    px_w, px_h = plot_w * 2, height * 4
    canvas = [[0] * plot_w for _ in range(height)]

    def y_to_px(value: float) -> int:
        return round((high - value) / (high - low) * (px_h - 1))

    def plot(px: int, py: int) -> None:
        # Two dots thick: a single row of dots is lost on most terminal fonts.
        for y in (py, py + 1 if py + 1 < px_h else py - 1):
            canvas[y // 4][px // 2] |= _BRAILLE_BITS[y % 4][px % 2]

    if len(values) == 1:
        for px in range(px_w):
            plot(px, y_to_px(values[0]))
    else:
        coords = [(round(i * (px_w - 1) / (len(values) - 1)), y_to_px(v)) for i, v in enumerate(values)]
        for (x0, y0), (x1, y1) in pairwise(coords):
            steps = max(abs(x1 - x0), abs(y1 - y0), 1)
            for s in range(steps + 1):
                plot(round(x0 + (x1 - x0) * s / steps), round(y0 + (y1 - y0) * s / steps))

    order = [str(point.get('day', '')) for point in points]
    jumps = {str(note.get('day')): note.get('kind') for note in notes if str(note.get('day')) in order[1:]}
    columns = {round(order.index(day) * (plot_w - 1) / (len(order) - 1)) for day in jumps}

    marks = {min(height - 1, y_to_px(tick) // 4): fmt_count(tick) for tick in ticks}
    for row_idx, row in enumerate(canvas):
        out.append(f'{marks.get(row_idx, "").rjust(label_w)}  ', style=TEXT_MUTED)
        blank = '┈' if row_idx in marks else ' '
        for column, mask in enumerate(row):
            out.append(chr(0x2800 + mask) if mask else '┊' if column in columns else blank, style=accent if mask else TRACK)
        out.append('\n')

    days = [fmt_short_day(str(point.get('day', '')), lang) for point in points]
    first, middle, last = days[0], days[len(days) // 2], days[-1]
    if len(points) < 3 or len(first) + len(middle) + len(last) + 4 > plot_w:
        middle = ''
    gap = max(1, plot_w - len(first) - len(middle) - len(last))
    left = gap // 2 if middle else gap
    out.append(' ' * (label_w + 2) + first + ' ' * left + middle + ' ' * (gap - left) + last, style=TEXT_MUTED)
    if jumps:
        key = 'chart_rules' if set(jumps.values()) == {'rules'} else 'chart_changes'
        note = Text('┊ ' + tr_cli(lang)[key].format(days=', '.join(fmt_short_day(day, lang) for day in sorted(jumps)[-3:])), style=TEXT_MUTED)
        note.truncate(width, overflow='ellipsis')
        out.append('\n').append_text(note)
    return out


def bar_line(value: float, top: float, width: int, accent: str) -> Text:
    """One thin bar: half a cell is the smallest step, so rows of bars stay apart and 9% differs from 10%."""
    halves = max(0, min(width * 2, round(value / (top if top > 0 else 1.0) * width * 2)))
    if value > 0:
        halves = max(1, halves)
    out = Text()
    out.append('━' * (halves // 2) + '╸' * (halves % 2), style=accent)
    # The track is a thinner line, so that the length is readable without colours too.
    out.append('─' * (width - halves // 2 - halves % 2), style=TRACK)
    return out


def pixel_bars(
    items: Sequence[tuple[str, float, str]],
    *,
    label_width: int = 16,
    bar_width: int = 18,
    accent: str = TEXT_SOFT,
    max_value: float | None = None,
    highlight: Collection[str] = (),
    empty: str = 'No data yet.',
) -> Text:
    """Render compact horizontal bars with their values; the labels in `highlight` are drawn in green."""
    out = Text(no_wrap=True)
    if not items:
        out.append(empty, style=TEXT_MUTED)
        return out
    top = max_value if max_value is not None else max((val for _, val, _ in items), default=1.0)
    value_width = max(len(display) for _, _, display in items)
    for idx, (label, value, display) in enumerate(items):
        trimmed = label if len(label) <= label_width else label[:label_width - 1] + '…'
        out.append(trimmed.ljust(label_width) + ' ', style=TEXT)
        out.append_text(bar_line(value, top, bar_width, GREEN if label in highlight else accent))
        out.append(f' {display.rjust(value_width)}', style=TEXT_SOFT)
        if idx + 1 < len(items):
            out.append('\n')
    return out
