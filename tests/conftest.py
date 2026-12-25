"""Shared pytest fixtures isolating tests from the developer's own settings, lists and local vacancy feeds."""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_the_developers_files(monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory) -> None:
    monkeypatch.setenv('CAREERFLOW_LOCAL_VACANCIES', '__disabled_in_tests__')
    own: Path = tmp_path_factory.mktemp('settings')
    for name in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'APPDATA', 'LOCALAPPDATA'):
        monkeypatch.setenv(name, str(own))
