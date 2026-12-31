"""`careerflow commands` (aliases `cmds`, `help`): live catalog of all commands, aliases, and flags."""
import argparse
import difflib
import json
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from careerflow_cli.charts import AMBER, GREEN, TEXT_MUTED
from careerflow_cli.command_texts import command_text, start_help
from careerflow_cli.console import print_error
from careerflow_cli.i18n import tr_cli

_GROUP_ORDER = ('vacancies', 'analytics', 'personal', 'tools')
_COMMAND_GROUPS: dict[str, str] = {
    'vacancies': 'vacancies',
    'open': 'vacancies',
    'show': 'vacancies',
    'last': 'vacancies',
    'search': 'vacancies',
    'new': 'vacancies',
    'seen': 'vacancies',
    'me': 'vacancies',
    'digest': 'vacancies',
    'market': 'analytics',
    'report': 'analytics',
    'juniors': 'analytics',
    'compare': 'analytics',
    'compare-cities': 'analytics',
    'companies': 'analytics',
    'cities': 'analytics',
    'city': 'analytics',
    'skills': 'analytics',
    'skill': 'analytics',
    'trend': 'analytics',
    'rising': 'analytics',
    'salaries': 'analytics',
    'salary-trend': 'analytics',
    'breakdown': 'analytics',
    'velocity': 'analytics',
    'professions': 'analytics',
    'profession': 'analytics',
    'roi': 'analytics',
    'whatif': 'analytics',
    'match': 'personal',
    'roadmap': 'personal',
    'courses': 'personal',
    'history': 'personal',
    'login': 'personal',
    'logout': 'personal',
    'whoami': 'personal',
    'applications': 'personal',
    'apply': 'personal',
    'telegram': 'personal',
    'ask': 'personal',
    'learn': 'personal',
    'config': 'tools',
    'init': 'tools',
    'completion': 'tools',
    'update': 'tools',
    'doctor': 'tools',
    'mcp': 'tools',
    'commands': 'tools',
}


def _find_subparsers_action(parser: argparse.ArgumentParser) -> argparse._SubParsersAction | None:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action
    return None


def _format_default(action: argparse.Action) -> str | None:
    default = action.default
    if default is None or default is argparse.SUPPRESS or default is False:
        return None
    return str(default)


def _extract_flags(parser: argparse.ArgumentParser) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    positionals: list[dict[str, Any]] = []
    optionals: list[dict[str, Any]] = []
    for action in parser._actions:
        if isinstance(action, (argparse._HelpAction, argparse._SubParsersAction)):
            continue
        if action.help is argparse.SUPPRESS:
            continue
        choices = [str(c) for c in action.choices] if action.choices else []
        entry: dict[str, Any] = {
            'help': str(action.help or '').strip(),
            'choices': choices,
            'default': _format_default(action),
        }
        if action.option_strings:
            entry['flags'] = list(action.option_strings)
            entry['metavar'] = action.metavar if isinstance(action.metavar, str) else None
            optionals.append(entry)
        else:
            entry['name'] = action.metavar if isinstance(action.metavar, str) else action.dest
            entry['optional'] = action.nargs in {'?', '*'}
            positionals.append(entry)
    return positionals, optionals


def collect_command_catalog(parser: argparse.ArgumentParser) -> dict[str, Any]:
    """Introspect `build_parser()` dynamically into a structured catalog of global flags and commands."""
    _, global_flags = _extract_flags(parser)
    sub_action = _find_subparsers_action(parser)
    commands: list[dict[str, Any]] = []
    if sub_action is None:
        return {'global_flags': global_flags, 'commands': commands}

    help_by_name: dict[str, str] = {}
    for choice_action in getattr(sub_action, '_choices_actions', []):
        help_by_name[choice_action.dest] = str(choice_action.help or '').strip()

    # Deduplicate aliases that point to the exact same subparser instance.
    by_parser_id: dict[int, dict[str, Any]] = {}
    ordered_ids: list[int] = []
    for name, subparser in sub_action.choices.items():
        pid = id(subparser)
        if pid in by_parser_id:
            by_parser_id[pid]['aliases'].append(name)
            continue
        pos, opts = _extract_flags(subparser)
        nested: list[dict[str, Any]] = []
        nested_action = _find_subparsers_action(subparser)
        if nested_action is not None:
            nested_help = {
                ca.dest: str(ca.help or '').strip()
                for ca in getattr(nested_action, '_choices_actions', [])
            }
            seen_nested: set[int] = set()
            for sub_name, sub_sub in nested_action.choices.items():
                if id(sub_sub) in seen_nested:
                    continue
                seen_nested.add(id(sub_sub))
                npos, nopts = _extract_flags(sub_sub)
                nested.append({
                    'name': sub_name,
                    'help': nested_help.get(sub_name, ''),
                    'positionals': npos,
                    'flags': nopts,
                })

        record = {
            'name': name,
            'aliases': [],
            'group': _COMMAND_GROUPS.get(name, 'tools'),
            'help': help_by_name.get(name, ''),
            'positionals': pos,
            'flags': opts,
            'subcommands': nested,
        }
        by_parser_id[pid] = record
        ordered_ids.append(pid)

    commands = [by_parser_id[pid] for pid in ordered_ids]
    return {'global_flags': global_flags, 'commands': commands}


def short_help(parser: argparse.ArgumentParser, lang: str) -> str:
    """`careerflow --help`: about one screen. Every command with its flags is in `careerflow commands`."""
    commands = collect_command_catalog(parser)['commands']
    groups = {group: [cmd['name'] for cmd in commands if cmd['group'] == group] for group in _GROUP_ORDER}
    titles = {group: tr_cli(lang)[f'cmds_grp_{group}'] for group in _GROUP_ORDER}
    formatter = parser.formatter_class(prog=parser.prog)
    formatter.start_section(None)
    formatter.add_arguments([action for action in parser._actions if action.option_strings])
    formatter.end_section()
    return f'{parser.format_usage()}\n{start_help(groups, titles, lang)}\n\n{formatter.format_help()}'


def _short_flags_summary(cmd: dict[str, Any], *, show_all: bool = False) -> str:
    parts: list[str] = []
    if cmd['subcommands']:
        parts.append('|'.join(s['name'] for s in cmd['subcommands']))
    for opt in cmd['flags']:
        flags = opt['flags']
        # Prefer the readable long flag in overview tables.
        long_flag = next((f for f in flags if f.startswith('--')), flags[0])
        parts.append(long_flag)
    if not parts:
        return '—'
    if show_all or len(parts) <= 6:
        return ', '.join(parts)
    return ', '.join(parts[:6]) + f' +{len(parts) - 6}'


def _render_command_detail(console: Console, cmd: dict[str, Any], lang: str) -> None:
    cli = tr_cli(lang)
    header = Text()
    usage_parts = [f"careerflow {cmd['name']}"]
    if cmd['subcommands']:
        usage_parts.append('<' + '|'.join(s['name'] for s in cmd['subcommands']) + '>')
    for pos in cmd['positionals']:
        usage_parts.append(f"[{pos['name']}]" if pos['optional'] else f"<{pos['name']}>")
    if cmd['flags']:
        usage_parts.append('[flags]')
    header.append(' '.join(usage_parts) + '\n', style=f'bold {GREEN}')
    if cmd['help']:
        header.append(command_text(cmd['name'], cmd['help'], lang) + '\n', style='#E4E4E7')
    if cmd['aliases']:
        header.append(f"{cli['cmds_aliases']}: ", style=TEXT_MUTED)
        header.append(', '.join(cmd['aliases']), style=AMBER)
    console.print(Panel(header, title=f"careerflow {cmd['name']}", border_style='#27272A'))

    if cmd['positionals']:
        ptbl = Table(title=cli['cmds_args_title'], border_style='#27272A', header_style='bold #A1A1AA')
        ptbl.add_column(cli['cmds_col_arg'], style='bold #FAFAFA')
        ptbl.add_column(cli['cmds_col_values'], style=TEXT_MUTED)
        ptbl.add_column(cli['cmds_col_desc'])
        for pos in cmd['positionals']:
            vals = ' | '.join(pos['choices']) if pos['choices'] else ('optional' if pos['optional'] else 'required')
            ptbl.add_row(pos['name'], vals, pos['help'] or '—')
        console.print(ptbl)

    if cmd['flags']:
        ftbl = Table(title=cli['cmds_flags_title'], border_style='#27272A', header_style='bold #A1A1AA')
        ftbl.add_column(cli['cmds_col_flag'], style=f'bold {GREEN}')
        ftbl.add_column(cli['cmds_col_values'], style=TEXT_MUTED)
        ftbl.add_column(cli['cmds_col_default'], style=TEXT_MUTED)
        ftbl.add_column(cli['cmds_col_desc'])
        for opt in cmd['flags']:
            vals = ' | '.join(opt['choices']) if opt['choices'] else (opt['metavar'] or '—')
            ftbl.add_row(
                ', '.join(opt['flags']),
                vals,
                opt['default'] or '—',
                opt['help'] or '—',
            )
        console.print(ftbl)

    for sub in cmd['subcommands']:
        stbl = Table(
            title=f"careerflow {cmd['name']} {sub['name']}" + (f" · {sub['help']}" if sub['help'] else ''),
            border_style='#27272A',
            header_style='bold #A1A1AA',
        )
        stbl.add_column(cli['cmds_col_flag'], style=f'bold {GREEN}')
        stbl.add_column(cli['cmds_col_values'], style=TEXT_MUTED)
        stbl.add_column(cli['cmds_col_desc'])
        for pos in sub['positionals']:
            vals = ' | '.join(pos['choices']) if pos['choices'] else ('optional' if pos['optional'] else 'required')
            stbl.add_row(pos['name'], vals, pos['help'] or '—')
        for opt in sub['flags']:
            vals = ' | '.join(opt['choices']) if opt['choices'] else (opt['metavar'] or '—')
            stbl.add_row(', '.join(opt['flags']), vals, opt['help'] or '—')
        if sub['positionals'] or sub['flags']:
            console.print(stbl)


def run_commands_help(
    parser: argparse.ArgumentParser,
    *,
    target: str | None = None,
    show_all: bool = False,
    as_json: bool = False,
    console: Console,
    lang: str = 'en',
) -> int:
    """Display all CLI commands and flags grouped by purpose, or detailed flags for one command."""
    cli = tr_cli(lang)
    catalog = collect_command_catalog(parser)
    commands: list[dict[str, Any]] = catalog['commands']

    if target:
        needle = target.strip().lower()
        found = next(
            (c for c in commands if c['name'].lower() == needle or needle in [a.lower() for a in c['aliases']]),
            None,
        )
        if found is None:
            all_names = [c['name'] for c in commands] + [a for c in commands for a in c['aliases']]
            close = difflib.get_close_matches(needle, all_names, n=3, cutoff=0.5)
            hint = f" {cli['cmds_did_you_mean'].format(suggestions=', '.join(close))}" if close else ''
            print_error(console, cli, cli['cmds_unknown'].format(name=target) + hint)
            return 2
        if as_json:
            print(json.dumps(found, ensure_ascii=False, indent=2))
            return 0
        _render_command_detail(console, found, lang)
        return 0

    if as_json:
        print(json.dumps(catalog, ensure_ascii=False, indent=2))
        return 0

    global_line = '  '.join(
        ', '.join(opt['flags']) + (f" ({'|'.join(opt['choices'])})" if opt['choices'] else '')
        for opt in catalog['global_flags']
    )
    console.print(
        Panel(
            f"[bold #FAFAFA]careerflow[/] [{TEXT_MUTED}]({cli['cmds_tui_hint']})[/]\n"
            f"[{TEXT_MUTED}]{cli['cmds_global_flags']}:[/] {global_line}",
            title=cli['cmds_title'],
            border_style='#27272A',
        )
    )

    group_titles = {
        'vacancies': cli['cmds_grp_vacancies'],
        'analytics': cli['cmds_grp_analytics'],
        'personal': cli['cmds_grp_personal'],
        'tools': cli['cmds_grp_tools'],
    }
    # In a narrow window the flags would squeeze the descriptions; `careerflow commands <name>` has them all.
    with_flags = show_all or console.width >= 100
    for group_key in _GROUP_ORDER:
        group_cmds = [c for c in commands if c['group'] == group_key]
        if not group_cmds:
            continue
        tbl = Table(title=group_titles[group_key], border_style='#27272A', header_style='bold #A1A1AA')
        tbl.add_column(cli['cmds_col_cmd'], style=f'bold {GREEN}', no_wrap=True)
        tbl.add_column(cli['cmds_col_desc'])
        if with_flags:
            tbl.add_column(cli['cmds_col_flags'], style=TEXT_MUTED)
        for cmd in group_cmds:
            label = cmd['name']
            if cmd['aliases']:
                label += f" ({', '.join(cmd['aliases'])})"
            flags = [_short_flags_summary(cmd, show_all=show_all)] if with_flags else []
            tbl.add_row(label, command_text(cmd['name'], cmd['help'], lang) or '—', *flags)
        console.print(tbl)

    console.print(f"[{TEXT_MUTED}]{cli['cmds_footer_hint']}[/]")
    return 0
