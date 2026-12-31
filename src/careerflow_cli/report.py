"""`careerflow report [profession ...]`: generate shareable Markdown or self-contained HTML IT market reports."""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import sys
import tempfile
import webbrowser
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.text import Text

from careerflow_cli.api import CareerFlowClient, city_label, source_name
from careerflow_cli.charts import (
    GREEN,
    TEXT_MUTED,
    comparable_since,
    fmt_count,
    fmt_money,
    fmt_signed,
    new_in_week,
    skill_label,
)
from careerflow_cli.config import UserConfig, normalize_country
from careerflow_cli.errors import LocalError
from careerflow_cli.i18n import country_market_label, country_short
from careerflow_cli.me import MIN_SALARY_SAMPLE
from careerflow_cli.phrases import phrases
from careerflow_cli.professions import check_place_market, local_profession, normalize_place, resolve_professions

TOP_CITIES_NOTE = 'Employer city; may include remote jobs based abroad that accept this country.'
DEFAULT_REPORT_DAYS = 30
_SPARK_BLOCKS = '▁▂▃▄▅▆▇█'

_HTML_CSS = """
  :root {
    --bg: #09090b; --card: #111114; --border: #27272a;
    --text: #fafafa; --muted: #a1a1aa; --accent: #16a34a; --accent-hi: #22c55e; --neg: #ef4444;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 28px 18px 48px; background: var(--bg); color: var(--text);
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    line-height: 1.5;
  }
  .wrap { max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
  header { display: flex; flex-direction: column; gap: 10px; padding-bottom: 6px; border-bottom: 1px solid var(--border); }
  h1 { margin: 0; font-size: 1.65rem; letter-spacing: -0.02em; }
  h2 { margin: 0 0 12px; font-size: 1.02rem; color: var(--text); font-weight: 600; }
  h3 { margin: 0 0 10px; font-size: 1.18rem; color: var(--text); font-weight: 600; }
  .role-block { display: flex; flex-direction: column; gap: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
  .pill-row { display: flex; flex-wrap: wrap; gap: 8px; }
  .pill, .src-pill {
    display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 0.8rem;
    background: #18181b; border: 1px solid var(--border); color: var(--muted);
  }
  .src-pill strong { color: var(--text); font-weight: 600; }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }
  .two-col { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 16px 18px; }
  .kpi-label { font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
  .kpi-val { font-size: 1.6rem; font-weight: 700; color: var(--accent-hi); margin: 4px 0 2px; }
  .kpi-sub { font-size: 0.8rem; color: var(--muted); }
  .chart-wrap { width: 100%; overflow-x: auto; }
  .trend-svg { width: 100%; height: auto; display: block; }
  table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
  th, td { padding: 7px 6px; border-bottom: 1px solid #1f1f23; text-align: left; }
  th { color: var(--muted); font-weight: 500; font-size: 0.8rem; }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .accent { color: var(--accent-hi); font-weight: 600; }
  .pos { color: var(--accent-hi); }
  .neg { color: var(--neg); }
  .muted { color: var(--muted); }
  .bar-row { display: grid; grid-template-columns: 128px 1fr 48px; gap: 10px; align-items: center; margin: 6px 0; font-size: 0.88rem; }
  .bar-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .bar-track { height: 9px; background: #1f1f23; border-radius: 999px; overflow: hidden; }
  .bar-fill { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent-hi)); border-radius: 999px; }
  .bar-val { text-align: right; color: var(--muted); font-variant-numeric: tabular-nums; }
  .note { margin: 10px 0 0; font-size: 0.78rem; color: var(--muted); }
  footer { text-align: center; font-size: 0.8rem; color: var(--muted); padding-top: 8px; }
  footer a { color: var(--accent-hi); text-decoration: none; }
  @media print {
    :root { --bg: #ffffff; --card: #ffffff; --border: #e4e4e7; --text: #09090b; --muted: #52525b; }
  }
"""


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


def _render_svg_trend(series: list[dict[str, Any]], *, grad_id: str = 'cfArea', label: str = 'Open vacancies') -> str:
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
    safe_gid = html.escape(grad_id, quote=True)
    first_day = html.escape(points[0][0], quote=True)
    last_day = html.escape(points[-1][0], quote=True)
    mid_day = html.escape(points[len(points) // 2][0], quote=True)
    hi_lbl = html.escape(fmt_count(hi), quote=True)
    lo_lbl = html.escape(fmt_count(lo), quote=True)
    end_x, end_y = coords[-1]
    return (
        f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="{html.escape(label, quote=True)}" class="trend-svg">'
        '<defs>'
        f'<linearGradient id="{safe_gid}" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0%" stop-color="#16a34a" stop-opacity="0.32"/>'
        '<stop offset="100%" stop-color="#16a34a" stop-opacity="0.02"/>'
        '</linearGradient>'
        '</defs>'
        f'<line x1="{pad_l}" y1="{pad_t}" x2="{w - pad_r}" y2="{pad_t}" stroke="#27272a" stroke-dasharray="3,4"/>'
        f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#27272a"/>'
        f'<polygon points="{area_pts}" fill="url(#{safe_gid})"/>'
        f'<polyline points="{poly_pts}" fill="none" stroke="#16a34a" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle cx="{end_x:.1f}" cy="{end_y:.1f}" r="4" fill="#22c55e" stroke="#09090b" stroke-width="1.5"/>'
        f'<text x="{pad_l - 8}" y="{pad_t + 4}" text-anchor="end" fill="#a1a1aa" font-size="11">{hi_lbl}</text>'
        f'<text x="{pad_l - 8}" y="{pad_t + plot_h + 4}" text-anchor="end" fill="#a1a1aa" font-size="11">{lo_lbl}</text>'
        f'<text x="{pad_l}" y="{h - 6}" text-anchor="start" fill="#a1a1aa" font-size="11">{first_day}</text>'
        f'<text x="{pad_l + plot_w / 2:.1f}" y="{h - 6}" text-anchor="middle" fill="#a1a1aa" font-size="11">{mid_day}</text>'
        f'<text x="{w - pad_r}" y="{h - 6}" text-anchor="end" fill="#a1a1aa" font-size="11">{last_day}</text>'
        '</svg>'
    )


def _format_median_summary(sal: dict[str, Any] | None) -> str:
    if not isinstance(sal, dict):
        return '—'
    groups = sal.get('groups') or []
    if not groups:
        ws = int(sal.get('with_salary') or 0)
        return f'n<{sal.get("min_sample_per_currency", MIN_SALARY_SAMPLE)} ({ws})' if ws else '—'
    return ' / '.join(
        f"{fmt_money(g['median'], str(g['currency']))} (n={int(g['count'])})"
        for g in groups
    )


def _render_single_body_markdown(
    payload: dict[str, Any],
    *,
    lang: str,
    heading_prefix: str = '##',
    skills_limit: int = 15,
    cities_limit: int = 10,
    include_cities_note: bool = True,
) -> list[str]:
    eff_country = str(payload['country']).lower()
    c_short = country_short(eff_country, lang)
    say = phrases(lang)
    lines: list[str] = []

    lines.append(f'{heading_prefix} {say("Overview")}')
    lines.append('')
    lines.append('| ' + ' | '.join((say('Metric'), say('Value'))) + ' |')
    lines.append('| --- | ---: |')
    lines.append(
        f"| {say('Open vacancies')} | **{fmt_count(payload['open'])}** "
        f"({c_short}: {fmt_count(payload['in_country'])}, {say('remote')}: {fmt_count(payload['remote'])}) |"
    )
    new_7d = payload.get('new_7d')
    if new_7d is not None:
        lines.append(f"| {say('New (7 days)')} | +{fmt_count(new_7d)} |")
    if payload.get('with_salary') is not None:
        lines.append(f"| {say('With stated salary (incl. hourly)')} | {fmt_count(payload['with_salary'])} |")
    juniors = payload.get('juniors')
    if isinstance(juniors, dict):
        j_pct = round(float(juniors.get('share') or 0.0) * 100, 1)
        lines.append(f"| {say('Junior openings')} | {fmt_count(juniors.get('open', 0))} ({j_pct}%) |")

    series = payload.get('series') or []
    if len(series) >= 2:
        start = comparable_since([str(r['day']) for r in series], payload.get('compared_from'))
        series = series[start or 0:]
        vals = [int(r.get('open') or 0) for r in series]
        change = '' if start is None else f' ({fmt_signed(vals[-1] - vals[0])[0]})'
        lines.append(
            f"| {say('Trend')} ({series[0]['day']} -> {series[-1]['day']}) | "
            f'`{_text_sparkline(vals)}`{change} |'
        )
    lines.append('')

    sources = payload.get('sources') or []
    if sources:
        src_str = ', '.join(f"{s['source']} ({fmt_count(s['count'])})" for s in sources)
        lines.append(f'**{say("Sources")}:** {src_str}')
        lines.append('')

    sal = payload.get('salaries')
    if isinstance(sal, dict):
        lines.append(f'{heading_prefix} {say("Salaries")}')
        lines.append('')
        groups = sal.get('groups') or []
        min_n = sal.get('min_sample_per_currency', MIN_SALARY_SAMPLE)
        if groups:
            lines.append('| ' + ' | '.join((say('Currency'), say('Sample (n)'), 'P25', say('Median'), 'P75')) + ' |')
            lines.append('| --- | ---: | ---: | ---: | ---: |')
            for g in groups:
                cur = str(g.get('currency') or '')
                lines.append(
                    f"| {cur} | {g['count']} | {fmt_money(g['p25'], cur)} | "
                    f"**{fmt_money(g['median'], cur)}** | {fmt_money(g['p75'], cur)} |"
                )
            lines.append('')
            lines.append(
                '_' + say(
                    'Monthly and annual postings only (`with_salary={count}`, `min_sample_per_currency={n}`).',
                    count=sal.get('with_salary', 0), n=min_n,
                ) + '_'
            )
        else:
            lines.append(
                '_' + say(
                    'No currency group reached `min_sample_per_currency={n}` (`with_salary={count}`).',
                    count=sal.get('with_salary', 0), n=min_n,
                ) + '_'
            )
        lines.append('')

    profs = payload.get('top_professions') or []
    if profs:
        show_change = any(int(r.get('change') or 0) != 0 for r in profs)
        lines.append(f'{heading_prefix} {say("Top Professions")}')
        lines.append('')
        if show_change:
            lines.append('| ' + ' | '.join((say('Profession'), say('Open'), say('Change'))) + ' |')
            lines.append('| --- | ---: | ---: |')
        else:
            lines.append('| ' + ' | '.join((say('Profession'), say('Open'))) + ' |')
            lines.append('| --- | ---: |')
        for row in profs:
            name = local_profession(str(row['profession']), lang)
            if show_change:
                ch = int(row.get('change') or 0)
                sign = '+' if ch > 0 else ''
                lines.append(f"| {name} | {fmt_count(row['open'])} | {sign}{fmt_count(ch)} |")
            else:
                lines.append(f"| {name} | {fmt_count(row['open'])} |")
        lines.append('')

    skills = (payload.get('top_skills') or [])[:skills_limit]
    if skills:
        lines.append(f'{heading_prefix} {say("Top Skills in Demand")}')
        lines.append('')
        lines.append('| ' + ' | '.join((say('Skill'), say('Share'), say('Bar'))) + ' |')
        lines.append('| --- | ---: | --- |')
        max_share = max((float(s['share']) for s in skills), default=1.0) or 1.0
        for row in skills:
            pct = round(float(row['share']) * 100, 1)
            blocks = max(1, round((float(row['share']) / max_share) * 16))
            lines.append(f"| {row['skill']} | {pct}% | `{'█' * blocks}` |")
        lines.append('')

    cities = (payload.get('top_cities') or [])[:cities_limit]
    if cities:
        lines.append(f'{heading_prefix} {say("Top Cities")}')
        lines.append('')
        lines.append('| ' + ' | '.join((say('City'), say('Open'))) + ' |')
        lines.append('| --- | ---: |')
        for row in cities:
            lines.append(f"| {row['label']} | {fmt_count(row['count'])} |")
        lines.append('')
        if include_cities_note:
            lines.append(f'_{say(payload["top_cities_note"])}_')
            lines.append('')

    return lines


def render_report_markdown(payload: dict[str, Any], *, lang: str = 'en') -> str:
    """Render structured report payload (whole-market, single-role, multi-role, or multi-market) into Markdown."""
    say = phrases(lang)
    if payload.get('mode') == 'markets':
        reports: list[dict[str, Any]] = list(payload.get('reports') or [])
        market_names = ' vs '.join(country_market_label(str(r['country']).lower(), lang) for r in reports)
        prof = payload.get('profession')
        prefix = f'{local_profession(str(prof), lang)} · ' if prof else ''
        lines: list[str] = [f'# {prefix}{say("IT Market Report")} · {market_names}', '']
        meta_parts: list[str] = []
        if payload.get('updated'):
            meta_parts.append(f"{say('Updated')}: **{payload['updated']}**")
        meta_parts.append(f"{say('Window')}: **{say('{n}d', n=payload['days'])}**")
        if payload.get('filters'):
            f_txt = ', '.join(f'{k}={v}' for k, v in payload['filters'].items() if v)
            if f_txt:
                meta_parts.append(f'{say("Filters")}: `{f_txt}`')
        meta_parts.append(f"{say('Source')}: [careerflow.live](https://careerflow.live)")
        lines.append(' · '.join(meta_parts))
        lines.append('')

        lines.append(f"## {say('Market Comparison')}")
        lines.append('')
        show_jun = any(isinstance(r.get('juniors'), dict) for r in reports)
        show_sal = any(isinstance(r.get('salaries'), dict) for r in reports)
        headers = [say('Market'), say('Open (local / remote)'), say('New (7d)')]
        aligns = ['---', '---:', '---:']
        if show_jun:
            headers.append(say('Junior'))
            aligns.append('---:')
        if show_sal:
            headers.append(say('Median Salary'))
            aligns.append('---:')
        headers.append(say('Top Skills'))
        aligns.append('---')
        lines.append('| ' + ' | '.join(headers) + ' |')
        lines.append('| ' + ' | '.join(aligns) + ' |')
        for rep in reports:
            m_lbl = country_market_label(str(rep['country']).lower(), lang)
            open_cell = f"**{fmt_count(rep['open'])}** ({fmt_count(rep['in_country'])} / {fmt_count(rep['remote'])})"
            new_cell = f"+{fmt_count(rep['new_7d'])}" if rep.get('new_7d') is not None else '—'
            cells = [m_lbl, open_cell, new_cell]
            if show_jun:
                j = rep.get('juniors')
                if isinstance(j, dict):
                    j_pct = round(float(j.get('share') or 0.0) * 100, 1)
                    cells.append(f"{fmt_count(j.get('open', 0))} ({j_pct}%)")
                else:
                    cells.append('—')
            if show_sal:
                cells.append(_format_median_summary(rep.get('salaries')))
            top_sk = ', '.join(str(s['skill']) for s in (rep.get('top_skills') or [])[:5]) or '—'
            cells.append(top_sk)
            lines.append('| ' + ' | '.join(cells) + ' |')
        lines.append('')

        for rep in reports:
            lines.append(f"## {country_market_label(str(rep['country']).lower(), lang)}")
            lines.append('')
            lines.extend(
                _render_single_body_markdown(
                    rep,
                    lang=lang,
                    heading_prefix='###',
                    skills_limit=10,
                    cities_limit=6,
                    include_cities_note=False,
                )
            )
        lines.append(f'_{say(payload["top_cities_note"])}_')
        lines.append('')
        return '\n'.join(lines)

    eff_country = str(payload['country']).lower()
    market_lbl = country_market_label(eff_country, lang)
    c_short = country_short(eff_country, lang)

    if payload.get('mode') == 'multi':
        reports: list[dict[str, Any]] = list(payload.get('reports') or [])
        role_names = ' vs '.join(local_profession(str(r['profession']), lang) for r in reports)
        lines: list[str] = [f'# {role_names} · {say("IT Market Report")} · {market_lbl}', '']
        meta_parts: list[str] = []
        if payload.get('updated'):
            meta_parts.append(f"{say('Updated')}: **{payload['updated']}**")
        meta_parts.append(f"{say('Window')}: **{say('{n}d', n=payload['days'])}**")
        if payload.get('filters'):
            f_txt = ', '.join(f'{k}={v}' for k, v in payload['filters'].items() if v)
            if f_txt:
                meta_parts.append(f'{say("Filters")}: `{f_txt}`')
        meta_parts.append(f"{say('Source')}: [careerflow.live](https://careerflow.live)")
        lines.append(' · '.join(meta_parts))
        lines.append('')

        lines.append(f"## {say('Comparison')}")
        lines.append('')
        show_jun = any(isinstance(r.get('juniors'), dict) for r in reports)
        headers = [say('Role'), say('Open ({market} / remote)', market=c_short), say('New (7d)')]
        aligns = ['---', '---:', '---:']
        if show_jun:
            headers.append(say('Junior'))
            aligns.append('---:')
        headers.extend([say('Median Salary'), say('Top Skills')])
        aligns.extend(['---:', '---'])
        lines.append('| ' + ' | '.join(headers) + ' |')
        lines.append('| ' + ' | '.join(aligns) + ' |')
        for rep in reports:
            role_lbl = local_profession(str(rep['profession']), lang)
            open_cell = f"**{fmt_count(rep['open'])}** ({fmt_count(rep['in_country'])} / {fmt_count(rep['remote'])})"
            new_cell = f"+{fmt_count(rep['new_7d'])}" if rep.get('new_7d') is not None else '—'
            cells = [role_lbl, open_cell, new_cell]
            if show_jun:
                j = rep.get('juniors')
                if isinstance(j, dict):
                    j_pct = round(float(j.get('share') or 0.0) * 100, 1)
                    cells.append(f"{fmt_count(j.get('open', 0))} ({j_pct}%)")
                else:
                    cells.append('—')
            cells.append(_format_median_summary(rep.get('salaries')))
            top_sk = ', '.join(str(s['skill']) for s in (rep.get('top_skills') or [])[:5]) or '—'
            cells.append(top_sk)
            lines.append('| ' + ' | '.join(cells) + ' |')
        lines.append('')

        for rep in reports:
            lines.append(f"## {local_profession(str(rep['profession']), lang)}")
            lines.append('')
            lines.extend(
                _render_single_body_markdown(
                    rep,
                    lang=lang,
                    heading_prefix='###',
                    skills_limit=10,
                    cities_limit=6,
                    include_cities_note=False,
                )
            )
        lines.append(f'_{say(payload["top_cities_note"])}_')
        lines.append('')
        return '\n'.join(lines)

    prof = payload.get('profession')
    title = (
        f'{local_profession(str(prof), lang)} · {say("IT Market Report")} · {market_lbl}'
        if prof
        else f'{say("IT Market Report")} · {market_lbl}'
    )
    lines = [f'# {title}', '']

    meta_parts = []
    if payload.get('updated'):
        meta_parts.append(f"{say('Updated')}: **{payload['updated']}**")
    meta_parts.append(f"{say('Window')}: **{say('{n}d', n=payload['days'])}**")
    if payload.get('filters'):
        f_txt = ', '.join(f'{k}={v}' for k, v in payload['filters'].items() if v)
        if f_txt:
            meta_parts.append(f'{say("Filters")}: `{f_txt}`')
    meta_parts.append(f"{say('Source')}: [careerflow.live](https://careerflow.live)")
    lines.append(' · '.join(meta_parts))
    lines.append('')
    lines.extend(_render_single_body_markdown(payload, lang=lang))
    return '\n'.join(lines)


def _render_single_sections_html(
    payload: dict[str, Any],
    *,
    lang: str,
    grad_id: str = 'cfArea',
    skills_limit: int = 15,
    cities_limit: int = 10,
    include_cities_note: bool = True,
) -> str:
    eff_country = str(payload['country']).lower()
    c_short = country_short(eff_country, lang)

    say = phrases(lang)
    kpis: list[tuple[str, str, str]] = [
        (
            say('Open vacancies'),
            fmt_count(payload['open']),
            f"{c_short}: {fmt_count(payload['in_country'])} · {say('Remote')}: {fmt_count(payload['remote'])}",
        ),
    ]
    if payload.get('new_7d') is not None:
        kpis.append((say('New (7 days)'), f"+{fmt_count(payload['new_7d'])}", say('Fresh postings this week')))
    if payload.get('with_salary') is not None:
        kpis.append((say('With salary'), fmt_count(payload['with_salary']), say('Includes hourly where stated')))
    juniors = payload.get('juniors')
    if isinstance(juniors, dict):
        j_pct = round(float(juniors.get('share') or 0.0) * 100, 1)
        kpis.append((say('Junior open'), fmt_count(juniors.get('open', 0)), say('{pct}% of open', pct=j_pct)))

    kpi_html = ''.join(
        f'<div class="card kpi"><div class="kpi-label">{html.escape(lbl)}</div>'
        f'<div class="kpi-val">{html.escape(val)}</div>'
        f'<div class="kpi-sub">{html.escape(sub)}</div></div>'
        for lbl, val, sub in kpis
    )

    history = payload.get('series') or []
    start = comparable_since([str(row.get('day')) for row in history], payload.get('compared_from'))  # as in Markdown
    svg_trend = _render_svg_trend(history[start or 0:], grad_id=grad_id, label=say('Vacancy trend'))
    trend_section = (
        f'<section class="card"><h2>{say("Vacancy trend")}</h2>'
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
        sources_html = f'<section class="card"><h2>{say("Sources")}</h2><div class="pill-row">{pills}</div></section>'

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
                f'<table><thead><tr><th>{say("Currency")}</th><th class="num">{say("Sample")}</th>'
                f'<th class="num">P25</th><th class="num">{say("Median")}</th><th class="num">P75</th></tr></thead>'
                f'<tbody>{rows_html}</tbody></table>'
            )
        else:
            sal_body = (
                '<p class="muted">'
                + say(
                    'No currency reached min_sample={n} (with_salary={count}).',
                    n=min_n, count=int(sal.get('with_salary') or 0),
                )
                + '</p>'
            )
        sal_html = (
            f'<section class="card"><h2>{say("Monthly salary spread")}</h2>'
            f'{sal_body}'
            '<p class="note">'
            + html.escape(say('Monthly & annual salaries only · min_sample={n} per currency.', n=min_n))
            + '</p></section>'
        )

    profs = payload.get('top_professions') or []
    profs_html = ''
    if profs:
        show_change = any(int(r.get('change') or 0) != 0 for r in profs)
        p_rows = []
        for row in profs:
            ch = int(row.get('change') or 0)
            cls = 'pos' if ch > 0 else ('neg' if ch < 0 else 'muted')
            sign = '+' if ch > 0 else ''
            ch_cell = f'<td class="num {cls}">{html.escape(sign + fmt_count(ch))}</td>' if show_change else ''
            p_rows.append(
                '<tr>'
                f'<td>{html.escape(local_profession(str(row["profession"]), lang))}</td>'
                f'<td class="num">{html.escape(fmt_count(row["open"]))}</td>'
                f'{ch_cell}'
                '</tr>'
            )
        ch_hdr = f'<th class="num">{say("Change")}</th>' if show_change else ''
        profs_html = (
            f'<section class="card"><h2>{say("Top professions")}</h2>'
            f'<table><thead><tr><th>{say("Profession")}</th><th class="num">{say("Open")}</th>{ch_hdr}</tr></thead>'
            f'<tbody>{"".join(p_rows)}</tbody></table></section>'
        )

    skills = (payload.get('top_skills') or [])[:skills_limit]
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
        skills_html = f'<section class="card"><h2>{say("Top skills in demand")}</h2>{"".join(s_rows)}</section>'

    cities = (payload.get('top_cities') or [])[:cities_limit]
    cities_html = ''
    if cities:
        c_rows = ''.join(
            '<tr>'
            f'<td>{html.escape(str(row["label"]))}</td>'
            f'<td class="num">{html.escape(fmt_count(row["count"]))}</td>'
            '</tr>'
            for row in cities
        )
        note_html = f'<p class="note">{html.escape(say(payload["top_cities_note"]))}</p>' if include_cities_note else ''
        cities_html = (
            f'<section class="card"><h2>{say("Top cities")}</h2>'
            f'<table><thead><tr><th>{say("City")}</th><th class="num">{say("Open")}</th></tr></thead>'
            f'<tbody>{c_rows}</tbody></table>'
            f'{note_html}'
            '</section>'
        )

    return (
        f'<section class="kpi-grid">{kpi_html}</section>'
        f'{trend_section}'
        f'{sal_html}'
        f'<div class="two-col">{skills_html}{profs_html or cities_html}</div>'
        f'{cities_html if profs_html else ""}'
        f'{sources_html}'
    )


def _wrap_html_document(*, title: str, lang: str, badges_html: str, body_html: str) -> str:
    esc_title = html.escape(title, quote=True)
    say = phrases(lang)
    return f"""<!DOCTYPE html>
<html lang="{html.escape(lang, quote=True)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — CareerFlow</title>
<style>{_HTML_CSS}</style>
</head>
<body>
<main class="wrap">
  <header>
    <h1>{esc_title}</h1>
    <div class="pill-row">{badges_html}</div>
  </header>
  {body_html}
  <footer>{say('Generated with')} <code>careerflow report</code> · {say('Data updated daily on')} <a href="https://careerflow.live">careerflow.live</a></footer>
</main>
</body>
</html>
"""


def render_report_html(payload: dict[str, Any], *, lang: str = 'en') -> str:
    """Render a self-contained single-file HTML report (zero external JS/CSS/fonts)."""
    say = phrases(lang)
    upd = html.escape(str(payload.get('updated') or say('n/a')), quote=True)

    if payload.get('mode') == 'markets':
        reports: list[dict[str, Any]] = list(payload.get('reports') or [])
        market_names = ' vs '.join(country_market_label(str(r['country']).lower(), lang) for r in reports)
        prof = payload.get('profession')
        raw_title = f'{local_profession(str(prof), lang)} · {market_names}' if prof else f'{say("IT Market Report")} · {market_names}'
        badges: list[str] = [
            f'<span class="pill">{html.escape(" vs ".join(payload.get("countries") or []))}</span>',
            f'<span class="pill">{say("Updated")} {upd}</span>',
            f'<span class="pill">{say("{n}d window", n=int(payload["days"]))}</span>',
        ]
        for fk, fv in (payload.get('filters') or {}).items():
            if fv:
                badges.append(f'<span class="pill">{html.escape(f"{fk}: {fv}")}</span>')

        show_jun = any(isinstance(r.get('juniors'), dict) for r in reports)
        show_sal = any(isinstance(r.get('salaries'), dict) for r in reports)
        jun_hdr = f'<th class="num">{say("Junior")}</th>' if show_jun else ''
        sal_hdr = f'<th class="num">{say("Median salary")}</th>' if show_sal else ''
        comp_rows = []
        for rep in reports:
            m_lbl = html.escape(country_market_label(str(rep['country']).lower(), lang))
            open_txt = html.escape(
                f"{fmt_count(rep['open'])} ({fmt_count(rep['in_country'])} / {fmt_count(rep['remote'])})"
            )
            new_txt = html.escape(f"+{fmt_count(rep['new_7d'])}" if rep.get('new_7d') is not None else '—')
            jun_cell = ''
            if show_jun:
                j = rep.get('juniors')
                if isinstance(j, dict):
                    j_pct = round(float(j.get('share') or 0.0) * 100, 1)
                    jun_cell = f'<td class="num">{html.escape(fmt_count(j.get("open", 0)))} ({j_pct}%)</td>'
                else:
                    jun_cell = '<td class="num muted">—</td>'
            sal_cell = f'<td class="num">{html.escape(_format_median_summary(rep.get("salaries")))}</td>' if show_sal else ''
            top_sk = html.escape(', '.join(str(s['skill']) for s in (rep.get('top_skills') or [])[:5]) or '—')
            comp_rows.append(
                f'<tr><td><strong>{m_lbl}</strong></td><td class="num accent">{open_txt}</td>'
                f'<td class="num">{new_txt}</td>{jun_cell}{sal_cell}<td>{top_sk}</td></tr>'
            )
        comp_html = (
            f'<section class="card"><h2>{say("Market comparison")}</h2>'
            f'<table><thead><tr><th>{say("Market")}</th><th class="num">{say("Open (local / remote)")}</th>'
            f'<th class="num">{say("New (7d)")}</th>{jun_hdr}{sal_hdr}<th>{say("Top skills")}</th></tr></thead>'
            f'<tbody>{"".join(comp_rows)}</tbody></table></section>'
        )
        market_blocks = []
        for idx, rep in enumerate(reports):
            m_title = html.escape(country_market_label(str(rep['country']).lower(), lang))
            inner = _render_single_sections_html(
                rep,
                lang=lang,
                grad_id=f'cfArea-{idx}',
                skills_limit=10,
                cities_limit=6,
                include_cities_note=False,
            )
            market_blocks.append(f'<section class="role-block"><h3>{m_title}</h3>{inner}</section>')
        note_html = f'<p class="note">{html.escape(say(payload["top_cities_note"]))}</p>'
        return _wrap_html_document(
            title=raw_title,
            lang=lang,
            badges_html=''.join(badges),
            body_html=comp_html + ''.join(market_blocks) + note_html,
        )

    eff_country = str(payload['country']).lower()
    market_lbl = country_market_label(eff_country, lang)
    c_short = country_short(eff_country, lang)

    filter_badges: list[str] = [f'<span class="pill">{html.escape(c_short)}</span>']
    filter_badges.append(f'<span class="pill">{say("Updated")} {upd}</span>')
    filter_badges.append(f'<span class="pill">{say("{n}d window", n=int(payload["days"]))}</span>')
    for fk, fv in (payload.get('filters') or {}).items():
        if fv:
            filter_badges.append(f'<span class="pill">{html.escape(f"{fk}: {fv}")}</span>')

    if payload.get('mode') == 'multi':
        reports: list[dict[str, Any]] = list(payload.get('reports') or [])
        role_names = ' vs '.join(local_profession(str(r['profession']), lang) for r in reports)
        raw_title = f'{role_names} · {market_lbl}'
        show_jun = any(isinstance(r.get('juniors'), dict) for r in reports)
        jun_hdr = f'<th class="num">{say("Junior")}</th>' if show_jun else ''
        comp_rows = []
        for rep in reports:
            role_lbl = html.escape(local_profession(str(rep['profession']), lang))
            open_txt = html.escape(
                f"{fmt_count(rep['open'])} ({fmt_count(rep['in_country'])} / {fmt_count(rep['remote'])})"
            )
            new_txt = html.escape(f"+{fmt_count(rep['new_7d'])}" if rep.get('new_7d') is not None else '—')
            jun_cell = ''
            if show_jun:
                j = rep.get('juniors')
                if isinstance(j, dict):
                    j_pct = round(float(j.get('share') or 0.0) * 100, 1)
                    jun_cell = f'<td class="num">{html.escape(fmt_count(j.get("open", 0)))} ({j_pct}%)</td>'
                else:
                    jun_cell = '<td class="num muted">—</td>'
            sal_txt = html.escape(_format_median_summary(rep.get('salaries')))
            top_sk = html.escape(', '.join(str(s['skill']) for s in (rep.get('top_skills') or [])[:5]) or '—')
            comp_rows.append(
                f'<tr><td><strong>{role_lbl}</strong></td><td class="num accent">{open_txt}</td>'
                f'<td class="num">{new_txt}</td>{jun_cell}<td class="num">{sal_txt}</td><td>{top_sk}</td></tr>'
            )
        comp_html = (
            f'<section class="card"><h2>{say("Comparison")}</h2>'
            f'<table><thead><tr><th>{say("Role")}</th><th class="num">{say("Open ({market} / remote)", market=html.escape(c_short))}</th>'
            f'<th class="num">{say("New (7d)")}</th>{jun_hdr}<th class="num">{say("Median salary")}</th><th>{say("Top skills")}</th></tr></thead>'
            f'<tbody>{"".join(comp_rows)}</tbody></table></section>'
        )
        role_blocks = []
        for idx, rep in enumerate(reports):
            r_title = html.escape(local_profession(str(rep['profession']), lang))
            inner = _render_single_sections_html(
                rep,
                lang=lang,
                grad_id=f'cfArea-{idx}',
                skills_limit=10,
                cities_limit=6,
                include_cities_note=False,
            )
            role_blocks.append(f'<section class="role-block"><h3>{r_title}</h3>{inner}</section>')
        note_html = f'<p class="note">{html.escape(say(payload["top_cities_note"]))}</p>'
        return _wrap_html_document(
            title=raw_title,
            lang=lang,
            badges_html=''.join(filter_badges),
            body_html=comp_html + ''.join(role_blocks) + note_html,
        )

    prof = payload.get('profession')
    raw_title = (
        f'{local_profession(str(prof), lang)} · {market_lbl}'
        if prof
        else f'{say("IT Market Report")} · {market_lbl}'
    )
    body_html = _render_single_sections_html(payload, lang=lang, grad_id='cfArea')
    return _wrap_html_document(
        title=raw_title,
        lang=lang,
        badges_html=''.join(filter_badges),
        body_html=body_html,
    )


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


async def _fetch_single_report(
    client: CareerFlowClient,
    *,
    canonical: str | None,
    eff_country: str,
    place: str | None,
    level: str | None,
    days: int,
    lang: str,
    juniors_raw: dict[str, Any] | None,
) -> dict[str, Any]:
    tasks: list[Any] = [
        client.market_history(profession=canonical, place=place, level=level, days=min(days, 30), country=eff_country),
        client.market_vacancies(profession=canonical, place=place, level=level, country=eff_country, limit=1),
    ]
    if canonical is not None:
        tasks.append(client.market_salaries(canonical, place=place, level=level, country=eff_country))

    results = await asyncio.gather(*tasks)
    history: dict[str, Any] = results[0]
    vac_meta: dict[str, Any] = results[1]
    salary_raw: dict[str, Any] | None = results[2] if canonical is not None else None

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
            j_share = (
                float(juniors_raw['share'])
                if 'share' in juniors_raw
                else (round(j_open / m_open, 4) if m_open > 0 else 0.0)
            )
            juniors_info = {'open': j_open, 'share': j_share}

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
    new_7d = new_in_week(series_list)

    active_filters = {k: v for k, v in (('place', place), ('level', level)) if v}
    return {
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
        'compared_from': history.get('compared_from'),
        'top_professions': top_professions,
        'top_skills': top_skills,
        'top_cities': top_cities,
        'top_cities_note': TOP_CITIES_NOTE,
    }


def _parse_report_countries(raw: str | None, fallback: str) -> list[str]:
    source = raw if raw else fallback
    clean = str(source).strip().lower()
    if clean == 'all':
        return ['kz', 'ru']
    parts = [p.strip() for p in clean.replace(';', ',').split(',') if p.strip()]
    out: list[str] = []
    for part in parts:
        code = normalize_country(part)
        if code not in out:
            out.append(code)
    return out or [normalize_country(fallback)]


async def run_report(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    cfg: UserConfig,
    lang: str,
    *,
    country: str = 'kz',
) -> int:
    """Execute `careerflow report [profession ...]`."""
    countries = _parse_report_countries(getattr(args, 'report_country', None), country or cfg.country)
    professions = resolve_professions(getattr(args, 'profession', None))
    if len(countries) > 1 and len(professions) > 1:
        raise LocalError('Pass at most one profession when comparing markets (--country kz,ru).', 'err_report_markets')

    if len(countries) == 1:
        check_place_market(getattr(args, 'place', None), countries[0])
    place = normalize_place(args.place) if getattr(args, 'place', None) else (cfg.default_place or None)
    level = getattr(args, 'level', None)
    days = max(7, min(90, int(getattr(args, 'days', DEFAULT_REPORT_DAYS) or DEFAULT_REPORT_DAYS)))
    fmt = _resolve_report_format(args)
    unfiltered_for_juniors = not place and not level

    if len(countries) > 1:
        canonical = professions[0] if professions else None

        async def _for_market(ctry: str) -> dict[str, Any]:
            j_raw = await client.market_juniors(country=ctry) if unfiltered_for_juniors else None
            return await _fetch_single_report(
                client,
                canonical=canonical,
                eff_country=ctry,
                place=place,
                level=level,
                days=days,
                lang=lang,
                juniors_raw=j_raw,
            )

        reports = list(await asyncio.gather(*(_for_market(c) for c in countries)))
        updated = next((r.get('updated') for r in reports if r.get('updated')), None)
        active_filters = {k: v for k, v in (('place', place), ('level', level)) if v}
        payload: dict[str, Any] = {
            'mode': 'markets',
            'countries': [c.upper() for c in countries],
            'profession': canonical,
            'updated': updated,
            'days': days,
            'filters': active_filters,
            'reports': reports,
            'top_cities_note': TOP_CITIES_NOTE,
        }
    else:
        eff_country = countries[0]
        juniors_raw: dict[str, Any] | None = (
            await client.market_juniors(country=eff_country) if unfiltered_for_juniors else None
        )

        if len(professions) <= 1:
            canonical = professions[0] if professions else None
            payload = await _fetch_single_report(
                client,
                canonical=canonical,
                eff_country=eff_country,
                place=place,
                level=level,
                days=days,
                lang=lang,
                juniors_raw=juniors_raw,
            )
        else:
            reports = list(
                await asyncio.gather(
                    *(
                        _fetch_single_report(
                            client,
                            canonical=prof,
                            eff_country=eff_country,
                            place=place,
                            level=level,
                            days=days,
                            lang=lang,
                            juniors_raw=juniors_raw,
                        )
                        for prof in professions
                    )
                )
            )
            updated = next((r.get('updated') for r in reports if r.get('updated')), None)
            active_filters = {k: v for k, v in (('place', place), ('level', level)) if v}
            payload = {
                'mode': 'multi',
                'country': eff_country.upper(),
                'professions': professions,
                'updated': updated,
                'days': days,
                'filters': active_filters,
                'reports': reports,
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
        console.print(Text(phrases(lang)('Wrote {fmt} report to {path}', fmt=fmt.upper(), path=out_path), style=f'bold {GREEN}'), soft_wrap=True)
        if getattr(args, 'open_file', False):
            webbrowser.open(out_path.resolve().as_uri())
        else:
            console.print(Text(phrases(lang)('Open it in a browser or paste it into Notion, Obsidian or GitHub.'), style=TEXT_MUTED))
        return 0

    sys.stdout.write(rendered)
    return 0
