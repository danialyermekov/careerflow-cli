"""Bring Formula/careerflow.rb to a version that is already on PyPI:

    uv run --locked --no-dev python packaging/homebrew/update_formula.py 0.5.4

The packages and their hashes come from uv.lock, so Homebrew installs what the tests ran with. Run it on the tag of that version.
"""
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
FORMULA = Path(__file__).with_name('Formula') / 'careerflow.rb'
# The formula runs on this Python, on macOS; packages for other systems are left out.
PYTHON, PLATFORM = '3.13', 'aarch64-apple-darwin'


def installed() -> set[str]:
    """Names of the packages the CLI needs there."""
    locked = subprocess.run(['uv', 'export', '--locked', '--no-dev', '--no-emit-project', '--no-hashes', '--no-annotate', '--no-header'],
                            cwd=ROOT, check=True, capture_output=True, text=True).stdout
    resolved = subprocess.run(['uv', 'pip', 'compile', '-', '--no-deps', '--no-annotate', '--no-header', '--python-version', PYTHON,
                               '--python-platform', PLATFORM], input=locked, cwd=ROOT, check=True, capture_output=True, text=True).stdout
    return {line.split('==')[0] for line in resolved.splitlines() if '==' in line}


def resources(names: set[str]) -> str:
    packages = {package['name']: package for package in tomllib.loads((ROOT / 'uv.lock').read_text(encoding='utf-8'))['package']}
    blocks = []
    for name in sorted(names):
        source = packages[name]['sdist']
        digest = source['hash'].removeprefix('sha256:')
        blocks.append(f'  resource "{name}" do\n    url "{source["url"]}"\n    sha256 "{digest}"\n  end\n\n')
    return ''.join(blocks)


def main(version: str) -> None:
    release = httpx.get(f'https://pypi.org/pypi/careerflow-cli/{version}/json').raise_for_status().json()
    source = next(file for file in release['urls'] if file['packagetype'] == 'sdist')
    text = FORMULA.read_text(encoding='utf-8')
    text = re.sub(r'(?m)^  url ".*"$', f'  url "{source["url"]}"', text, count=1)
    text = re.sub(r'(?m)^  sha256 ".*"$', f'  sha256 "{source["digests"]["sha256"]}"', text, count=1)
    start, end = text.index('  resource "'), text.index('  def install')
    FORMULA.write_text(text[:start] + resources(installed()) + text[end:], encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1])
