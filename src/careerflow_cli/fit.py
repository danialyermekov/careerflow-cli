"""Vacancy skill-fit calculation, ranking, missing-max filtering, and gap aggregation."""
import contextlib
from collections import Counter
from dataclasses import dataclass
from typing import Any

from careerflow_cli.api import ApiError, CareerFlowClient
from careerflow_cli.charts import skill_label
from careerflow_cli.config import UserConfig

_SKILL_ALIASES = {
    'reactjs': 'react',
    'vuejs': 'vue',
    'nodejs': 'node',
    'postgres': 'postgresql',
    'k8s': 'kubernetes',
    'golang': 'go',
}


def normalize_skill(name: str) -> str:
    raw = ''.join(ch for ch in str(name).strip().lower() if ch not in ' ._-')
    return _SKILL_ALIASES.get(raw, raw)


def parse_skills_csv(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [s.strip() for s in raw.replace(';', ',').split(',') if s.strip()]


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
    user_set = {normalize_skill(s) for s in user_skills if str(s).strip()}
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
    paired = [(item, compute_fit(item.get('skills'), user_skills)) for item in items]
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


async def resolve_user_skills(
    skills_arg: str | None,
    client: CareerFlowClient,
    cfg: UserConfig,
) -> list[str]:
    """Priority: explicit --skills, then signed-in account profile, then local config."""
    explicit = parse_skills_csv(skills_arg)
    if explicit:
        return explicit
    if client.is_authenticated:
        from careerflow_cli.personal import extract_profile_skills

        with contextlib.suppress(ApiError):
            profile_skills = await extract_profile_skills(client)
            if profile_skills:
                return profile_skills
    return list(cfg.skills)
