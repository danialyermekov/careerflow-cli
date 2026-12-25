import pytest

from careerflow_cli.art import LOGO_BIG, render_small_logo, render_splash_logo
from careerflow_cli.charts import (
    GREEN,
    axis_ticks,
    bar_line,
    fmt_count,
    fmt_signed,
    pixel_bars,
    pixel_line_chart,
    scale_label,
    share_limit,
    skill_label,
)


def test_splash_and_small_pixel_logos_render_expected_dimensions():
    big = render_splash_logo()
    lines = big.plain.splitlines()
    assert len(lines) == len(LOGO_BIG) // 2
    assert all(len(line) == len(LOGO_BIG[0]) for line in lines)
    assert any(ch in big.plain for ch in ('█', '▀', '▄'))

    small = render_small_logo()
    assert len(small.plain.splitlines()) == 5


def test_pixel_line_chart_and_bars_handle_normal_and_empty_inputs():
    points = [
        {'day': '2026-12-15', 'open': 900},
        {'day': '2026-12-16', 'open': 950},
        {'day': '2026-12-17', 'open': 1200},
    ]
    rows = pixel_line_chart(points, width=30, height=5).plain.split('\n')
    assert len(rows) == 6 and all(len(row) <= 30 for row in rows)
    # Round marks that stand on their own rows, the days in words.
    assert [row.split()[0] for row in rows if row[:5].strip()][:1] == ['1'] and rows[0].startswith('1 200')
    assert rows[-1].split() == ['15', 'Dec', '17', 'Dec'] or rows[-1].split() == ['15', 'Dec', '16', 'Dec', '17', 'Dec']
    assert '17 дек' in pixel_line_chart(points, width=30, height=5, lang='ru').plain
    assert 'No daily series' in pixel_line_chart([]).plain

    bars = pixel_bars([('Python', 0.5, '50%'), ('SQL', 0.25, '25%')], label_width=10, bar_width=10)
    python, sql = bars.plain.split('\n')
    assert python == 'Python     ━━━━━━━━━━ 50%' and sql == 'SQL        ━━━━━───── 25%'
    assert 'No data' in pixel_bars([]).plain


@pytest.mark.parametrize(
    ('low', 'high', 'ticks'),
    [(4090, 4639, [4000, 4200, 4400, 4600, 4800]), (219, 4639, [0, 2000, 4000, 6000]), (5, 5, [5, 6]), (0, 0, [0, 1])],
)
def test_axis_marks_are_round_and_cover_the_values(low, high, ticks):
    assert axis_ticks(low, high) == ticks


def test_share_bars_have_a_round_scale_and_tell_close_shares_apart():
    assert [share_limit(shares) for shares in ([0.09], [0.1], [0.43, 0.2], [0.95], [])] == [0.1, 0.1, 0.5, 1.0, 0.1]
    assert scale_label(0.3) == '0–30%'
    nine, ten = (bar_line(share, 0.1, 10, 'green') for share in (0.09, 0.1))
    assert nine.spans[0].end == 9 and ten.spans[0].end == 10
    assert bar_line(0.001, 0.1, 10, 'green').plain[0] == '╸'
    bars = pixel_bars([('SQL', 0.4, '40%'), ('Python', 0.3, '30%')], highlight=['Python'])
    assert GREEN in {span.style for span in bars.spans}


def test_formatting_helpers():
    assert fmt_count(3439) == '3 439'
    assert fmt_signed(12)[0] == '+12'
    assert fmt_signed(-5)[0] == '-5'
    assert fmt_signed(0)[0] == '0'
    assert skill_label('postgresql') == 'PostgreSQL' and skill_label('python') == 'Python'


def test_the_chart_marks_the_days_whose_numbers_do_not_compare() -> None:
    points = [{'day': f'2026-12-{day}', 'open': 100 + day} for day in range(18, 26)]
    rules = [{'day': day, 'kind': 'rules', 'source': None} for day in ('2026-12-18', '2026-12-19', '2026-12-25')]
    *rows, last = pixel_line_chart(points, width=50, lang='ru', notes=rules).plain.split('\n')
    assert last == '┊ 19 дек, 25 дек: изменились правила подсчёта'  # nothing is before the first day, so it needs no mark
    assert max(row.count('┊') for row in rows) == 2
    source = {'day': '2026-12-20', 'kind': 'source', 'source': 'hh'}
    assert 'sources or counting rules' in pixel_line_chart(points, width=80, notes=[*rules, source]).plain
    assert all(len(row) <= 30 for row in pixel_line_chart(points, width=30, notes=[*rules, source]).plain.split('\n'))
    assert '┊' not in pixel_line_chart(points, width=50, notes=[{'day': '2026-11-01', 'kind': 'rules'}]).plain
