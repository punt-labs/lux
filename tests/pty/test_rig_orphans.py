"""A killed test run leaves no daemon, shell or helper of its rig behind."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from tests.pty.restart_rig import (
    WATCHDOG_ENVIRONMENT,
    ProcessGuard,
    _is_alive,
    wait_until,
)

pytestmark = pytest.mark.integration

_REPO = Path(__file__).resolve().parents[2]


def _alive(pids: list[int]) -> list[int]:
    return [pid for pid in pids if _is_alive(pid)]


@pytest.mark.parametrize(
    "watchdog",
    [
        pytest.param(
            False,
            id="kernel",
            marks=pytest.mark.skipif(
                sys.platform != "linux", reason="the kernel request is Linux's"
            ),
        ),
        pytest.param(True, id="watchdog"),
    ],
)
def test_killing_the_run_ends_every_process_its_rig_started(watchdog: bool) -> None:
    environment = {**os.environ, WATCHDOG_ENVIRONMENT: "1"} if watchdog else None
    run = subprocess.run(
        [sys.executable, "-m", "tests.pty.orphan_rig_runner"],
        capture_output=True,
        text=True,
        cwd=_REPO,
        check=False,
        timeout=90,
        env=environment,
    )
    report = json.loads(run.stdout.splitlines()[-1])
    pids: list[int] = report["pids"]
    try:
        assert len(pids) >= 3, f"expected daemon, shell and helper, got {pids}"
        wait_until(lambda: not _alive(pids), 15.0)
        survivors = _alive(pids)
    finally:
        guard = ProcessGuard()
        for pid in pids:
            if _is_alive(pid):
                guard.kill_process(pid)
        shutil.rmtree(report["home"], ignore_errors=True)
    assert not survivors, f"the killed run left {survivors} running"
