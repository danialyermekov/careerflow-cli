"""Unit tests for benchmarks/mcp-vs-web/run_benchmark.py (0 Claude calls, MockTransport only)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx

SCRIPT_PATH = Path(__file__).resolve().parent.parent / 'benchmarks' / 'mcp-vs-web' / 'run_benchmark.py'


def _load_bench_module() -> Any:
    spec = importlib.util.spec_from_file_location('cf_bench_run', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_benchmark_has_russia_prompts_three_arms_and_counterbalanced_schedule(tmp_path: Path) -> None:
    bench = _load_bench_module()
    assert bench.ALL_ARMS == ('web', 'mcp_0_5_0', 'mcp_new')
    ru_prompts = [p for p in bench.PROMPTS if p.country == 'RU']
    assert len(ru_prompts) == 2

    # All prompts with ground_truth must require the structured MATCHED=...; MISSING=... trailer
    for p in bench.PROMPTS:
        if p.ground_truth is not None:
            assert 'MATCHED=' in p.text and 'MISSING=' in p.text

    cfgs = bench.build_mcp_server_configs(tmp_path)
    assert set(cfgs.keys()) == {'web', 'mcp_0_5_0', 'mcp_new'}
    cfg_050 = json.loads(cfgs['mcp_0_5_0'].read_text(encoding='utf-8'))
    assert 'careerflow-cli[mcp]==0.5.0' in cfg_050['mcpServers']['careerflow']['args']

    sched = bench.build_schedule(list(bench.PROMPTS[:2]), list(bench.ALL_ARMS), runs=2, done_keys=set())
    r1_arms = [arm for p, arm, r in sched if r == 1 and p.prompt_id == bench.PROMPTS[0].prompt_id]
    r2_arms = [arm for p, arm, r in sched if r == 2 and p.prompt_id == bench.PROMPTS[0].prompt_id]
    assert r1_arms == ['web', 'mcp_0_5_0', 'mcp_new']
    assert r2_arms == ['mcp_0_5_0', 'mcp_new', 'web']


def test_fetch_ground_truth_scopes_missing_skills_to_prompt_missing_max_items() -> None:
    bench = _load_bench_module()
    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            seen_bodies.append(body)
            prof = body.get('profession')
            if prof == 'Machine Learning Engineer':
                items = [
                    {'source': 'hh', 'source_id': '1', 'missing_skills': ['Airflow']},
                    {'source': 'hh', 'source_id': '2', 'missing_skills': ['Airflow']},
                    {'source': 'hh', 'source_id': '3', 'missing_skills': ['Spark']},
                ]
            else:
                items = [
                    {'source': 'hh', 'source_id': '4', 'missing_skills': ['Airflow']},
                    {'source': 'hh', 'source_id': '5', 'missing_skills': ['Kafka']},
                ]
            # Server top_missing includes 3-missing-skill noise ("Rust") that MUST NOT leak into <=1 ground truth!
            return httpx.Response(200, json={
                'total': len(items),
                'counts': {'all': 120, 'exact': 0, 'one': len(items), 'almost': 40, 'matched': len(items) + 40},
                'top_missing': [
                    {'skill': 'Rust', 'count': 99, 'only_missing': 0},
                    {'skill': 'Kubernetes', 'count': 88, 'only_missing': 0},
                ],
                'items': items,
            })
        return httpx.Response(404)

    ru_fit_prompt = next(p for p in bench.PROMPTS if p.prompt_id == 'p4_moscow_ml_fit_ru')
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gt = bench.fetch_ground_truth([ru_fit_prompt], client=client)

    assert len(seen_bodies) == 2
    assert all(b.get('country') == 'RU' and b.get('city') == 'moscow' and b.get('missing_max') == 1 for b in seen_bodies)
    truth = gt['p4_moscow_ml_fit_ru']
    assert truth['expected_matched_count'] == 5
    # Ground truth top_missing comes from the actual missing_max<=1 items, NOT 3-missing noise ("Rust")
    top_names = [r['skill'] for r in truth['top_missing']]
    assert top_names[0] == 'Airflow'
    assert 'Rust' not in top_names
    assert set(top_names) == {'Airflow', 'Spark', 'Kafka'}


def test_evaluate_quality_requires_trailer_never_picks_closest_and_uses_exact_skill_tokens(tmp_path: Path) -> None:
    bench = _load_bench_module()
    truth = {
        'country': 'RU',
        'missing_max': 1,
        'expected_matched_count': 30,
        'expected_ready_count': 30,
        'top_missing': [
            {'skill': 'Go', 'count': 12, 'only_missing': 5},
            {'skill': 'C', 'count': 9, 'only_missing': 4},
            {'skill': 'R', 'count': 7, 'only_missing': 2},
        ],
    }

    # 1. Missing trailer line -> NOT scored even when body mentions the exact count and skills
    no_trailer = 'Всего найдено 30 подходящих вакансий. Топ пробелов: Go, C, R.'
    q_missing = bench.evaluate_quality(no_trailer, truth)
    assert q_missing['scored'] is False
    assert q_missing['count_abs_error'] is None
    assert q_missing['missing_top3_recall'] is None

    # 2. Body mentions 30, but trailer claims 8 -> MUST score 8 (err=22), never grab closest body number 30
    #    Also tests whole-token skill comparison: MongoDB/Docker/Spark contain 'go'/'c'/'r' as substrings -> 0% recall!
    substring_trap = (
        'В таблице выше 30 строк, подробности см. ниже.\n'
        'MATCHED=8; MISSING=MongoDB, Docker, Spark'
    )
    q_trap = bench.evaluate_quality(substring_trap, truth)
    assert q_trap['scored'] is True
    assert q_trap['claimed_count'] == 8
    assert q_trap['count_abs_error'] == 22
    assert q_trap['missing_top3_recall'] == 0.0

    # 3. Exact trailer with alias (`Golang` -> `go`) scores 0 error and 100% recall
    good_answer = (
        'Таблица вакансий выше.\n'
        'MATCHED=30; MISSING=Golang, C, R'
    )
    q_good = bench.evaluate_quality(good_answer, truth)
    assert q_good['scored'] is True
    assert q_good['exact_count_match'] is True
    assert q_good['count_abs_error'] == 0
    assert q_good['missing_top3_recall'] == 1.0

    # 4. Report explicitly prints IMPROVED and REGRESSED verdicts between mcp_0_5_0 and mcp_new
    records = [
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'mcp_0_5_0', 'repeat': 1, 'is_error': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 20.0, 'num_turns': 4, 'total_tokens': 30000, 'output_tokens': 1500,
            'total_cost_usd': 0.12, 'urls_count': 8, 'sources': ['hh.ru'], 'quality': q_trap,
        },
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'mcp_new', 'repeat': 1, 'is_error': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 25.0, 'num_turns': 3, 'total_tokens': 22000, 'output_tokens': 1600,
            'total_cost_usd': 0.09, 'urls_count': 10, 'sources': ['hh.ru', 'freehire.me'], 'quality': q_good,
        },
    ]
    report = bench.generate_report(records, out_dir=tmp_path, kzt_rate=520.0, ground_truth={'p4_moscow_ml_fit_ru': truth})
    assert 'New MCP vs MCP 0.5.0 (improvements & regressions)' in report
    assert 'IMPROVED' in report
    assert 'REGRESSED' in report
    assert 'Quality trailer scored (%)' in report
    assert (tmp_path / 'ground_truth.json').is_file()
