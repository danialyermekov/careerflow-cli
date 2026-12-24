"""`careerflow apps stats` (funnel analytics) and `careerflow apps export` (CSV/JSON/Markdown backup)."""
import argparse
import csv
import io
import json
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.api import CareerFlowClient, source_name
from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED, fmt_count, pixel_bars
from careerflow_cli.console import print_error
from careerflow_cli.export import parse_published_at
from careerflow_cli.i18n import fmt_app_status, fmt_short_day, tr_cli
from careerflow_cli.phrases import phrases

_APP_STATUSES = ('applied', 'interview', 'offer', 'rejected', 'no_response')
_CSV_FIELDS = ('id', 'title', 'company', 'status', 'reason', 'note', 'source', 'url', 'created_at', 'updated_at')


def compute_applications_stats(
    items: list[dict[str, Any]],
    *,
    stale_days: int = 7,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compute personal job-search funnel, conversion rates, source breakdown, rejection reasons, and stale count."""
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)
    stale_cutoff = ref_now - timedelta(days=max(1, stale_days))

    status_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    by_source_total: Counter[str] = Counter()
    by_source_interviews: Counter[str] = Counter()
    by_source_offers: Counter[str] = Counter()
    stale_count = 0

    for item in items:
        st = str(item.get('status') or 'applied').strip().lower()
        status_counts[st] += 1

        raw_src = str(item.get('source') or '').strip().lower()
        src = source_name(raw_src) or (raw_src or 'other')
        by_source_total[src] += 1
        if st in {'interview', 'offer'}:
            by_source_interviews[src] += 1
        if st == 'offer':
            by_source_offers[src] += 1

        reason = str(item.get('reason') or '').strip().lower()
        if reason:
            reason_counts[reason] += 1

        if st == 'applied':
            ts = parse_published_at(item.get('updated_at') or item.get('created_at'))
            if ts is not None and ts <= stale_cutoff:
                stale_count += 1

    total = len(items)
    responded = status_counts['interview'] + status_counts['offer'] + status_counts['rejected']
    interviews = status_counts['interview'] + status_counts['offer']
    response_rate_pct = round(responded / total * 100.0, 1) if total else 0.0
    interview_rate_pct = round(interviews / total * 100.0, 1) if total else 0.0

    sources_list = []
    for src, cnt in sorted(by_source_total.items(), key=lambda kv: (-kv[1], kv[0])):
        iv = by_source_interviews[src]
        sources_list.append({
            'source': src,
            'total': cnt,
            'interviews': iv,
            'offers': by_source_offers[src],
            'interview_rate_pct': round(iv / cnt * 100.0, 1) if cnt else 0.0,
        })

    return {
        'total': total,
        'by_status': {st: status_counts[st] for st in _APP_STATUSES},
        'response_rate_pct': response_rate_pct,
        'interview_rate_pct': interview_rate_pct,
        'stale_days': stale_days,
        'stale_count': stale_count,
        'sources': sources_list,
        'rejection_reasons': [
            {'reason': r, 'count': c} for r, c in reason_counts.most_common()
        ],
    }


def _format_apps_csv(items: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer: csv.DictWriter[str] = csv.DictWriter(buf, fieldnames=list(_CSV_FIELDS), extrasaction='ignore')
    writer.writeheader()
    for item in items:
        row: dict[str, str] = {k: str(item.get(k) or '') for k in _CSV_FIELDS}
        row['source'] = source_name(item.get('source')) or row['source']
        writer.writerow(row)
    return buf.getvalue()


def _format_apps_markdown(items: list[dict[str, Any]], lang: str) -> str:
    say = phrases(lang)
    lines = [
        '| ' + ' | '.join(('ID', say('Title'), say('Company'), say('Status'), say('Reason / Note'), say('Source'), say('Updated'))) + ' |',
        '| --- | --- | --- | --- | --- | --- | --- |',
    ]
    for item in items:
        short_id = str(item.get('id') or '')[:8]
        title = str(item.get('title') or '').replace('|', '\\|')
        url = str(item.get('url') or '').strip()
        tcell = f'[{title}]({url})' if url else title
        comp = str(item.get('company') or '—').replace('|', '\\|')
        st = fmt_app_status(str(item.get('status') or ''), lang)
        detail = ' · '.join(p for p in (item.get('reason'), item.get('note')) if p).replace('|', '\\|') or '—'
        src = source_name(item.get('source')) or '—'
        upd = fmt_short_day(str(item.get('updated_at') or ''), lang) or '—'
        lines.append(f'| {short_id} | {tcell} | {comp} | {st} | {detail} | {src} | {upd} |')
    return '\n'.join(lines) + '\n'


def _render_stats_markdown(stats: dict[str, Any], lang: str) -> str:
    cli = tr_cli(lang)
    say = phrases(lang)
    lines = [
        f"## {cli['apps_stats_title']}",
        f"- **{cli['apps_total_lbl']}:** {stats['total']}",
        f"- **{cli['apps_answer_rate_lbl']}:** {stats['response_rate_pct']}%",
        f"- **{cli['apps_stats_interview_rate']}:** {stats['interview_rate_pct']}%",
        f"- **{cli['apps_stats_stale'].format(days=stats['stale_days'])}:** {stats['stale_count']}",
        '',
        '| ' + ' | '.join((say('Status'), say('Count'))) + ' |',
        '| --- | ---: |',
    ]
    for st in _APP_STATUSES:
        lines.append(f"| {fmt_app_status(st, lang)} | {stats['by_status'][st]} |")
    if stats['sources']:
        lines.extend(['', '| ' + ' | '.join((say('Source'), say('Sent'), say('Interviews'), say('Offers'), say('Rate'))) + ' |', '| --- | ---: | ---: | ---: | ---: |'])
        for s in stats['sources']:
            lines.append(
                f"| {s['source']} | {s['total']} | {s['interviews']} | {s['offers']} | {s['interview_rate_pct']}% |"
            )
    return '\n'.join(lines) + '\n'


async def run_applications_stats(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
    *,
    now: datetime | None = None,
) -> int:
    cli = tr_cli(lang)
    stale_days = int(getattr(args, 'stale_days', 7) or 7)
    if stale_days < 1 or stale_days > 90:
        print_error(console, cli, '--stale-days must be between 1 and 90.')
        return 2

    data = await client.list_applications(fresh=True)
    items = list(data.get('items') or [])
    stats = compute_applications_stats(items, stale_days=stale_days, now=now)

    if getattr(args, 'as_json', False):
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0
    if getattr(args, 'as_md', False):
        sys.stdout.write(_render_stats_markdown(stats, lang))
        return 0

    if stats['total'] == 0:
        console.print(f"[{TEXT_MUTED}]{cli['apps_empty']}[/]")
        return 0

    header = Text()
    header.append(f"{cli['apps_total_lbl']}: ", style=TEXT_MUTED)
    header.append(f"{fmt_count(stats['total'])}  ", style='bold #FAFAFA')
    header.append(f"{cli['apps_answer_rate_lbl']}: ", style=TEXT_MUTED)
    header.append(f"{stats['response_rate_pct']}%  ", style=f'bold {GREEN}')
    header.append(f"{cli['apps_stats_interview_rate']}: ", style=TEXT_MUTED)
    header.append(f"{stats['interview_rate_pct']}%", style='bold #3B82F6')
    if stats['stale_count']:
        header.append(f"\n{cli['apps_stats_stale'].format(days=stale_days)}: ", style=AMBER)
        header.append(str(stats['stale_count']), style=f'bold {AMBER}')

    bar_items = [
        (fmt_app_status(st, lang), float(stats['by_status'][st]), str(stats['by_status'][st]))
        for st in _APP_STATUSES
        if stats['by_status'][st] > 0
    ]
    console.print(Panel(header, title=cli['apps_stats_title'], border_style='#27272A'))
    if bar_items:
        console.print(
            Panel(
                pixel_bars(bar_items, label_width=18, accent=GREEN, max_value=float(stats['total'])),
                title=cli['apps_stats_funnel'],
                border_style='#27272A',
            )
        )

    if stats['sources']:
        tbl = Table(title=cli['apps_stats_by_source'], border_style='#27272A', header_style='bold #A1A1AA')
        tbl.add_column(cli['col_source'], style='bold #FAFAFA')
        tbl.add_column(cli['apps_stats_sent'], justify='right')
        tbl.add_column(cli['apps_interviews_lbl'], justify='right')
        tbl.add_column(cli['apps_offers_lbl'], justify='right')
        tbl.add_column(cli['apps_stats_rate'], justify='right', style=TEXT_MUTED)
        for s in stats['sources']:
            tbl.add_row(
                s['source'],
                str(s['total']),
                str(s['interviews']),
                str(s['offers']),
                f"{s['interview_rate_pct']}%",
            )
        console.print(tbl)

    if stats['rejection_reasons']:
        reasons_str = ', '.join(f"{r['reason']} ({r['count']})" for r in stats['rejection_reasons'])
        console.print(f"[{AMBER}]{cli['apps_stats_reasons']}:[/] {reasons_str}")

    return 0


async def run_applications_export(
    args: argparse.Namespace,
    console: Console,
    client: CareerFlowClient,
    lang: str,
) -> int:
    cli = tr_cli(lang)
    data = await client.list_applications(fresh=True)
    items = list(data.get('items') or [])
    status_filter = getattr(args, 'status_filter', None)
    if status_filter:
        items = [item for item in items if item.get('status') == status_filter]

    output_raw = getattr(args, 'output', None)
    explicit_fmt = 'json' if getattr(args, 'as_json', False) else ('md' if getattr(args, 'as_md', False) else ('csv' if getattr(args, 'as_csv', False) else None))
    fmt = explicit_fmt or 'csv'
    out_path: Path | None = Path(output_raw) if output_raw else None
    if out_path is not None and explicit_fmt is None:
        ext = out_path.suffix.lower()
        fmt = {'.csv': 'csv', '.json': 'json', '.md': 'md', '.markdown': 'md'}.get(ext, '')
        if not fmt:
            print_error(console, cli, f'Unsupported extension "{out_path.name}". Use .csv, .json, or .md.')
            return 2

    if fmt == 'json':
        content = json.dumps({'items': items, 'total': len(items)}, ensure_ascii=False, indent=2) + '\n'
    elif fmt == 'md':
        content = _format_apps_markdown(items, lang)
    else:
        content = _format_apps_csv(items)

    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding='utf8')
        console.print(
            f"[bold {GREEN}]{cli['apps_exported']}[/] {len(items)} → [bold #FAFAFA]{out_path}[/]"
        )
        return 0

    sys.stdout.write(content)
    return 0
