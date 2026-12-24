"""Reports and tables speak the chosen language: every phrase has a translation, and none is left behind in English."""
import ast
import re
from pathlib import Path

import httpx
import pytest
from test_analytics_history import _mock_client
from test_report import _mock_handler
from test_trends import _trend_handler
from test_whatif import _whatif_handler

import careerflow_cli
from careerflow_cli import main as main_mod
from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.phrases import PHRASES, phrases

SOURCES = Path(careerflow_cli.__file__).parent


def _used() -> set[str]:
    found: set[str] = set()
    for path in SOURCES.glob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            match node:
                case ast.Call(func=ast.Name(id='say'), args=[ast.Constant(value=str(text)), *_]):
                    found.add(text)
    return found


def test_every_phrase_is_translated_with_the_same_values() -> None:
    assert _used() - set(PHRASES) == set()
    for text, translations in PHRASES.items():
        fields = set(re.findall(r'{\w+}', text))
        for shown in translations:
            assert set(re.findall(r'{\w+}', shown)) == fields, text
    assert phrases('en')('{n}d', n=30) == '30d'


@pytest.mark.parametrize('lang', ['ru', 'kk'])
@pytest.mark.parametrize(
    'argv, handler',
    [
        (['salary-trend', 'ds', '--md'], None),
        (['breakdown', 'work_format', '--md'], None),
        (['velocity', '--md'], None),
        (['companies', '--weekly', '--md'], None),
        (['trend', 'de', '--days', '90', '--md'], _trend_handler),
        (['rising', 'de', '--days', '90', '--md'], _trend_handler),
        (['rising', 'de', '--days', '90'], _trend_handler),
        (['whatif', 'pytorch', '--skills', 'python', '--md'], _whatif_handler),
        (['whatif', 'pytorch', '--skills', 'python'], _whatif_handler),
        (['report', '--md'], _mock_handler),
        (['report', '--html'], _mock_handler),
        (['report', 'ds', 'ml', '--md'], _mock_handler),
        (['report', 'ds', '--country', 'kz,ru', '--md'], _mock_handler),
    ],
)
def test_no_english_heading_is_left(
    argv: list[str], handler: object, lang: str, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], tmp_path: Path,
) -> None:
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setenv('COLUMNS', '200')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(lang='en'))
    monkeypatch.setattr('careerflow_cli.main.get_token', lambda _url=None: None)
    monkeypatch.setattr('careerflow_cli.vacancies_store.last_vacancies_path', lambda: tmp_path / 'last.json')
    client = CareerFlowClient(transport=httpx.MockTransport(handler), retries=0) if handler else _mock_client()
    output = tmp_path / 'report.html'
    if '--html' in argv:
        argv = [*argv, '-o', str(output)]
    assert main_mod.main(['--lang', lang, *argv], client=client) == 0
    out = capsys.readouterr().out
    if '--html' in argv:
        out = output.read_text(encoding='utf-8')
    # Only headings long enough not to be part of a name ("Data", "New York").
    left = [text for text in PHRASES if len(text) > 7 and '{' not in text and re.search(rf'\b{re.escape(text)}\b', out)]
    assert left == []
    assert re.search('[а-яә]', out)
