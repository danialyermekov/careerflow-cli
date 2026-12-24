"""Generate native shell completion scripts for PowerShell, Bash, and Zsh."""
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

SUBCOMMANDS = (
    'market',
    'report',
    'juniors',
    'professions',
    'profession',
    'compare',
    'compare-cities',
    'skills',
    'trend',
    'rising',
    'salaries',
    'salary-trend',
    'breakdown',
    'velocity',
    'companies',
    'cities',
    'digest',
    'me',
    'vacancies',
    'last',
    'show',
    'open',
    'search',
    'new',
    'seen',
    'match',
    'learn',
    'login',
    'logout',
    'whoami',
    'applications',
    'apps',
    'apply',
    'history',
    'roadmap',
    'courses',
    'ask',
    'telegram',
    'config',
    'completion',
    'update',
    'upgrade',
    'mcp',
    'init',
    'doctor',
    'roi',
    'whatif',
    'commands',
    'cmds',
    'help',
)

GLOBAL_FLAGS = ('--version', '--api-url', '--lang', '--country', '--no-splash', '--no-color', '--help')

PROFESSION_ALIASES = (
    'da', 'ds', 'de', 'ba', 'ml', 'qa', 'pm', 'proj', 'ux', 'mobile',
    'fe', 'fs', 'be', '1c', 'cloud', 'devops', 'sec', 'sysadmin', 'support', 'architect', 'se',
    'java', 'python', 'go', 'csharp', 'php', 'cpp',
)

SUBCOMMAND_FLAGS: dict[str, tuple[str, ...]] = {
    'market': ('--place', '--level', '--days', '--json'),
    'report': ('--country', '--place', '--level', '--days', '--md', '--html', '--json', '-o', '--output', '--open'),
    'juniors': ('--experience', '--json'),
    'professions': ('--json',),
    'profession': ('--json',),
    'compare': ('--place', '--level', '--csv', '--md', '--json'),
    'compare-cities': ('--country', '--profession', '--level', '--source', '--csv', '--md', '--json'),
    'skills': ('--place', '--level', '--trend', '--days', '--skills', '--limit', '--csv', '--md', '--json'),
    'trend': ('--country', '--place', '--level', '--days', '--md', '--json'),
    'rising': ('--country', '--days', '--limit', '--md', '--json'),
    'salaries': ('--place', '--level', '--csv', '--md', '--json'),
    'salary-trend': ('--country', '--level', '--currency', '--days', '--md', '--json'),
    'breakdown': ('level', 'experience', 'work_format', 'eligibility', 'city', 'source', '--country', '--days', '--md', '--json'),
    'velocity': ('--country', '--days', '--md', '--json'),
    'companies': ('--place', '--city', '--format', '--eligibility', '--level', '--source', '--limit', '--top', '--weekly', '--weeks', '--csv', '--md', '--json'),
    'cities': ('--level', '--source', '--limit', '--top', '--csv', '--md', '--json'),
    'digest': ('--stale-days', '--mark-seen', '--short', '--json'),
    'me': ('--skills', '--profession', '--place', '--city', '--format', '--eligibility', '--level', '--min-salary', '-x', '--exclude', '--days', '--missing-max', '--limit', '--md', '--json'),
    'vacancies': (
        '-q', '--query', '--profession', '--place', '--city', '--format', '--eligibility', '--level', '--source', '--salary-only',
        '--min-salary', '-x', '--exclude', '--skills', '--fit', '--sort', '--since', '--missing-max', '--hide-applied',
        '--dedupe', '--exclude-seen', '--mark-seen', '--seen-bucket', '--no-local',
        '--limit', '--urls', '--csv', '--md', '--json', '-o', '--output', '--append',
    ),
    'seen': ('list', 'mark', 'rm', 'unmark', 'clear', '--bucket', '--limit', '--json'),
    'last': ('--urls', '--csv', '--md', '--json'),
    'show': ('--json',),
    'open': ('--print-url',),
    'search': ('save', 'list', 'run', 'show', 'sync', 'rm'),
    'new': ('--urls', '--csv', '--md', '--json', '-o', '--output', '--append', '--watch', '--notify'),
    'match': ('--from-profile', '--save', '--json'),
    'learn': (),
    'login': ('--no-browser', '--device-name'),
    'logout': (),
    'whoami': ('--json',),
    'applications': ('list', 'update', 'delete', 'stats', 'export', '--status', '--json'),
    'apps': ('list', 'update', 'delete', 'stats', 'export', '--status', '--json'),
    'apply': ('--status', '--note', '--json'),
    'history': ('--limit', '--json'),
    'roadmap': ('--done', '--undone', '--profession', '--pace', '--remind', '--no-remind', '--json'),
    'courses': ('--free', '--json'),
    'ask': ('--provider', '--session', '--deep', '--json'),
    'telegram': ('status', 'link', 'unlink', '--no-browser', '--json'),
    'config': ('--lang', '--country', '--place', '--skills', '--add-skills', '--rm-skills', '--sync-skills', '--api-url', '--reset', '--json'),
    'completion': SHELLS,
    'update': ('--check', '-y', '--yes', '--json'),
    'upgrade': ('--check', '-y', '--yes', '--json'),
    'mcp': ('install', 'uninstall', 'claude-desktop', 'cursor', 'claude-code', 'codex', '--mode', '--project', '--path', '--dry-run', '--json'),
    'init': ('--country', '--lang', '--place'),
    'doctor': ('--json',),
    'roi': ('--skills', '--place', '--city', '--format', '--eligibility', '--level', '--limit', '--top', '--csv', '--md', '--json'),
    'whatif': ('--country', '--skills', '--profession', '--place', '--city', '--format', '--eligibility', '--level', '--missing-max', '--md', '--json'),
    'commands': ('--all', '--json'),
    'cmds': ('--all', '--json'),
    'help': ('--all', '--json'),
}

SEARCH_SAVE_FLAGS = (
    '-q', '--query', '--profession', '--place', '--city', '--format', '--eligibility', '--level', '--source', '--salary-only',
    '--min-salary', '-x', '--exclude', '--skills', '--fit', '--sort', '--since', '--missing-max', '--hide-applied', '--limit',
)

SEARCH_RUN_FLAGS = ('--urls', '--csv', '--md', '--json', '-o', '--output', '--append')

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
        for cmd, flags in SUBCOMMAND_FLAGS.items()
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

    $subcommands = {_ps_array(SUBCOMMANDS)}
    $globalFlags = {_ps_array(GLOBAL_FLAGS)}
    $profAliases = {_ps_array(PROFESSION_ALIASES)}
    $searchSaveFlags = {_ps_array(SEARCH_SAVE_FLAGS)}
    $searchRunFlags = {_ps_array(SEARCH_RUN_FLAGS)}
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
        for cmd, flags in SUBCOMMAND_FLAGS.items()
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

    local subcommands="{' '.join(SUBCOMMANDS)}"
    local global_flags="{' '.join(GLOBAL_FLAGS)}"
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
                opts="{' '.join(SEARCH_SAVE_FLAGS)}"
                break
            elif [[ "${{COMP_WORDS[i]}}" == "run" || "${{COMP_WORDS[i]}}" == "show" ]]; then
                opts="$(_careerflow_saved_searches) {' '.join(SEARCH_RUN_FLAGS)}"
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
            market|profession|compare|skills|salaries|companies)
                opts="$prof_aliases $opts"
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
        for cmd, flags in SUBCOMMAND_FLAGS.items()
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
    subcommands=({' '.join(SUBCOMMANDS)})
    global_flags=({' '.join(GLOBAL_FLAGS)})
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
                opts=({' '.join(SEARCH_SAVE_FLAGS)})
                break
            elif [[ "${{words[i]}}" == "run" || "${{words[i]}}" == "show" ]]; then
                saved=(${{(f)"$(_careerflow_saved_searches)"}})
                opts=("${{saved[@]}}" {' '.join(SEARCH_RUN_FLAGS)})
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
            market|profession|compare|skills|salaries|companies)
                opts=("${{prof_aliases[@]}}" "${{opts[@]}}")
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
