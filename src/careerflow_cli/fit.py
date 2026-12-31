"""Vacancy skill-fit calculation, ranking, missing-max filtering, and gap aggregation."""
from collections import Counter
from dataclasses import dataclass
from typing import Any

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.charts import skill_label
from careerflow_cli.config import UserConfig

_SKILL_ALIASES: dict[str, str] = {
    'py': 'python',
    'python3': 'python',
    'reactjs': 'react',
    'vuejs': 'vue',
    'angularjs': 'angular',
    'nodejs': 'node',
    'nextjs': 'nextjs',
    'pg': 'postgresql',
    'postgre': 'postgresql',
    'postgres': 'postgresql',
    'psql': 'postgresql',
    'mongo': 'mongodb',
    'mssql': 'mssqlserver',
    'sqlserver': 'mssqlserver',
    'microsoftsqlserver': 'mssqlserver',
    'tsql': 'mssqlserver',
    'k8s': 'kubernetes',
    'kube': 'kubernetes',
    'golang': 'go',
    'js': 'javascript',
    'ts': 'typescript',
    'sklearn': 'scikitlearn',
    'scikit': 'scikitlearn',
    'torch': 'pytorch',
    'tf': 'terraform',
    'pbi': 'powerbi',
    'googlecloud': 'gcp',
    'amazonwebservices': 'aws',
    'apacheairflow': 'airflow',
    'apachekafka': 'kafka',
    'apachespark': 'spark',
    'pyspark': 'spark',
    'csharp': 'c#',
    'cpp': 'c++',
    'dotnet': 'c#',
    'net': 'c#',
    'efcore': 'entityframework',
    'cicd': 'ci/cd',
    'ghactions': 'githubactions',
}

_CANONICAL_DISPLAY: dict[str, str] = {
    'python': 'Python',
    'react': 'React',
    'vue': 'Vue',
    'angular': 'Angular',
    'node': 'Node.js',
    'nextjs': 'Next.js',
    'postgresql': 'PostgreSQL',
    'mongodb': 'MongoDB',
    'mssqlserver': 'MS SQL Server',
    'kubernetes': 'Kubernetes',
    'go': 'Go',
    'javascript': 'JavaScript',
    'typescript': 'TypeScript',
    'scikitlearn': 'scikit-learn',
    'pytorch': 'PyTorch',
    'terraform': 'Terraform',
    'powerbi': 'Power BI',
    'gcp': 'GCP',
    'aws': 'AWS',
    'airflow': 'Airflow',
    'kafka': 'Kafka',
    'spark': 'Spark',
    'c#': 'C#',
    'c++': 'C++',
    'entityframework': 'Entity Framework',
    'ci/cd': 'CI/CD',
    'githubactions': 'GitHub Actions',
}


# What a skill cannot be used without, for what a person knows: the server counts the same (tests/contracts/market_rules.json).
IMPLIED: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(('typescript', 'node.js', 'react native'), ('javascript',)),
    **dict.fromkeys(('next.js', 'redux'), ('react.js',)),
    'nestjs': ('node.js', 'typescript'),
    **dict.fromkeys(('react.js', 'vue.js', 'angular.js'), ('javascript', 'html', 'css')),
    **dict.fromkeys(('django', 'flask', 'fastapi', 'pandas', 'numpy', 'scikit-learn', 'pytorch', 'tensorflow', 'pytest'), ('python',)),
    **dict.fromkeys(('spring', 'hibernate'), ('java',)), 'entity framework': ('c#',), 'unity': ('c#',),
    **dict.fromkeys(('unreal engine', 'qt'), ('c++',)), 'flutter': ('dart',), 'ruby on rails': ('ruby',),
    **dict.fromkeys(('laravel', 'symfony'), ('php',)),
    **dict.fromkeys(('mysql', 'postgresql', 'ms sql server', 'oracle', 'clickhouse', 'greenplum', 'bigquery', 'snowflake', 'dbt'), ('sql',)),
    **dict.fromkeys(('deep learning', 'gradient boosting'), ('machine learning',)),
    'helm': ('kubernetes',), 'kubernetes': ('docker',), 'jenkins': ('ci/cd',),
}


def count_or(data: dict[str, Any], name: str, default: int) -> int:
    """A number from an answer of the server; zero is an answer too."""
    value = data.get(name)
    return default if value is None else int(value)


def normalize_skill(name: str) -> str:
    raw = ''.join(ch for ch in str(name).strip().lower() if ch not in ' ._-')
    return _SKILL_ALIASES.get(raw, raw)


_IMPLIED_KEYS = {normalize_skill(skill): tuple(normalize_skill(name) for name in others) for skill, others in IMPLIED.items()}


def canonicalize_skill(name: str) -> str:
    """Resolve common shorthand skill aliases (e.g. `pg` -> `PostgreSQL`, `sklearn` -> `scikit-learn`)."""
    clean = str(name).strip()
    if not clean:
        return ''
    raw_key = ''.join(ch for ch in clean.lower() if ch not in ' ._-')
    if raw_key in _SKILL_ALIASES:
        canonical_key = _SKILL_ALIASES[raw_key]
        return _CANONICAL_DISPLAY.get(canonical_key, clean)
    return clean


def canonicalize_skills(skills: list[str]) -> list[str]:
    """Expand aliases and deduplicate skills while preserving order."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in skills:
        canon = canonicalize_skill(raw)
        if not canon:
            continue
        norm = normalize_skill(canon)
        if norm in seen:
            continue
        seen.add(norm)
        out.append(canon)
    return out


def parse_skills_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    return canonicalize_skills([s.strip() for s in raw.replace(';', ',').split(',') if s.strip()])


def known_skills(user_skills: list[str]) -> set[str]:
    """The normalized skills of a person with those they imply: React is not used without JavaScript."""
    known = {normalize_skill(s) for s in user_skills if str(s).strip()}
    waiting = list(known)
    while waiting:
        for skill in _IMPLIED_KEYS.get(waiting.pop(), ()):
            if skill not in known:
                known.add(skill)
                waiting.append(skill)
    return known


@dataclass(frozen=True)
class VacancyFit:
    matched: int
    total: int
    missing: tuple[str, ...]

    @property
    def ratio(self) -> float:
        return self.matched / self.total if self.total > 0 else -1.0

    @property
    def label(self) -> str:
        return f'{self.matched}/{self.total}' if self.total > 0 else '—'


def compute_fit(vacancy_skills: list[str] | None, user_skills: list[str]) -> VacancyFit:
    if not vacancy_skills:
        return VacancyFit(matched=0, total=0, missing=())
    user_set = known_skills(user_skills)
    seen: set[str] = set()
    matched = 0
    missing: list[str] = []
    for raw in vacancy_skills:
        clean = str(raw).strip()
        if not clean:
            continue
        norm = normalize_skill(clean)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        if norm in user_set:
            matched += 1
        else:
            missing.append(clean)
    return VacancyFit(matched=matched, total=len(seen), missing=tuple(missing))


def fit_from_match_item(item: dict[str, Any], user_skills: list[str]) -> VacancyFit:
    """Build VacancyFit from server-provided `matched_skills`/`missing_skills`, falling back to `compute_fit`."""
    matched_raw = item.get('matched_skills')
    missing_raw = item.get('missing_skills')
    if isinstance(matched_raw, list) and isinstance(missing_raw, list):
        matched_clean = [str(s).strip() for s in matched_raw if str(s).strip()]
        missing_clean = tuple(str(s).strip() for s in missing_raw if str(s).strip())
        return VacancyFit(
            matched=len(matched_clean),
            total=len(matched_clean) + len(missing_clean),
            missing=missing_clean,
        )
    return compute_fit(item.get('skills'), user_skills)


def fit_sort_key(fit: VacancyFit) -> tuple[int, float, int, int]:
    """Higher is better: postings with detected skills first, higher ratio, fewer missing, more matched."""
    has_skills = 1 if fit.total > 0 else 0
    return (has_skills, fit.ratio, -len(fit.missing), fit.matched)


def apply_fit_and_filter(
    items: list[dict[str, Any]],
    user_skills: list[str],
    *,
    sort_by_fit: bool = False,
    missing_max: int | None = None,
) -> list[tuple[dict[str, Any], VacancyFit]]:
    paired = [(item, fit_from_match_item(item, user_skills)) for item in items]
    if missing_max is not None:
        paired = [
            (item, fit)
            for item, fit in paired
            if fit.total > 0 and len(fit.missing) <= missing_max
        ]
    if sort_by_fit:
        paired.sort(key=lambda pair: fit_sort_key(pair[1]), reverse=True)
    return paired


def top_missing_skills(fits: list[VacancyFit], *, limit: int = 5) -> list[tuple[str, int]]:
    counts: Counter[str] = Counter()
    display: dict[str, str] = {}
    for fit in fits:
        for raw in fit.missing:
            norm = normalize_skill(raw)
            counts[norm] += 1
            if norm not in display:
                display[norm] = skill_label(raw)
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], display[kv[0]]))
    return [(display[norm], count) for norm, count in ranked[:limit]]


@dataclass(frozen=True)
class ResolvedSkills:
    skills: list[str]
    source: str | None
    account_count: int | None
    config_count: int
    account_error: str | None = None


async def resolve_user_skills_detail(
    skills_arg: str | None,
    client: CareerFlowClient,
    cfg: UserConfig,
) -> ResolvedSkills:
    """Resolve active skills (priority: --skills -> account profile -> config) with source metadata."""
    explicit = parse_skills_csv(skills_arg)
    cfg_skills = list(cfg.skills)
    if explicit:
        return ResolvedSkills(
            skills=explicit,
            source='flag',
            account_count=None,
            config_count=len(cfg_skills),
        )
    account_count: int | None = None
    account_error: str | None = None
    if client.is_authenticated:
        import httpx

        from careerflow_cli.personal import extract_profile_skills

        try:
            profile_skills = await extract_profile_skills(client)
            account_count = len(profile_skills)
            if profile_skills:
                return ResolvedSkills(
                    skills=profile_skills,
                    source='account',
                    account_count=account_count,
                    config_count=len(cfg_skills),
                )
        except (ApiError, httpx.HTTPError) as error:
            account_error = str(error) or 'unavailable'
    return ResolvedSkills(
        skills=cfg_skills,
        source='config' if cfg_skills else None,
        account_count=account_count,
        config_count=len(cfg_skills),
        account_error=account_error,
    )


async def resolve_user_skills(
    skills_arg: str | None,
    client: CareerFlowClient,
    cfg: UserConfig,
) -> list[str]:
    """Priority: explicit --skills, then signed-in account profile, then local config."""
    detail = await resolve_user_skills_detail(skills_arg, client, cfg)
    return detail.skills
