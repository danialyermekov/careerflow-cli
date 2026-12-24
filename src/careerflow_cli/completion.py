"""Generate native shell completion scripts for PowerShell, Bash, and Zsh."""
import argparse
import functools
from dataclasses import dataclass

from careerflow_cli.api import (
    ALL_KNOWN_CITIES,
    ELIGIBILITY_VALUES,
    VACANCY_LEVELS,
    VACANCY_SOURCES,
    WORK_FORMATS,
)
from careerflow_cli.config import COUNTRIES, LANGS
from careerflow_cli.personal import APPLICATION_STATUSES, REJECTION_REASONS

SHELLS = ('powershell', 'bash', 'zsh')

PROFESSION_ALIASES = (
    'da', 'ds', 'de', 'ba', 'ml', 'qa', 'pm', 'proj', 'ux', 'mobile',
    'fe', 'fs', 'be', '1c', 'cloud', 'devops', 'sec', 'sysadmin', 'support', 'architect', 'se',
    'java', 'python', 'go', 'csharp', 'php', 'cpp',
)


def _words(parser: argparse.ArgumentParser) -> tuple[str, ...]:
    """What may follow a command: the names of its subcommands and choices, then its flags and theirs."""
    names: list[str] = []
    flags: list[str] = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            names += action.choices
            for nested in action.choices.values():
                flags += _words(nested)
        elif action.option_strings:
            if action.help != argparse.SUPPRESS and '--help' not in action.option_strings:
                flags += action.option_strings
        elif action.choices:
            names += map(str, action.choices)
    return tuple(dict.fromkeys([*names, *flags]))


def _subparsers(parser: argparse.ArgumentParser) -> dict[str, argparse.ArgumentParser]:
    return next((dict(a.choices) for a in parser._actions if isinstance(a, argparse._SubParsersAction)), {})


@dataclass(frozen=True)
class Grammar:
    """The commands and flags, read from the parser itself, so that completion offers what the CLI accepts."""

    global_flags: tuple[str, ...]
    commands: dict[str, tuple[str, ...]]
    search_save: tuple[str, ...]
    search_run: tuple[str, ...]


@functools.cache
def grammar() -> Grammar:
    from careerflow_cli.main import build_parser

    parser = build_parser()
    commands = _subparsers(parser)
    search = _subparsers(commands['search'])
    return Grammar(
        global_flags=tuple(flag for a in parser._actions if a.help != argparse.SUPPRESS for flag in a.option_strings if flag.startswith('--')),
        commands={name: _words(sub) for name, sub in commands.items()},
        search_save=_words(search['save']),
        search_run=_words(search['run']),
    )


FLAG_VALUES: dict[str, tuple[str, ...]] = {
    '--lang': LANGS,
    '--country': COUNTRIES,
    '--place': ('country', 'remote', 'kz', 'ru'),
    '--city': ALL_KNOWN_CITIES,
    '--format': WORK_FORMATS,
    '--eligibility': ELIGIBILITY_VALUES,
    '--level': VACANCY_LEVELS,
    '--source': VACANCY_SOURCES,
    '--sort': ('date', 'salary', 'fit'),
    '--since': ('24h', '3d', '7d', '2w'),
    '--experience': ('1-3',),
    '--status': APPLICATION_STATUSES,
    '--reason': REJECTION_REASONS,
    '--pace': ('0', '3', '5', '10'),
    '--provider': ('gemini', 'anthropic'),
    '--mode': ('auto', 'uvx', 'local'),
    '--profession': PROFESSION_ALIASES,
}


def _ps_array(items: tuple[str, ...]) -> str:
    return '@(' + ', '.join(f"'{item}'" for item in items) + ')'


def generate_powershell() -> str:
    sub_entries = '\n'.join(
        f"        '{cmd}' = {_ps_array(flags)}"
        for cmd, flags in grammar().commands.items()
    )
    val_entries = '\n'.join(
        f"        '{flag}' = {_ps_array(vals)}"
        for flag, vals in FLAG_VALUES.items()
    )
    return f"""# CareerFlow CLI tab completion for PowerShell
# Add to your $PROFILE:
#   careerflow completion powershell | Out-String | Invoke-Expression

Register-ArgumentCompleter -Native -CommandName careerflow -ScriptBlock {{
    param($wordToComplete, $commandAst, $cursorPosition)

    $subcommands = {_ps_array(tuple(grammar().commands))}
    $globalFlags = {_ps_array(grammar().global_flags)}
    $profAliases = {_ps_array(PROFESSION_ALIASES)}
    $searchSaveFlags = {_ps_array(grammar().search_save)}
    $searchRunFlags = {_ps_array(grammar().search_run)}
    $subFlags = @{{
{sub_entries}
    }}
    $flagValues = @{{
{val_entries}
    }}

    $elements = @($commandAst.CommandElements | ForEach-Object {{ $_.ToString() }})
    $prev = if ($elements.Count -ge 2) {{
        if ($wordToComplete) {{ $elements[$elements.Count - 2] }} else {{ $elements[$elements.Count - 1] }}
    }} else {{ '' }}

    if ($flagValues.ContainsKey($prev)) {{
        return $flagValues[$prev] | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
            [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
        }}
    }}

    $cmd = $null
    for ($i = 1; $i -lt $elements.Count; $i++) {{
        $tok = $elements[$i]
        if ($tok -in $subcommands) {{
            $cmd = $tok
            break
        }}
    }}

    $savedNames = @()
    if ($cmd -in @('new', 'search')) {{
        $cfgDir = if ($env:APPDATA) {{ Join-Path $env:APPDATA 'careerflow' }} else {{ Join-Path $HOME '.config/careerflow' }}
        $searchesFile = Join-Path $cfgDir 'searches.json'
        if (Test-Path $searchesFile) {{
            try {{
                $parsed = Get-Content -Raw -Path $searchesFile | ConvertFrom-Json
                if ($parsed) {{
                    $savedNames = @($parsed.PSObject.Properties.Name)
                }}
            }} catch {{}}
        }}
    }}

    $candidates = @()
    if (-not $cmd) {{
        $candidates = if ($wordToComplete -like '-*') {{ $globalFlags }} else {{ $subcommands + $globalFlags }}
    }} elseif ($cmd -eq 'search' -and ($elements -contains 'save')) {{
        $candidates = $searchSaveFlags
    }} elseif ($cmd -eq 'search' -and (($elements -contains 'run') -or ($elements -contains 'show'))) {{
        $candidates = if ($wordToComplete -like '-*') {{ $searchRunFlags }} else {{ $savedNames + $searchRunFlags }}
    }} elseif ($cmd -eq 'search' -and ($elements -contains 'rm')) {{
        $candidates = $savedNames
    }} elseif ($cmd -eq 'new' -and -not ($wordToComplete -like '-*')) {{
        $candidates = $savedNames + $subFlags['new']
    }} elseif ($cmd -in @('market', 'report', 'profession', 'compare', 'skills', 'trend', 'rising', 'salaries', 'salary-trend', 'velocity', 'companies') -and -not ($wordToComplete -like '-*')) {{
        $candidates = $profAliases + $subFlags[$cmd]
    }} elseif ($cmd -in @('city', 'compare-cities') -and -not ($wordToComplete -like '-*')) {{
        $candidates = $flagValues['--city'] + $subFlags[$cmd]
    }} else {{
        $candidates = $subFlags[$cmd]
    }}

    $candidates | Where-Object {{ $_ -like "$wordToComplete*" }} | ForEach-Object {{
        [System.Management.Automation.CompletionResult]::new($_, $_, 'ParameterValue', $_)
    }}
}}
"""


def generate_bash() -> str:
    flag_cases = '\n'.join(
        f"        {flag}) COMPREPLY=( $(compgen -W \"{' '.join(vals)}\" -- \"$cur\") ); return ;;"
        for flag, vals in FLAG_VALUES.items()
    )
    sub_cases = '\n'.join(
        f"        {cmd}) opts=\"{' '.join(flags)}\" ;;"
        for cmd, flags in grammar().commands.items()
    )
    return f"""# CareerFlow CLI tab completion for Bash
# Add to your ~/.bashrc:
#   eval "$(careerflow completion bash)"

_careerflow_saved_searches() {{
    local file="${{XDG_CONFIG_HOME:-$HOME/.config}}/careerflow/searches.json"
    if [[ -f "$file" ]]; then
        python3 -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf8")); print(" ".join(d.keys()) if isinstance(d,dict) else "")' "$file" 2>/dev/null || true
    fi
}}

_careerflow_complete() {{
    local cur prev cmd="" i opts=""
    COMPREPLY=()
    cur="${{COMP_WORDS[COMP_CWORD]}}"
    prev="${{COMP_WORDS[COMP_CWORD-1]}}"

    case "$prev" in
{flag_cases}
    esac

    local subcommands="{' '.join(grammar().commands)}"
    local global_flags="{' '.join(grammar().global_flags)}"
    local prof_aliases="{' '.join(PROFESSION_ALIASES)}"

    for ((i = 1; i < COMP_CWORD; i++)); do
        case " $subcommands " in
            *" ${{COMP_WORDS[i]}} "*) cmd="${{COMP_WORDS[i]}}"; break ;;
        esac
    done

    if [[ -z "$cmd" ]]; then
        COMPREPLY=( $(compgen -W "$subcommands $global_flags" -- "$cur") )
        return
    fi

    case "$cmd" in
{sub_cases}
    esac

    if [[ "$cmd" == "search" ]]; then
        for ((i = 2; i < COMP_CWORD; i++)); do
            if [[ "${{COMP_WORDS[i]}}" == "save" ]]; then
                opts="{' '.join(grammar().search_save)}"
                break
            elif [[ "${{COMP_WORDS[i]}}" == "run" || "${{COMP_WORDS[i]}}" == "show" ]]; then
                opts="$(_careerflow_saved_searches) {' '.join(grammar().search_run)}"
                break
            elif [[ "${{COMP_WORDS[i]}}" == "rm" ]]; then
                opts="$(_careerflow_saved_searches)"
                break
            fi
        done
    elif [[ "$cmd" == "new" && "$cur" != -* ]]; then
        opts="$(_careerflow_saved_searches) $opts"
    elif [[ "$cur" != -* ]]; then
        case "$cmd" in
            market|report|profession|compare|skills|trend|rising|salaries|salary-trend|velocity|companies)
                opts="$prof_aliases $opts"
                ;;
            city|compare-cities)
                opts="{' '.join(ALL_KNOWN_CITIES)} $opts"
                ;;
        esac
    fi

    COMPREPLY=( $(compgen -W "$opts" -- "$cur") )
}}

complete -F _careerflow_complete careerflow
"""


def generate_zsh() -> str:
    flag_cases = '\n'.join(
        f"        {flag}) compadd -- {' '.join(vals)}; return ;;"
        for flag, vals in FLAG_VALUES.items()
    )
    sub_cases = '\n'.join(
        f"        {cmd}) opts=({' '.join(flags)}) ;;"
        for cmd, flags in grammar().commands.items()
    )
    return f"""#compdef careerflow
# CareerFlow CLI tab completion for Zsh
# Add to your ~/.zshrc:
#   eval "$(careerflow completion zsh)"

_careerflow_saved_searches() {{
    local file="${{XDG_CONFIG_HOME:-$HOME/.config}}/careerflow/searches.json"
    if [[ -f "$file" ]]; then
        python3 -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf8")); print("\\n".join(d.keys()) if isinstance(d,dict) else "")' "$file" 2>/dev/null
    fi
}}

_careerflow() {{
    local cur prev cmd="" i
    local -a subcommands global_flags prof_aliases opts saved
    subcommands=({' '.join(grammar().commands)})
    global_flags=({' '.join(grammar().global_flags)})
    prof_aliases=({' '.join(PROFESSION_ALIASES)})

    cur="${{words[CURRENT]}}"
    prev="${{words[CURRENT-1]}}"

    case "$prev" in
{flag_cases}
    esac

    for ((i = 2; i < CURRENT; i++)); do
        if (( ${{subcommands[(Ie)${{words[i]}}]}} )); then
            cmd="${{words[i]}}"
            break
        fi
    done

    if [[ -z "$cmd" ]]; then
        compadd -- "${{subcommands[@]}}" "${{global_flags[@]}}"
        return
    fi

    case "$cmd" in
{sub_cases}
    esac

    if [[ "$cmd" == "search" ]]; then
        for ((i = 3; i < CURRENT; i++)); do
            if [[ "${{words[i]}}" == "save" ]]; then
                opts=({' '.join(grammar().search_save)})
                break
            elif [[ "${{words[i]}}" == "run" || "${{words[i]}}" == "show" ]]; then
                saved=(${{(f)"$(_careerflow_saved_searches)"}})
                opts=("${{saved[@]}}" {' '.join(grammar().search_run)})
                break
            elif [[ "${{words[i]}}" == "rm" ]]; then
                saved=(${{(f)"$(_careerflow_saved_searches)"}})
                compadd -- "${{saved[@]}}"
                return
            fi
        done
    elif [[ "$cmd" == "new" && "$cur" != -* ]]; then
        saved=(${{(f)"$(_careerflow_saved_searches)"}})
        opts=("${{saved[@]}}" "${{opts[@]}}")
    elif [[ "$cur" != -* ]]; then
        case "$cmd" in
            market|report|profession|compare|skills|trend|rising|salaries|salary-trend|velocity|companies)
                opts=("${{prof_aliases[@]}}" "${{opts[@]}}")
                ;;
            city|compare-cities)
                opts=({' '.join(ALL_KNOWN_CITIES)} "${{opts[@]}}")
                ;;
        esac
    fi

    compadd -- "${{opts[@]}}"
}}

if [[ -n "${{ZSH_VERSION:-}}" ]]; then
    compdef _careerflow careerflow
fi
"""


def generate_completion(shell: str) -> str:
    normalized = shell.strip().lower()
    if normalized == 'powershell':
        return generate_powershell()
    if normalized == 'bash':
        return generate_bash()
    if normalized == 'zsh':
        return generate_zsh()
    raise ValueError(f'Unsupported shell "{shell}". Choose one of: {", ".join(SHELLS)}.')
