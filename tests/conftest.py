"""Shared pytest fixtures isolating tests from the developer's local personal vacancy feeds."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_local_vacancy_feeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('CAREERFLOW_LOCAL_VACANCIES', '__disabled_in_tests__')
