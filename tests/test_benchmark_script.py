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

    cfgs = bench.build_mcp_server_configs(tmp_path)
    assert set(cfgs.keys()) == {'web', 'mcp_0_5_0', 'mcp_new'}
    cfg_050 = json.loads(cfgs['mcp_0_5_0'].read_text(encoding='utf-8'))
    assert 'careerflow-cli[mcp]==0.5.0' in cfg_050['mcpServers']['careerflow']['args']

    sched = bench.build_schedule(list(bench.PROMPTS[:2]), list(bench.ALL_ARMS), runs=2, done_keys=set())
    # Repeat 1 starts with web, repeat 2 rotates to mcp_0_5_0
    r1_arms = [arm for p, arm, r in sched if r == 1 and p.prompt_id == bench.PROMPTS[0].prompt_id]
    r2_arms = [arm for p, arm, r in sched if r == 2 and p.prompt_id == bench.PROMPTS[0].prompt_id]
    assert r1_arms == ['web', 'mcp_0_5_0', 'mcp_new']
    assert r2_arms == ['mcp_0_5_0', 'mcp_new', 'web']


def test_fetch_ground_truth_and_evaluate_quality_and_regression_report(tmp_path: Path) -> None:
    bench = _load_bench_module()
    seen_bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            seen_bodies.append(body)
            return httpx.Response(200, json={
                'total': 15,
                'counts': {'all': 120, 'exact': 3, 'one': 12, 'almost': 30, 'matched': 45},
                'top_missing': [
                    {'skill': 'kubernetes', 'count': 20, 'only_missing': 4},
                    {'skill': 'airflow', 'count': 14, 'only_missing': 3},
                    {'skill': 'spark', 'count': 10, 'only_missing': 2},
                ],
                'items': [],
            })
        return httpx.Response(404)

    ru_fit_prompt = next(p for p in bench.PROMPTS if p.prompt_id == 'p4_moscow_ml_fit_ru')
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gt = bench.fetch_ground_truth([ru_fit_prompt], client=client)

    assert len(seen_bodies) == 2  # ML Engineer + Data Scientist
    assert all(b.get('country') == 'RU' and b.get('city') == 'moscow' for b in seen_bodies)
    truth = gt['p4_moscow_ml_fit_ru']
    assert truth['expected_matched_count'] == 30
    assert truth['expected_ready_count'] == 30

    good_answer = 'Всего найдено 30 подходящих вакансий в Москве. Чаще всего не хватает: Kubernetes, Airflow и Spark.'
    q_good = bench.evaluate_quality(good_answer, truth)
    assert q_good['exact_count_mentioned'] is True
    assert q_good['count_abs_error'] == 0
    assert q_good['missing_top3_recall'] == 1.0

    bad_answer = 'Найдено 8 подходящих вакансий. Не хватает только Airflow.'
    q_bad = bench.evaluate_quality(bad_answer, truth)
    assert q_bad['exact_count_mentioned'] is False
    assert q_bad['count_abs_error'] == 22
    assert q_bad['missing_top3_recall'] == round(1 / 3, 3)

    # Report explicitly prints both IMPROVED and REGRESSED verdicts between mcp_0_5_0 and mcp_new
    records = [
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'mcp_0_5_0', 'repeat': 1, 'is_error': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 20.0, 'num_turns': 4, 'total_tokens': 30000, 'output_tokens': 1500,
            'total_cost_usd': 0.12, 'urls_count': 8, 'sources': ['hh.ru'], 'quality': q_bad,
        },
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'mcp_new', 'repeat': 1, 'is_error': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 25.0, 'num_turns': 3, 'total_tokens': 22000, 'output_tokens': 1600,
            'total_cost_usd': 0.09, 'urls_count': 10, 'sources': ['hh.ru', 'freehire.me'], 'quality': q_good,
        },
    ]
    report = bench.generate_report(records, out_dir=tmp_path, kzt_rate=520.0, ground_truth=gt)
    assert 'New MCP vs MCP 0.5.0 (improvements & regressions)' in report
    assert 'IMPROVED' in report
    assert 'REGRESSED' in report
    assert (tmp_path / 'ground_truth.json').is_file()
