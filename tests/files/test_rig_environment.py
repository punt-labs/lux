"""A rig's child processes get only the variables they need."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from tests.files.rig import FilesRig

if TYPE_CHECKING:
    import pytest


def test_the_daemon_does_not_inherit_the_developers_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LUX_TEST_CANARY", "not-for-children")
    seen: list[dict[str, str]] = []

    def record(*_: object, env: dict[str, str], **__: object) -> None:
        seen.append(env)

    with tempfile.TemporaryDirectory(prefix="lxf-", dir="/tmp") as home:
        rig = FilesRig(Path(home))  # runs git, so patch only afterwards
        monkeypatch.setattr(subprocess, "Popen", record)
        rig.start()

    assert "LUX_TEST_CANARY" not in seen[0]
    assert seen[0]["HOME"] == home
