"""Validation tests for the bundled Agent Skill (`skills/careerflow/SKILL.md`)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = ROOT / 'skills' / 'careerflow'
SKILL_MD = SKILL_DIR / 'SKILL.md'
MCP_SERVER_PY = ROOT / 'src' / 'careerflow_cli' / 'mcp_server.py'
MCP_READONLY_PY = ROOT / 'src' / 'careerflow_cli' / 'mcp_readonly.py'


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = re.match(r'^---\r?\n(.*?)\r?\n---\r?\n(.*)$', text, flags=re.DOTALL)
    assert match is not None, 'SKILL.md must start with YAML frontmatter delimited by ---'
    header, body = match.group(1), match.group(2)
    meta: dict[str, str] = {}
    for line in header.splitlines():
        if not line.strip():
            continue
        assert ':' in line, f'Invalid frontmatter line: {line!r}'
        key, val = line.split(':', 1)
        meta[key.strip()] = val.strip()
    return meta, body


def test_skill_frontmatter_and_structure() -> None:
    assert SKILL_MD.is_file(), f'Missing {SKILL_MD}'
    content = SKILL_MD.read_text(encoding='utf-8')
    meta, body = _parse_frontmatter(content)

    assert meta.get('name') == 'careerflow'
    desc = meta.get('description', '')
    assert len(desc) >= 40
    assert 'Kazakhstan' in desc
    assert 'MCP' in desc or 'CLI' in desc
    assert len(body.strip()) >= 200


def test_skill_relative_links_resolve() -> None:
    content = SKILL_MD.read_text(encoding='utf-8')
    links = re.findall(r'\[[^\]]+\]\(([^)]+)\)', content)
    relative_links = [link for link in links if not link.startswith(('http://', 'https://', '#'))]
    assert relative_links, 'Expected at least one disclosed reference file link'
    for rel in relative_links:
        target = (SKILL_DIR / rel).resolve()
        assert target.is_file(), f'Broken skill reference link: {rel} -> {target}'


def test_skill_documents_every_mcp_tool() -> None:
    sources = MCP_SERVER_PY.read_text(encoding='utf-8')
    if MCP_READONLY_PY.is_file():
        sources += '\n' + MCP_READONLY_PY.read_text(encoding='utf-8')
    tool_names = re.findall(r"@server\.tool\(\s*name='([a-z0-9_]+)'", sources)
    assert len(tool_names) >= 6
    skill_text = SKILL_MD.read_text(encoding='utf-8')
    for tool_name in tool_names:
        assert f'`{tool_name}`' in skill_text, f'MCP tool `{tool_name}` missing from skills/careerflow/SKILL.md'


def test_skill_front_matter_is_valid_yaml_for_installers() -> None:
    """`npx skills add` skips a skill whose front matter does not parse: an unquoted value must not contain ': '."""
    lines = (Path(__file__).resolve().parent.parent / 'skills' / 'careerflow' / 'SKILL.md').read_text(encoding='utf-8').splitlines()
    assert lines[0] == '---'
    for line in lines[1:lines.index('---', 1)]:
        key, _, value = line.partition(': ')
        assert key and value
        assert (value.startswith('"') and value.endswith('"') and '"' not in value[1:-1]) or ': ' not in value
