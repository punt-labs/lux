"""``lux terminal status`` against a real daemon in a private home."""

from __future__ import annotations

import os
import signal
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from tests.pty.handover_rig import handover_rig

pytestmark = pytest.mark.integration


def test_status_counts_the_terminals_and_admits_it_cannot_see_the_hub() -> None:
    with handover_rig() as rig:
        rig.new()
        rig.new()

        status = rig.command("status")

        assert status.returncode == 0, status.stderr
        assert status.stdout.startswith(
            "luxd-pty running: 2 terminals; how many have a frame in Lux is not known ("
        )
        assert len(rig.listed()) == 2


def test_status_of_a_daemon_that_does_not_answer_says_so() -> None:
    with handover_rig() as rig:
        os.kill(rig.pid, signal.SIGSTOP)
        try:
            status = rig.command("status")
        finally:
            os.kill(rig.pid, signal.SIGCONT)

        assert status.returncode == 0, status.stderr
        assert status.stdout == (
            "luxd-pty running: its daemon does not answer, so how many terminals "
            "it holds is not known (luxd-pty did not answer the hello)\n"
        )


def test_status_of_an_install_without_the_terminal_engine_says_so(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyghostty.py").write_text("raise ImportError('no engine here')\n")
    with handover_rig() as rig:
        path = f"{tmp_path}{os.pathsep}{Path(__file__).parents[2]}"

        status = rig.command("status", PYTHONPATH=path)

        assert status.returncode == 0, status.stderr
        assert status.stdout == (
            "luxd-pty running: how many terminals it holds is not known "
            "(this install cannot read them: ImportError: no engine here)\n"
        )
