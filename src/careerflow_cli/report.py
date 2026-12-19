"""`careerflow report [profession]`: generate shareable Markdown or self-contained HTML IT market reports."""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from rich.console import Console

from careerflow_cli.api import CareerFlowClient, city_label, source_name
from careerflow_cli.charts import GREEN, TEXT_MUTED, fmt_count, fmt_money, skill_label
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.i18n import country_market_label, country_short
from careerflow_cli.me import MIN_SALARY_SAMPLE
from careerflow_cli.professions import local_profession, normalize_place, resolve_profession

TOP_CITIES_NOTE = 'Employer city; may include remote jobs based abroad that accept this country.'
DEFAULT_REPORT_DAYS = 30
_SPARK_BLOCKS = '▁▂▃▄▅▆▇█'


def _resolve_report_format(args: argparse.Namespace) -> str:
    if getattr(args, 'as_json', False):
        return 'json'
    if getattr(args, 'as_html', False):
        return 'html'
    if getattr(args, 'as_md', False):
        return 'md'
    out_raw = getattr(args, 'output', None)
    if out_raw:
        ext = Path(str(out_raw)).suffix.lower()
        if ext in {'.html', '.htm'}:
            return 'html'
        if ext == '.json':
            return 'json'
        if ext in {'.md', '.markdown'}:
            return 'md'
    return 'md'


def _normalize_sources(raw: dict[str, Any] | None, *, country: str) -> list[dict[str, Any]]:
    if not isinstance(raw, dict):
        return []
    merged: dict[str, int] = {}
    for key, val in raw.items():
        if isinstance(val, (int, float)) and not isinstance(val, bool) and int(val) > 0:
            label = source_name(str(key), country=country)
            merged[label] = merged.get(label, 0) + int(val)
    return [
        {'source': k, 'count': v}
        for k, v in sorted(merged.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def _text_sparkline(values: list[int]) -> str:
    if not values:
        return ''
    lo, hi = min(values), max(values)
    span = hi - lo
    if span <= 0:
        return _SPARK_BLOCKS[3] * len(values)
    chars: list[str] = []
    for v in values:
        idx = round(((v - lo) / span) * (len(_SPARK_BLOCKS) - 1))
        chars.append(_SPARK_BLOCKS[max(0, min(len(_SPARK_BLOCKS) - 1, idx))])
    return ''.join(chars)


def _render_svg_trend(series: list[dict[str, Any]]) -> str:
    """Build a self-contained inline SVG area + polyline chart for daily open vacancies."""
    points = [
        (str(row.get('day') or ''), int(row.get('open') or 0))
        for row in series
        if isinstance(row, dict) and row.get('day') is not None
    ]
    if len(points) < 2:
        return ''
    w, h = 640, 170
    pad_l, pad_r, pad_t, pad_b = 54, 18, 18, 28
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    vals = [v for _, v in points]
    lo, hi = min(vals), max(vals)
    span = max(hi - lo, 1)

    coords: list[tuple[float, float]] = []
    for i, (_, v) in enumerate(points):
        x = pad_l + (i / (len(points) - 1)) * plot_w
        y = pad_t + plot_h - ((v - lo) / span) * plot_h
        coords.append((x, y))

    poly_pts = ' '.join(f'{x:.1f},{y:.1f}' for x, y in coords)
    area_pts = (
        f'{coords[0][0]:.1f},{pad_t + plot_h:.1f} '
        f'{poly_pts} '
        f'{coords[-1][0]:.1f},{pad_t + plot_h:.1f}'
    )
    first_day = html.escape(points[0][0], quote=True)
    last_day = html.escape(points[-1][0], quote=True)
    mid_day = html.escape(points[len(points) // 2][0], quote=True)
    hi_lbl = html.escape(fmt_count(hi), quote=True)
    lo_lbl = html.escape(fmt_count(lo), quote=True)
    end_x, end_y = coords[-1]
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="Open vacancies trend" class="trend-svg">'
        '<defs>'
        '<linearGradient id="cfArea" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#16a34a" stop-opacity="0.32"/>'
        '<stop offset="100%" stop-color="#16a34a" stop-opacity="0.02"/>'
        '</linearGradient>'
        '</defs>'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{w - pad_r}" y2="{pad_t}" stroke="#27272a" stroke-dasharray="3,4"/>'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#27272a"/>'
        f'<polygon points="{area_pts}" fill="url(#cfArea)"/>'
        f'<polyline points="{poly_pts}" fill="none" stroke="#16a34a" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{end_x:.1f}" cy="{end_y:.1f}" r="4" fill="#22c55e" stroke="#09090b" stroke-width="1.5"/>'
        f'<text x="{pad_l - 8}" y="{pad_t + 4}" text-anchor="end" fill="#a1a1aa" font-size="11">{hi_lbl}</text>'
        f'<text x="{pad_l - 8}" y="{pad_t + plot_h + 4}" text-anchor="end" fill="#a1a1aa" font-size="11">{lo_lbl}</text>'
        f'<text x="{pad_l}" y="{h - 6}" text-anchor="start" fill="#a1a1aa" font-size="11">{first_day}</text>'
        f'<text x="{pad_l + plot_w / 2:.1f}" y="{h - 6}" text-anchor="middle" fill="#a1a1aa" font-size="11">{mid_day}</text>'
        f'<text x="{w - pad_r}" y="{h - 6}" text-anchor="end" fill="#a1a1aa" font-size="11">{last_day}</text>'
        '</svg>'
    )


def render_report_markdown(payload: dict[str, Any], *, lang: str = 'en') -> str:
    """Render structured report payload into clean GitHub-flavored Markdown."""
    eff_country = str(payload['country']).lower()
    market_lbl = country_market_label(eff_country, lang)
    c_short = country_short(eff_country, lang)
    prof = payload.get('profession')
    title = (
        f'{local_profession(str(prof), lang)} · IT Market Report ({market_lbl})'
        if prof
        else f'IT Market Report · {market_lbl}'
    )
    lines: list[str] = [f'# {title}', '']

    meta_parts: list[str] = []
    if payload.get('updated'):
        meta_parts.append(f"Updated: **{payload['updated']}**")
    meta_parts.append(f"Window: **{payload['days']}d**")
    if payload.get('filters'):
        f_txt = ', '.join(f'{k}={v}' for k, v in payload['filters'].items() if v)
        if f_txt:
            meta_parts.append(f'Filters: `{f_txt}`')
    meta_parts.append('Source: [careerflow.live](https://careerflow.live)')
    lines.append(' · '.join(meta_parts))
    lines.append('')

    lines.append('## Overview')
    lines.append('')
    lines.append('| Metric | Value |')
    lines.append('| --- | ---: |')
    lines.append(
        f"| Open vacancies | **{fmt_count(payload['open'])}** "
        f"({c_short}: {fmt_count(payload['in_country'])}, remote: {fmt_count(payload['remote'])}) |"
    )
    new_7d = payload.get('new_7d')
    if new_7d is not None:
        lines.append(f"| New (7 days) | +{fmt_count(new_7d)} |")
    if payload.get('with_salary') is not None:
        lines.append(f"| With stated salary (incl. hourly) | {fmt_count(payload['with_salary'])} |")
    juniors = payload.get('juniors')
    if isinstance(juniors, dict):
        j_pct = round(float(juniors.get('share') or 0.0) * 100, 1)
        lines.append(f"| Junior openings | {fmt_count(juniors.get('open', 0))} ({j_pct}%) |")

    series = payload.get('series') or []
    if len(series) >= 2:
        vals = [int(r.get('open') or 0) for r in series]
        delta = vals[-1] - vals[0]
        sign = '+' if delta > 0 else ''
        lines.append(
            f"| Trend ({series[0]['day']} -> {series[-1]['day']}) | "
            f"`{_text_sparkline(vals)}` ({sign}{fmt_count(delta)}) |"
        )
    lines.append('')

    sources = payload.get('sources') or []
    if sources:
        src_str = ', '.join(f"{s['source']} ({fmt_count(s['count'])})" for s in sources)
        lines.append(f'**Sources:** {src_str}')
        lines.append('')

    sal = payload.get('salaries')
    if isinstance(sal, dict):
        lines.append('## Salaries')
        lines.append('')
        groups = sal.get('groups') or []
        min_n = sal.get('min_sample_per_currency', MIN_SALARY_SAMPLE)
        if groups:
            lines.append('| Currency | Sample (n) | P25 | Median | P75 |')
            lines.append('| --- | ---: | ---: | ---: | ---: |')
            for g in groups:
                cur = str(g.get('currency') or '')
                lines.append(
                    f"| {cur} | {g['count']} | {fmt_money(g['p25'], cur)} | "
                    f"**{fmt_money(g['median'], cur)}** | {fmt_money(g['p75'], cur)} |"
                )
            lines.append('')
            lines.append(
                f'_Monthly and annual postings only (`with_salary={sal.get("with_salary", 0)}`, '
                f'`min_sample_per_currency={min_n}`)._'
            )
        else:
            lines.append(
                f'_No currency group reached `min_sample_per_currency={min_n}` '
                f'(`with_salary={sal.get("with_salary", 0)}`)._'
            )
        lines.append('')

    profs = payload.get('top_professions') or []
    if profs:
        lines.append('## Top Professions')
        lines.append('')
        lines.append('| Profession | Open | Change |')
        lines.append('| --- | ---: | ---: |')
        for row in profs:
            ch = int(row.get('change') or 0)
            sign = '+' if ch > 0 else ''
            lines.append(
                f"| {local_profession(str(row['profession']), lang)} | "
                f"{fmt_count(row['open'])} | {sign}{fmt_count(ch)} |"
            )
        lines.append('')

    skills = payload.get('top_skills') or []
    if skills:
        lines.append('## Top Skills in Demand')
        lines.append('')
        lines.append('| Skill | Share | Bar |')
        lines.append('| --- | ---: | --- |')
        max_share = max((float(s['share']) for s in skills), default=1.0) or 1.0
        for row in skills:
            pct = round(float(row['share']) * 100, 1)
            blocks = max(1, round((float(row['share']) / max_share) * 16))
            lines.append(f"| {row['skill']} | {pct}% | `{'█' * blocks}` |")
        lines.append('')

    cities = payload.get('top_cities') or []
    if cities:
        lines.append('## Top Cities')
        lines.append('')
        lines.append('| City | Open |')
        lines.append('| --- | ---: |')
        for row in cities:
            lines.append(f"| {row['label']} | {fmt_count(row['count'])} |")
        lines.append('')
        lines.append(f'_{payload["top_cities_note"]}_')
        lines.append('')

    return '\n'.join(lines)


def render_report_html(payload: dict[str, Any], *, lang: str = 'en') -> str:
    """Render a self-contained single-file HTML report (zero external JS/CSS/fonts)."""
    eff_country = str(payload['country']).lower()
    market_lbl = country_market_label(eff_country, lang)
    c_short = country_short(eff_country, lang)
    prof = payload.get('profession')
    raw_title = (
        f'{local_profession(str(prof), lang)} · {market_lbl}'
        if prof
        else f'IT Market Report · {market_lbl}'
    )
    esc_title = html.escape(raw_title, quote=True)
    upd = html.escape(str(payload.get('updated') or 'n/a'), quote=True)

    filter_badges: list[str] = [f'<span class="pill">{html.escape(c_short)}</span>']
    filter_badges.append(f'<span class="pill">Updated {upd}</span>')
    filter_badges.append(f'<span class="pill">{int(payload["days"])}d window</span>')
    for fk, fv in (payload.get('filters') or {}).items():
        if fv:
            filter_badges.append(f'<span class="pill">{html.escape(f"{fk}: {fv}")}</span>')

    kpis: list[tuple[str, str, str]] = [
        (
            'Open vacancies',
            fmt_count(payload['open']),
            f"{c_short}: {fmt_count(payload['in_country'])} · Remote: {fmt_count(payload['remote'])}",
        ),
    ]
    if payload.get('new_7d') is not None:
        kpis.append(('New (7 days)', f"+{fmt_count(payload['new_7d'])}", 'Fresh postings this week'))
    if payload.get('with_salary') is not None:
        kpis.append(
            ('With salary', fmt_count(payload['with_salary']), 'Includes hourly where stated'),
        )
    juniors = payload.get('juniors')
    if isinstance(juniors, dict):
        j_pct = round(float(juniors.get('share') or 0.0) * 100, 1)
        kpis.append(('Junior open', fmt_count(juniors.get('open', 0)), f'{j_pct}% of open'))

    kpi_html = ''.join(
        f'<div class="card kpi"><div class="kpi-label">{html.escape(lbl)}</div>'
        f'<div class="kpi-val">{html.escape(val)}</div>'
        f'<div class="kpi-sub">{html.escape(sub)}</div></div>'
        for lbl, val, sub in kpis
    )

    svg_trend = _render_svg_trend(payload.get('series') or [])
    trend_section = (
        '<section class="card"><h2>Vacancy trend</h2>'
        f'<div class="chart-wrap">{svg_trend}</div></section>'
        if svg_trend
        else ''
    )

    sources = payload.get('sources') or []
    sources_html = ''
    if sources:
        pills = ''.join(
            f'<span class="src-pill"><strong>{html.escape(str(s["source"]))}</strong> '
            f'{html.escape(fmt_count(s["count"]))}</span>'
            for s in sources
        )
        sources_html = f'<section class="card"><h2>Sources</h2><div class="pill-row">{pills}</div></section>'

    sal_html = ''
    sal = payload.get('salaries')
    if isinstance(sal, dict):
        groups = sal.get('groups') or []
        min_n = int(sal.get('min_sample_per_currency', MIN_SALARY_SAMPLE))
        if groups:
            rows_html = ''.join(
                '<tr>'
                f'<td><strong>{html.escape(str(g["currency"]))}</strong></td>'
                f'<td class="num">n={int(g["count"])}</td>'
                f'<td class="num">{html.escape(fmt_money(g["p25"], str(g["currency"])))}</td>'
                f'<td class="num accent">{html.escape(fmt_money(g["median"], str(g["currency"])))}</td>'
                f'<td class="num">{html.escape(fmt_money(g["p75"], str(g["currency"])))}</td>'
                '</tr>'
                for g in groups
            )
            sal_body = (
                '<table><thead><tr><th>Currency</th><th class="num">Sample</th>'
                '<th class="num">P25</th><th class="num">Median</th><th class="num">P75</th></tr></thead>'
                f'<tbody>{rows_html}</tbody></table>'
            )
        else:
            sal_body = (
                f'<p class="muted">No currency reached min_sample={min_n} '
                f'(with_salary={int(sal.get("with_salary") or 0)}).</p>'
            )
        sal_html = (
            '<section class="card"><h2>Monthly salary spread</h2>'
            f'{sal_body}'
            f'<p class="note">Monthly &amp; annual salaries only · min_sample={min_n} per currency.</p>'
            '</section>'
        )

    profs = payload.get('top_professions') or []
    profs_html = ''
    if profs:
        p_rows = []
        for row in profs:
            ch = int(row.get('change') or 0)
            cls = 'pos' if ch > 0 else ('neg' if ch < 0 else 'muted')
            sign = '+' if ch > 0 else ''
            p_rows.append(
                '<tr>'
                f'<td>{html.escape(local_profession(str(row["profession"]), lang))}</td>'
                f'<td class="num">{html.escape(fmt_count(row["open"]))}</td>'
                f'<td class="num {cls}">{html.escape(sign + fmt_count(ch))}</td>'
                '</tr>'
            )
        profs_html = (
            '<section class="card"><h2>Top professions</h2>'
            '<table><thead><tr><th>Profession</th><th class="num">Open</th><th class="num">Change</th></tr></thead>'
            f'<tbody>{"".join(p_rows)}</tbody></table></section>'
        )

    skills = payload.get('top_skills') or []
    skills_html = ''
    if skills:
        max_share = max((float(s['share']) for s in skills), default=1.0) or 1.0
        s_rows = []
        for row in skills:
            pct = round(float(row['share']) * 100, 1)
            bar_w = max(3.0, min(100.0, (float(row['share']) / max_share) * 100.0))
            s_rows.append(
                '<div class="bar-row">'
                f'<span class="bar-name">{html.escape(str(row["skill"]))}</span>'
                f'<div class="bar-track"><div class="bar-fill" style="width:{bar_w:.1f}%"></div></div>'
                f'<span class="bar-val">{pct:.1f}%</span>'
                '</div>'
            )
        skills_html = f'<section class="card"><h2>Top skills in demand</h2>{"".join(s_rows)}</section>'

    cities = payload.get('top_cities') or []
    cities_html = ''
    if cities:
        c_rows = ''.join(
            '<tr>'
            f'<td>{html.escape(str(row["label"]))}</td>'
            f'<td class="num">{html.escape(fmt_count(row["count"]))}</td>'
            '</tr>'
            for row in cities
        )
        cities_html = (
            '<section class="card"><h2>Top cities</h2>'
            '<table><thead><tr><th>City</th><th class="num">Open</th></tr></thead>'
            f'<tbody>{c_rows}</tbody></table>'
            f'<p class="note">{html.escape(str(payload["top_cities_note"]))}</p>'
            '</section>'
        )

    return f"""<!DOCTYPE html>
<html lang="{html.escape(lang, quote=True)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — CareerFlow</title>
<style>
  :root {{
    --bg: #09090b; --card: #111114; --border: #27272a;
    --text: #fafafa; --muted: #a1a1aa; --accent: #16a34a; --accent-hi: #22c55e; --neg: #ef4444;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px 18px 48px; background: var(--bg); color: var(--text);
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    line-height: 1.5;
  }}
  .wrap {{ max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }}
  header {{ display: flex; flex-direction: column; gap: 10px; padding-bottom: 6px; border-bottom: 1px solid var(--border); }}
  h1 {{ margin: 0; font-size: 1.65rem; letter-spacing: -0.02em; }}
  h2 {{ margin: 0 0 12px; font-size: 1.02rem; color: var(--text); font-weight: 600; }}
  .pill-row {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .pill, .src-pill {{
    display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 0.8rem;
    background: #18181b; border: 1px solid var(--border); color: var(--muted);
  }}
  .src-pill strong {{ color: var(--text); font-weight: 600; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }}
  .two-col {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }}
  .card {{ background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px 18px; }}
  .kpi-label {{ font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
  .kpi-val {{ font-size: 1.6rem; font-weight: 700; color: var(--accent-hi); margin: 4px 0 2px; }}
  .kpi-sub {{ font-size: 0.8rem; color: var(--muted); }}
  .chart-wrap {{ width: 100%; overflow-x: auto; }}
  .trend-svg {{ width: 100%; height: auto; display: block; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 0.9rem; }}
  th, td {{ padding: 7px 6px; border-bottom: 1px solid #1f1f23; text-align: left; }}
  th {{ color: var(--muted); font-weight: 500; font-size: 0.8rem; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .accent {{ color: var(--accent-hi); font-weight: 600; }}
  .pos {{ color: var(--accent-hi); }}
  .neg {{ color: var(--neg); }}
  .muted {{ color: var(--muted); }}
  .bar-row {{ display: grid; grid-template-columns: 128px 1fr 48px; gap: 10px; align-items: center; margin: 6px 0; font-size: 0.88rem; }}
  .bar-name {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
  .bar-track {{ height: 9px; background: #1f1f23; border-radius: 999px; overflow: hidden; }}
  .bar-fill {{ height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent-hi)); border-radius: 999px; }}
  .bar-val {{ text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }}
  .note {{ margin: 10px 0 0; font-size: 0.78rem; color: var(--muted); }}
  footer {{ text-align: center; font-size: 0.8rem; color: var(--muted); padding-top: 8px; }}
  footer a {{ color: var(--accent-hi); text-decoration: none; }}
  @media print {{
    :root {{ --bg: #ffffff; --card: #ffffff; --border: #e4e4e7; --text: #09090b; --muted: #52525b; }}
  }}
</style>
</head>
<body>
<main class="wrap">
  <header>
    <h1>{esc_title}</h1>
    <div class="pill-row">{''.join(filter_badges)}</div>
  </header>
  <section class="kpi-grid">{kpi_html}</section>
  {trend_section}
  {sal_html}
  <div class="two-col">
    {skills_html}
    {profs_html or cities_html}
  </div>
  {cities_html if profs_html else ''}
  {sources_html}
  <footer>Generated with <code>careerflow report</code> · Data updated daily on <a href="https://careerflow.live">careerflow.live</a></footer>
</main>
</body>
</html>
"""


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(content)
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


async def run_report(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str = 'kz',
) -> int:
    """Execute `careerflow report [profession]`."""
    eff_country = normalize_country(country or cfg.country)
    canonical = resolve_profession(args.profession) if getattr(args, 'profession', None) else None
    place = normalize_place(args.place) if getattr(args, 'place', None) else (cfg.default_place or None)
    level = getattr(args, 'level', None)
    days = max(7, min(90, int(getattr(args, 'days', DEFAULT_REPORT_DAYS) or DEFAULT_REPORT_DAYS)))
    fmt = _resolve_report_format(args)

    tasks: list[Any] = [
        client.market_history(profession=canonical, place=place, level=level, days=days, country=eff_country),
        client.market_vacancies(profession=canonical, place=place, level=level, country=eff_country, limit=1),
    ]
    unfiltered_for_juniors = not place and not level
    if unfiltered_for_juniors:
        tasks.append(client.market_juniors(country=eff_country))
    if canonical is not None:
        tasks.append(client.market_salaries(canonical, place=place, level=level, country=eff_country))

    results = await asyncio.gather(*tasks)
    history: dict[str, Any] = results[0]
    vac_meta: dict[str, Any] = results[1]
    idx = 2
    juniors_raw: dict[str, Any] | None = None
    if unfiltered_for_juniors:
        juniors_raw = results[idx]
        idx += 1
    salary_raw: dict[str, Any] | None = None
    if canonical is not None:
        salary_raw = results[idx]

    snap = history.get('snapshot') or {}
    raw_sources = snap.get('sources') or vac_meta.get('sources')
    sources = _normalize_sources(raw_sources, country=eff_country)

    juniors_info: dict[str, Any] | None = None
    if isinstance(juniors_raw, dict):
        if canonical is not None:
            j_row = next(
                (p for p in (juniors_raw.get('professions') or []) if p.get('profession') == canonical),
                None,
            )
            if isinstance(j_row, dict):
                juniors_info = {
                    'open': int(j_row.get('junior') or 0),
                    'share': float(j_row.get('share') or 0.0),
                }
        else:
            j_open = int(juniors_raw.get('junior') or 0)
            m_open = int(juniors_raw.get('open') or snap.get('open') or 0)
            j_share = float(juniors_raw['share']) if 'share' in juniors_raw else (round(j_open / m_open, 4) if m_open > 0 else 0.0)
            juniors_info = {
                'open': j_open,
                'share': j_share,
            }

    salaries_info: dict[str, Any] | None = None
    if isinstance(salary_raw, dict):
        salaries_info = {
            'with_salary': int(salary_raw.get('with_salary') or 0),
            'min_sample_per_currency': MIN_SALARY_SAMPLE,
            'groups': list(salary_raw.get('groups') or []),
        }

    top_skills = [
        {
            'skill': skill_label(str(row.get('skill') or '')),
            'share': float(row.get('share') or 0.0),
        }
        for row in (history.get('skills') or [])[:15]
        if str(row.get('skill') or '').strip()
    ]

    top_professions: list[dict[str, Any]] = []
    if canonical is None:
        raw_profs = list(history.get('professions') or [])
        raw_profs.sort(key=lambda r: (-int(r.get('open') or 0), str(r.get('profession') or '')))
        top_professions = [
            {
                'profession': str(r.get('profession') or ''),
                'open': int(r.get('open') or 0),
                'change': int(r.get('change') or 0),
            }
            for r in raw_profs[:12]
            if r.get('profession')
        ]

    raw_cities = [
        row for row in (vac_meta.get('cities') or [])
        if isinstance(row, dict) and str(row.get('city') or '').strip()
    ]
    raw_cities.sort(key=lambda r: (-int(r.get('count') or 0), str(r.get('city') or '')))
    top_cities = [
        {
            'city': str(r['city']),
            'label': city_label(str(r['city']), lang),
            'count': int(r.get('count') or 0),
        }
        for r in raw_cities[:10]
    ]

    series_list = list(history.get('series') or [])
    real_recent = [pt for pt in series_list[-7:] if isinstance(pt, dict) and not pt.get('reconstructed')]
    new_7d: int | None = (
        int(snap['new_7d'])
        if isinstance(snap.get('new_7d'), int)
        else (sum(int(pt.get('new') or 0) for pt in real_recent) if real_recent else None)
    )

    active_filters = {k: v for k, v in (('place', place), ('level', level)) if v}
    payload: dict[str, Any] = {
        'country': eff_country.upper(),
        'profession': canonical,
        'updated': history.get('updated') or vac_meta.get('updated'),
        'days': days,
        'filters': active_filters,
        'open': int(snap.get('open') or vac_meta.get('total') or 0),
        'in_country': int(snap.get('country') or 0),
        'remote': int(snap.get('remote') or 0),
        'new_7d': new_7d,
        'with_salary': vac_meta.get('with_salary'),
        'sources': sources,
        'juniors': juniors_info,
        'salaries': salaries_info,
        'series': series_list,
        'top_professions': top_professions,
        'top_skills': top_skills,
        'top_cities': top_cities,
        'top_cities_note': TOP_CITIES_NOTE,
    }

    if fmt == 'json':
        rendered = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    elif fmt == 'html':
        rendered = render_report_html(payload, lang=lang)
    else:
        rendered = render_report_markdown(payload, lang=lang)

    out_raw = getattr(args, 'output', None)
    if out_raw:
        out_path = Path(str(out_raw))
        _write_atomic(out_path, rendered)
        console.print(f'[bold {GREEN}]Wrote {fmt.upper()} report to {out_path}[/]')
        console.print(f'[{TEXT_MUTED}]Open in a browser or paste directly into Notion, Obsidian, or GitHub.[/]')
        return 0

    sys.stdout.write(rendered)
    return 0
