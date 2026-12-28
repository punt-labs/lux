"""luxd-pty and its helper show short names, and stay safe to fork."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator

import pytest

pytest.importorskip("pyghostty")

from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.service.running_daemon import RunningDaemon
from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = pytest.mark.integration


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    with handover_rig(menu=True) as running:
        yield running


def _wait(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 20
    while not is_done():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def _shown(pid: int) -> str:
    shown = subprocess.run(
        ["/bin/ps", "-ww", "-o", "args=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    )
    return shown.stdout.strip()


def _threads(pid: int) -> int:
    option = ["-M", "-p"] if sys.platform == "darwin" else ["-L", "-p"]
    listed = subprocess.run(
        ["/bin/ps", *option, str(pid)], capture_output=True, text=True, check=True
    )
    return len(listed.stdout.splitlines()) - 1


def _found(name: str) -> list[str]:
    pgrep = shutil.which("pgrep")
    assert pgrep is not None
    return subprocess.run(
        [pgrep, "-x", name], capture_output=True, text=True, check=False
    ).stdout.split()


def test_the_daemon_and_its_helper_show_short_names(rig: HandoverRig) -> None:
    _wait(lambda: "luxd-pty-menu" in map(_shown, rig.candidates()))

    assert _shown(rig.pid) == "luxd-pty"
    assert str(rig.pid) in _found("luxd-pty")


def test_naming_the_daemon_starts_no_thread(rig: HandoverRig) -> None:
    assert _shown(rig.pid) == "luxd-pty"

    assert _threads(rig.pid) == 1


def test_the_name_stays_after_a_hand_over(rig: HandoverRig) -> None:
    session = rig.new("Build")
    (before,) = rig.listed()

    rig.hand_over_signal()

    _wait(lambda: rig.handed_over)
    _wait(lambda: _shown(rig.pid) == "luxd-pty")
    (after,) = rig.listed()
    assert (after["session"], after["pid"]) == (session, before["pid"])


def test_a_restart_counts_the_programs_but_not_the_helper(rig: HandoverRig) -> None:
    _wait(lambda: "luxd-pty-menu" in map(_shown, rig.candidates()))
    rig.new("Build")

    assert SocketOwner(rig.socket).pid() == rig.pid != os.getpid()
    assert RunningDaemon(rig.socket).program_count() == 1
