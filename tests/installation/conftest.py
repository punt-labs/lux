"""The machine every installer test starts from: offline, with only Claude Code."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.installation.machine import Machine


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Machine:
    built = Machine(tmp_path, monkeypatch)
    built.offline(monkeypatch)
    return built
