"""Every command shown in the README and in the command reference is one the CLI accepts."""
import re
import shlex
from pathlib import Path

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.config import UserConfig
from careerflow_cli.main import build_parser, main

ROOT = Path(__file__).parents[1]
LIVE = {'mcp', 'login', 'init', 'update'}  # change the computer or wait for a person


def commands(path: str) -> list[list[str]]:
    blocks = re.findall(r'```bash\n(.*?)```', (ROOT / path).read_text(encoding='utf-8'), re.DOTALL)
    lines = [line for block in blocks for line in block.replace('\\\n', ' ').splitlines()]
    found = [shlex.split(line, comments=True)[1:] for line in lines if line.startswith('careerflow ')]
    # The reference also shows the shape of a command: [--json], <name>, a|b.
    return [argv for argv in found if argv and not any(re.search(r'[\[\]<>|]|\.\.\.', part) for part in argv)]


@pytest.mark.parametrize('path', ['README.md', 'docs/COMMANDS.md'])
def test_documented_commands_parse(path: str) -> None:
    found = commands(path)
    assert len(found) > 10
    for argv in found:
        try:
            build_parser().parse_args(argv)
        except SystemExit as error:
            assert error.code == 0, f'careerflow {shlex.join(argv)}'


def test_readme_commands_are_not_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setenv('APPDATA', str(tmp_path))
    monkeypatch.setenv('CAREERFLOW_NO_UPDATE_CHECK', '1')
    monkeypatch.setattr('careerflow_cli.main.load_config', lambda: UserConfig(skills=['python']))
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'cv.pdf').write_bytes(b'%PDF')  # the resume of the examples
    for argv in commands('README.md'):
        if argv[0] in LIVE or '--watch' in argv:
            continue
        argv = [part for part in argv if part != '--open']
        # The answers are empty, so a command may find nothing (1); 2 is a refusal of what was asked.
        client = CareerFlowClient(token='tok', retries=0, transport=httpx.MockTransport(lambda request: httpx.Response(503)))
        assert main(argv, client=client) != 2, f'careerflow {shlex.join(argv)}: {capsys.readouterr().out}'
