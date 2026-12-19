"""Unit tests for benchmarks/mcp-vs-web/run_benchmark.py and CAREERFLOW_NO_AUTH isolation (0 Claude calls)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from careerflow_cli.auth_store import auth_disabled, get_token

SCRIPT_PATH = Path(__file__).resolve().parent.parent / 'benchmarks' / 'mcp-vs-web' / 'run_benchmark.py'


def _load_bench_module() -> Any:
    spec = importlib.util.spec_from_file_location('cf_bench_run', SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_careerflow_no_auth_blocks_token_lookup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    creds = tmp_path / 'credentials.json'
    creds.write_text(json.dumps({'https://careerflow.live': 'cf_cli_secret_token'}), encoding='utf-8')
    monkeypatch.setenv('PYTHON_KEYRING_BACKEND', 'keyring.backends.null.Keyring')
    monkeypatch.delenv('CAREERFLOW_NO_AUTH', raising=False)
    assert auth_disabled() is False
    assert get_token('https://careerflow.live', fallback_path=creds) == 'cf_cli_secret_token'

    monkeypatch.setenv('CAREERFLOW_NO_AUTH', '1')
    assert auth_disabled() is True
    assert get_token('https://careerflow.live', fallback_path=creds) is None


def test_benchmark_prompts_auth_isolation_preinstalled_venv_and_timeout(tmp_path: Path) -> None:
    bench = _load_bench_module()
    assert bench.ALL_ARMS == ('web', 'mcp_0_5_0', 'mcp_new')
    assert bench.DEFAULT_TIMEOUT_S == 600

    # Prompt 1 is KZ-wide Data Analyst (non-zero market, no city filter)
    p1 = bench.PROMPTS[0]
    assert p1.prompt_id == 'p1_kz_da_fit'
    assert p1.ground_truth is not None
    assert p1.ground_truth.professions == ('Data Analyst',)
    assert p1.ground_truth.city is None
    assert p1.ground_truth.missing_max == 2

    # Trailer instruction added ONLY for MCP arms, not web
    assert 'MATCHED=' not in p1.text_for_arm('web')
    assert 'MATCHED=' in p1.text_for_arm('mcp_0_5_0')
    assert 'MATCHED=' in p1.text_for_arm('mcp_new')

    # Pre-installed venv python avoids uvx overhead and disables OS keyring/auth/cache in env
    fake_py = tmp_path / 'venv050' / 'python.exe'
    cfgs = bench.build_mcp_server_configs(tmp_path, mcp_050_python=fake_py)
    cfg_050 = json.loads(cfgs['mcp_0_5_0'].read_text(encoding='utf-8'))['mcpServers']['careerflow']
    cfg_new = json.loads(cfgs['mcp_new'].read_text(encoding='utf-8'))['mcpServers']['careerflow']
    assert cfg_050['command'] == str(fake_py)
    assert cfg_050['args'] == ['-m', 'careerflow_cli.main', 'mcp']
    for cfg in (cfg_050, cfg_new):
        assert cfg['env']['CAREERFLOW_NO_AUTH'] == '1'
        assert cfg['env']['CAREERFLOW_NO_CACHE'] == '1'
        assert cfg['env']['PYTHON_KEYRING_BACKEND'] == 'keyring.backends.null.Keyring'

    sched = bench.build_schedule(list(bench.PROMPTS[:2]), list(bench.ALL_ARMS), runs=2, done_keys=set())
    r1_arms = [arm for p, arm, r in sched if r == 1 and p.prompt_id == bench.PROMPTS[0].prompt_id]
    r2_arms = [arm for p, arm, r in sched if r == 2 and p.prompt_id == bench.PROMPTS[0].prompt_id]
    assert r1_arms == ['web', 'mcp_0_5_0', 'mcp_new']
    assert r2_arms == ['mcp_0_5_0', 'mcp_new', 'web']


def test_fetch_ground_truth_aligns_with_server_top_missing_and_handles_rank3_ties() -> None:
    bench = _load_bench_module()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            body = json.loads(request.content)
            prof = body.get('profession')
            if prof == 'Machine Learning Engineer':
                return httpx.Response(200, json={
                    'total': 19,
                    'counts': {'all': 466, 'exact': 0, 'one': 19, 'almost': 108, 'matched': 127},
                    'top_missing': [
                        {'skill': 'Machine Learning', 'count': 76, 'only_missing': 12},
                        {'skill': 'LLM', 'count': 61, 'only_missing': 3},
                        {'skill': 'C++', 'count': 10, 'only_missing': 1},
                        {'skill': 'Spark', 'count': 10, 'only_missing': 1},
                        {'skill': 'Airflow', 'count': 10, 'only_missing': 1},
                    ],
                    'items': [],
                })
            return httpx.Response(200, json={
                'total': 8,
                'counts': {'all': 109, 'exact': 1, 'one': 7, 'almost': 21, 'matched': 29},
                'top_missing': [
                    {'skill': 'Machine Learning', 'count': 21, 'only_missing': 3},
                    {'skill': 'LLM', 'count': 6, 'only_missing': 1},
                ],
                'items': [],
            })
        return httpx.Response(404)

    ru_fit_prompt = next(p for p in bench.PROMPTS if p.prompt_id == 'p4_moscow_ml_fit_ru')
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        gt = bench.fetch_ground_truth([ru_fit_prompt], client=client)

    truth = gt['p4_moscow_ml_fit_ru']
    assert truth['expected_matched_count'] == 27
    assert truth['top3_cutoff_count'] == 10
    # All 3 tied skills at count=10 (C++, Spark, Airflow) MUST be eligible for rank 3!
    assert set(truth['top3_eligible']) == {'Machine Learning', 'LLM', 'C++', 'Spark', 'Airflow'}

    # Picking ANY of the tied 3rd-place skills (e.g. Spark instead of alphabetically-first Airflow) scores 100%!
    ans_spark = 'Ответ\nMATCHED=27; MISSING=Machine Learning, LLM, Spark'
    q_spark = bench.evaluate_quality(ans_spark, truth)
    assert q_spark['scored'] is True
    assert q_spark['count_abs_error'] == 0
    assert q_spark['missing_top3_recall'] == 1.0


def test_evaluate_quality_trailer_exact_tokens_web_unscored_timeouts_and_drift(tmp_path: Path) -> None:
    bench = _load_bench_module()
    truth = {
        'country': 'RU',
        'missing_max': 1,
        'expected_matched_count': 30,
        'expected_ready_count': 30,
        'counts': {'all': 200, 'exact': 5, 'one': 25, 'almost': 40, 'matched': 70},
        'top_missing': [
            {'skill': 'Go', 'count': 12, 'only_missing': 5},
            {'skill': 'C', 'count': 9, 'only_missing': 4},
            {'skill': 'R', 'count': 7, 'only_missing': 2},
        ],
        'top3_eligible': ['Go', 'C', 'R'],
    }

    # Missing trailer -> unscored
    assert bench.evaluate_quality('Всего 30 вакансий: Go, C, R', truth)['scored'] is False

    # Substring trap (MongoDB/Docker/Spark contain go/c/r) -> 0% recall, and never grabs body's 30
    q_trap = bench.evaluate_quality('30 строк.\nMATCHED=8; MISSING=MongoDB, Docker, Spark', truth)
    assert q_trap['count_abs_error'] == 22
    assert q_trap['missing_top3_recall'] == 0.0

    # Good answer with alias Golang -> go
    q_good = bench.evaluate_quality('Готово.\nMATCHED=30; MISSING=Golang, C, R', truth)
    assert q_good['count_abs_error'] == 0
    assert q_good['missing_top3_recall'] == 1.0

    # Snapshot drift detection
    snap_before = {'KZ': {'updated': '2026-12-19', 'open': 1850}, 'RU': {'updated': '2026-12-19', 'open': 3000}}
    snap_same = {'KZ': {'updated': '2026-12-19', 'open': 1850}, 'RU': {'updated': '2026-12-19', 'open': 3000}}
    snap_after = {'KZ': {'updated': '2026-12-20', 'open': 1910}, 'RU': {'updated': '2026-12-19', 'open': 3000}}
    assert bench.detect_snapshot_drift(snap_before, snap_same) == []
    drifts = bench.detect_snapshot_drift(snap_before, snap_after)
    assert len(drifts) == 1 and 'KZ' in drifts[0]

    # Report: web has quality=None (`n/a (web)`), timeouts are explicitly surfaced, drift warning printed
    records = [
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'web', 'repeat': 1, 'is_error': False, 'timed_out': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 95.0, 'num_turns': 18, 'total_tokens': 80000, 'output_tokens': 4000,
            'total_cost_usd': 0.30, 'urls_count': 10, 'url_check': {'live': 9}, 'sources': ['hh.ru'], 'quality': None,
        },
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'web', 'repeat': 2, 'is_error': True, 'timed_out': True,
            'resolved_models': [], 'effort': 'medium',
            'wall_seconds': 600.0, 'num_turns': 0, 'total_tokens': 0, 'output_tokens': 0,
            'total_cost_usd': 0.0, 'urls_count': 0, 'url_check': {'live': 0}, 'sources': [], 'quality': None,
        },
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'mcp_0_5_0', 'repeat': 1, 'is_error': False, 'timed_out': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 20.0, 'num_turns': 4, 'total_tokens': 30000, 'output_tokens': 1500,
            'total_cost_usd': 0.12, 'urls_count': 8, 'url_check': {'live': 8}, 'sources': ['hh.ru'], 'quality': q_trap,
        },
        {
            'prompt_id': 'p4_moscow_ml_fit_ru', 'arm': 'mcp_new', 'repeat': 1, 'is_error': False, 'timed_out': False,
            'resolved_models': ['claude-opus-5-5'], 'effort': 'medium',
            'wall_seconds': 25.0, 'num_turns': 3, 'total_tokens': 22000, 'output_tokens': 1600,
            'total_cost_usd': 0.09, 'urls_count': 10, 'url_check': {'live': 10}, 'sources': ['hh.ru', 'freehire.me'], 'quality': q_good,
        },
    ]
    run_meta = {
        'git_commit': '7898669',
        'git_dirty': False,
        'mcp_new_version': '0.5.0',
        'mcp_0_5_0_version': '0.5.0',
        'mcp_0_5_0_launch_mode': 'preinstalled_venv',
        'timeout_seconds': 600,
        'snapshot_before': snap_before,
        'snapshot_after': snap_after,
        'data_drift': drifts,
    }
    report = bench.generate_report(
        records,
        out_dir=tmp_path,
        kzt_rate=520.0,
        ground_truth={'p4_moscow_ml_fit_ru': truth},
        run_meta=run_meta,
    )
    assert 'n/a (web)' in report
    assert '1 ok / 1 err / 1 timeout' in report
    assert '1/2 (1 timeout)' in report
    assert 'WARNING: Server market snapshot changed during this benchmark run!' in report
    assert '7898669' in report
    assert 'IMPROVED' in report
    assert 'REGRESSED' in report
    assert (tmp_path / 'run_meta.json').is_file()
