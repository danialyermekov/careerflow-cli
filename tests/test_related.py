"""The professions close to one by the skills their vacancies ask for."""
import json

import httpx
import pytest

from careerflow_cli.api import CareerFlowClient
from careerflow_cli.main import main
from careerflow_cli.mcp_extras import tool_role_brief
from careerflow_cli.related import related_professions

ROWS = [('IT Support Specialist', 60, ['linux', 'windows', 'networking', 'sql']), ('System Administrator', 90, ['linux', 'networking', 'windows', 'vmware']),
        ('Security Engineer', 40, ['siem', 'linux', 'networking', 'windows']), ('UI/UX Designer', 20, ['figma', 'linux']),
        ('Backend Developer', 80, ['sql', 'git', 'docker'])]
OVERVIEW = {'items': [{'profession': name, 'open': count, 'skills': skills} for name, count, skills in ROWS],
            'languages': [{'profession': 'Java Developer', 'open': 30, 'skills': ['java', 'sql', 'git', 'docker']}]}


def _client(status: int = 200) -> CareerFlowClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/market/professions':
            return httpx.Response(status, json=OVERVIEW if status == 200 else {'detail': 'Not Found'})
        return httpx.Response(200, json={'updated': '2026-12-24', 'snapshot': {'open': 60, 'country': 50, 'remote': 10}, 'series': [], 'skills': [],
                                         'professions': [], 'groups': [], 'with_salary': 0, 'total': 0, 'items': []})

    return CareerFlowClient('https://careerflow.live', retries=0, transport=httpx.MockTransport(handler))


def test_the_closest_come_first() -> None:
    found = related_professions(OVERVIEW, 'IT Support Specialist')
    assert [(row['profession'], row['to_learn']) for row in found] == [('System Administrator', ['vmware']), ('Security Engineer', ['siem'])]
    assert related_professions(OVERVIEW, 'UI/UX Designer') == [] == related_professions({}, 'Data Analyst')
    assert related_professions(OVERVIEW, 'Java Developer') == []  # a part of Backend Developer already


def test_profession_names_them(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['--lang', 'ru', 'profession', 'support'], client=_client()) == 0
    out = ' '.join(capsys.readouterr().out.split())
    assert 'Куда ещё подойдут эти навыки' in out and 'Системный администратор · 90 Общие: Linux, Networking, Windows Доучить: VMware' in out

    assert main(['profession', 'support', '--json'], client=_client(status=404)) == 0  # an older server
    assert json.loads(capsys.readouterr().out)['related'] == []


async def test_the_assistant_gets_them_too() -> None:
    async with _client() as client:
        brief = await tool_role_brief(client, profession='support')
    assert brief['related_professions'][0] == {'profession': 'System Administrator', 'open': 90, 'shared': ['Linux', 'Networking', 'Windows'], 'to_learn': ['VMware']}
