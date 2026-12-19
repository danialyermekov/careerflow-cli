"""TDD tests for `careerflow scan <resume>` local resume skill extraction and market fit."""
from __future__ import annotations

import json
import zipfile
import zlib
from pathlib import Path

import httpx
import pytest

from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig, load_config


def _make_minimal_docx(path: Path, paragraphs: list[str]) -> Path:
    body = ''.join(f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paragraphs)
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{body}</w:body></w:document>'
    )
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('word/document.xml', xml)
    return path


def _make_minimal_pdf(path: Path, text: str) -> Path:
    escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
    stream_raw = f'BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET'.encode('latin1')
    compressed = zlib.compress(stream_raw)
    pdf_bytes = (
        b'%PDF-1.4\n'
        b'1 0 obj << /Type /Catalog >> endobj\n'
        b'2 0 obj << /Length ' + str(len(compressed)).encode('ascii') + b' /Filter /FlateDecode >>\n'
        b'stream\n' + compressed + b'\nendstream\nendobj\n'
        b'%%EOF\n'
    )
    path.write_bytes(pdf_bytes)
    return path


def test_extract_skills_from_text_accuracy_and_no_false_positives() -> None:
    from careerflow_cli.scan import extract_skills_from_text

    resume = (
        'Backend & ML Engineer at Great Company (R&D team).\n'
        'We create products and go to production regularly using Google Cloud.\n'
        'Core stack: Python, SQL, pg, k8s, Docker, FastAPI, scikit-learn, MLOps, C++, Power BI.\n'
        'Also built A/B testing pipelines and worked with Go, Rust, and 1C integrations.\n'
    )
    skills = extract_skills_from_text(resume)
    lowered = {s.lower() for s in skills}

    for want in (
        'python', 'sql', 'postgresql', 'kubernetes', 'docker', 'fastapi',
        'scikit-learn', 'mlops', 'c++', 'power bi', 'a/b testing', 'go', 'rust', '1c', 'gcp',
    ):
        assert want in lowered, f'Expected {want!r} in {skills}'

    # No false positives from ordinary prose words
    for forbidden in ('c', 'r', 'react', 'c#'):
        assert forbidden not in lowered, f'Unexpected false positive {forbidden!r} in {skills}'


def test_extract_text_from_docx_and_pdf_without_external_deps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from careerflow_cli.scan import extract_skills_from_text, read_resume_text

    docx_file = _make_minimal_docx(
        tmp_path / 'cv.docx',
        ['Data Scientist', 'Skills: Python, PyTorch, SQL, Docker, Airflow, ClickHouse'],
    )
    docx_text = read_resume_text(docx_file)
    docx_skills = {s.lower() for s in extract_skills_from_text(docx_text)}
    assert {'python', 'pytorch', 'sql', 'docker', 'airflow', 'clickhouse'}.issubset(docx_skills)

    # Test stdlib FlateDecode PDF extractor even when pypdf is absent
    monkeypatch.setattr('careerflow_cli.scan._try_pypdf', lambda _path: None)
    pdf_file = _make_minimal_pdf(tmp_path / 'cv.pdf', 'Skills: Python, SQL, Docker, FastAPI, PostgreSQL')
    pdf_text = read_resume_text(pdf_file)
    pdf_skills = {s.lower() for s in extract_skills_from_text(pdf_text)}
    assert {'python', 'sql', 'docker', 'fastapi', 'postgresql'}.issubset(pdf_skills)

    # Image-only / empty PDF gives a clear error
    empty_pdf = tmp_path / 'scanned.pdf'
    empty_pdf.write_bytes(b'%PDF-1.4\n%%EOF\n')
    with pytest.raises(ValueError, match='PDF'):
        read_resume_text(empty_pdf)


def test_cli_scan_never_sends_resume_text_supports_save_json_md_and_ru(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    resume = tmp_path / 'my_cv.md'
    resume.write_text(
        '# Danial Yermekov\n'
        'Email: private-secret@example.com | Phone: +7-701-000-0000\n'
        '## Skills\n'
        'Python, SQL, Docker, PostgreSQL, scikit-learn, Git\n',
        encoding='utf-8',
    )
    cfg_path = tmp_path / 'config.toml'
    last_path = tmp_path / 'last_vacancies.json'
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.config.config_path', lambda: cfg_path)
    monkeypatch.setattr('careerflow_cli.scan.save_config', lambda cfg: cfg_path.write_text(
        f'skills = {json.dumps(cfg.skills)}\n', encoding='utf-8'
    ))
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: last_path)

    sent_payloads: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent_payloads.append(f'{request.url} {request.content.decode("utf-8", errors="replace")}')
        if request.url.path == '/market/history':
            return httpx.Response(200, json={'updated': '2026-12-19', 'skills': [{'skill': 'python', 'share': 0.7}]})
        if request.url.path == '/recommend' and request.method == 'POST':
            return httpx.Response(
                200,
                json={
                    'top_profession': 'Data Scientist',
                    'final_scores': {'Data Scientist': 0.84, 'Machine Learning Engineer': 0.76, 'Data Analyst': 0.68},
                },
            )
        if request.url.path == '/market/vacancies/match' and request.method == 'POST':
            return httpx.Response(
                200,
                json={
                    'updated': '2026-12-19',
                    'total': 18,
                    'offset': 0,
                    'counts': {'all': 420, 'exact': 3, 'one': 15, 'almost': 60, 'matched': 78},
                    'top_missing': [
                        {'skill': 'pytorch', 'count': 24, 'only_missing': 6},
                        {'skill': 'airflow', 'count': 19, 'only_missing': 4},
                    ],
                    'items': [
                        {
                            'id': 'v1',
                            'source': 'hh',
                            'source_id': '101',
                            'title': 'Junior Data Scientist',
                            'company': 'Kaspi',
                            'location_city': 'almaty',
                            'location_country': 'KZ',
                            'work_format': 'office',
                            'eligibility': 'kz',
                            'salary_min': 800000,
                            'salary_max': 1100000,
                            'salary_currency': 'KZT',
                            'salary_period': 'month',
                            'published_at': '2026-12-19',
                            'url': 'https://hh.kz/vacancy/101',
                            'skills': ['python', 'sql', 'docker'],
                            'matched_skills': ['python', 'sql', 'docker'],
                            'missing_skills': [],
                        },
                    ],
                },
            )
        return httpx.Response(404)

    # 1. JSON + --save
    client_j = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main_mod.main(['scan', str(resume), '--save', '--json'], client=client_j) == 0
    data = json.loads(capsys.readouterr().out)
    assert data['file'] == 'my_cv.md'
    assert data['privacy'] == 'local_only'
    assert data['ready_now'] == 18
    assert data['total_open'] == 420
    assert data['top_professions'][0]['profession'] == 'Data Scientist'
    assert data['top_missing'][0] == {'skill': 'PyTorch', 'count': 24, 'only_missing': 6}
    assert data['saved'] is True
    assert len(data['top_vacancies']) == 1
    assert last_path.is_file()

    # Privacy guarantee: zero personal data from resume ever left the machine!
    joined_net = '\n'.join(sent_payloads)
    assert 'Danial' not in joined_net
    assert 'private-secret@example.com' not in joined_net
    assert '+7-701-000-0000' not in joined_net

    # Skills were saved to config.toml
    saved_cfg = load_config(cfg_path)
    assert 'Python' in saved_cfg.skills and 'PostgreSQL' in saved_cfg.skills

    # 2. Markdown output
    client_md = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main_mod.main(['scan', str(resume), '--md'], client=client_md) == 0
    md = capsys.readouterr().out
    assert 'my_cv.md' in md
    assert 'Data Scientist' in md
    assert 'Junior Data Scientist' in md

    # 3. Russian Rich terminal output
    client_ru = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0)
    assert main_mod.main(['--lang', 'ru', '--no-color', 'scan', str(resume)], client=client_ru) == 0
    ru_out = capsys.readouterr().out
    assert 'my_cv.md' in ru_out
    assert '18' in ru_out
    assert 'PyTorch' in ru_out
