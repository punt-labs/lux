"""What stays true of a daemon around a hand-over, on the real daemon."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(sys.platform != "linux", reason="reads /proc"),
]

# Note this process and wait to be released, in the runs that take {option}.
_HELD = """
import os, pathlib, sys, time
if {option!r} in sys.argv:
    pathlib.Path({marker!r}).write_text(str(os.getpid()))
    while not pathlib.Path({release!r}).exists():
        time.sleep(0.005)
"""

_STUCK = r"""
[[launcher]]
name = "stuck"
command = '''printf '\\033]0;'; head -c 70000 /dev/zero | tr '\\0' a; sleep 60'''
"""

# A menu helper that only sleeps: a real one would look for a Hub.
_STAND_IN_HELPER = """
import os
from punt_lux.pty.child import ChildLifetime
from punt_lux.pty.menu_process import MenuProcess

def spawn(menu):
    menu._retry_at = 0
    menu._child = ChildLifetime(os.posix_spawn("/bin/sleep", ["sleep", "3001"], {}))

MenuProcess._spawn = spawn
"""

# Keep a copy of every record an adopting daemon is given.
_COPY_RECORDS = """
import os, pathlib, sys
if "--adopt" in sys.argv:
    given = os.pread(int(sys.argv[-1]), 1 << 24, 0)
    home = pathlib.Path({directory!r})
    number = len(list(home.glob("record-*")))
    (home / f"record-{{number}}").write_bytes(given)
"""


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    with handover_rig(_STUCK) as running:
        yield running


def _wait(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 20
    while not is_done():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def _alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except FileNotFoundError:
        return False
    return state != "Z"


def _settle(rig: HandoverRig) -> None:
    """Wait until no program is still writing."""
    seen: list[list[object]] = []

    def is_quiet() -> bool:
        seen.append([item["position"] for item in rig.listed()])
        time.sleep(0.3)
        return len(seen) > 1 and seen[-1] == seen[-2] and 0 not in seen[-1]

    _wait(is_quiet)


def _hold(rig: HandoverRig, option: str) -> tuple[Path, Path]:
    marker, release = rig.build.with_name("held"), rig.build.with_name("go")
    rig.replace_build(
        _HELD.format(option=option, marker=str(marker), release=str(release))
    )
    return marker, release


def _restarted(rig: HandoverRig) -> None:
    said = rig.command("restart")
    assert said.returncode == 0, said.stderr


def _assert_ended(rig: HandoverRig) -> None:
    assert rig.exit_status() == 0
    assert not rig.socket.exists()


def test_sigterm_ends_a_daemon_that_is_rehearsing(rig: HandoverRig) -> None:
    rig.new("Build")
    marker, _ = _hold(rig, "--rehearse")
    rig.hand_over_signal()
    _wait(lambda: marker.exists() and marker.read_text() != "")
    candidate = int(marker.read_text())

    os.kill(rig.pid, signal.SIGTERM)

    _assert_ended(rig)
    _wait(lambda: not _alive(candidate))  # no candidate is left behind


def test_sigterm_ends_a_daemon_waiting_to_cut_a_screen(rig: HandoverRig) -> None:
    session = rig.new(launcher="stuck")
    _wait(lambda: int(str(rig.listed()[0]["position"])) >= 70000)
    assert session
    rig.hand_over_signal()
    time.sleep(1.0)  # inside the 5 s it reads on for
    assert "refused" not in (rig.state / "logs" / "lux.log").read_text()

    os.kill(rig.pid, signal.SIGTERM)

    _assert_ended(rig)


# A stop that lands after the rehearsal, while the record is being captured.
_STOP_AT_CAPTURE = """
import os
from punt_lux.pty.server import PtyServer

end_finished = PtyServer.end_finished

def stopped(server):
    os.kill(os.getpid(), {number})
    end_finished(server)

PtyServer.end_finished = stopped
"""


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_stop_during_capture_wins(number: signal.Signals) -> None:
    with handover_rig(prelude=_STOP_AT_CAPTURE.format(number=int(number))) as rig:
        rig.new("Build")
        _settle(rig)
        started = time.monotonic()

        said = rig.command("restart")

        assert time.monotonic() - started < 15
        assert said.returncode == 1
        assert said.stderr.endswith(
            "The terminal daemon stopped during the hand-over, so its programs "
            "ended (1 terminal: Build). See ~/.punt-labs/lux/logs/lux.log.\n"
        ), said.stderr
        _assert_ended(rig)
        assert "Handing" not in (rig.state / "logs" / "lux.log").read_text()


def test_sigterm_sent_during_adoption_ends_the_daemon(rig: HandoverRig) -> None:
    rig.new("Build")
    _settle(rig)
    marker, release = _hold(rig, "--adopt")
    rig.hand_over_signal()
    _wait(marker.exists)

    os.kill(rig.pid, signal.SIGTERM)  # blocked: it arrives once adopted
    time.sleep(0.3)
    assert rig.running
    release.touch()

    _assert_ended(rig)


def test_no_second_daemon_starts_while_rehearsing(rig: HandoverRig) -> None:
    rig.new("Build")
    _settle(rig)
    marker, release = _hold(rig, "--rehearse")
    rig.hand_over_signal()
    _wait(marker.exists)

    second = rig.second_daemon()
    release.touch()

    assert second.returncode != 0
    assert "already claimed" in second.stderr
    _wait(lambda: "--adopt" in rig.arguments())
    assert [item["label"] for item in rig.listed()] == ["Build"]


def test_no_second_daemon_starts_after_adoption(rig: HandoverRig) -> None:
    rig.new("Build")
    _settle(rig)
    _restarted(rig)

    second = rig.second_daemon()

    assert second.returncode != 0
    assert "already claimed" in second.stderr
    assert [item["label"] for item in rig.listed()] == ["Build"]


def test_two_hand_overs_carry_an_equal_record(rig: HandoverRig) -> None:
    directory = rig.build.parent
    rig.replace_build(_COPY_RECORDS.format(directory=str(directory)))
    rig.new("Build", token="once")
    rig.new("Test", cols=100, rows=30)
    _settle(rig)
    pids = [item["pid"] for item in rig.listed()]

    _restarted(rig)
    _restarted(rig)

    first, second = (
        json.loads((directory / f"record-{number}").read_bytes()) for number in (0, 1)
    )
    assert first == second
    assert [item["pid"] for item in rig.listed()] == pids


def test_the_daemon_is_found_by_name_after_a_hand_over(rig: HandoverRig) -> None:
    _restarted(rig)

    pgrep = shutil.which("pgrep")
    assert pgrep is not None

    found = subprocess.run(
        [pgrep, "-x", "luxd-pty"], capture_output=True, text=True, check=False
    )

    assert str(rig.pid) in found.stdout.split()


def test_a_refused_hand_over_leaves_the_same_menu_helper() -> None:
    with handover_rig(prelude=_STAND_IN_HELPER, menu=True) as rig:

        def helpers() -> list[str]:
            listed = subprocess.run(
                ["/bin/ps", "-o", "pid=,args=", "--ppid", str(rig.pid)],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.splitlines()
            return [line.split()[0] for line in listed if line.endswith("sleep 3001")]

        _wait(lambda: len(helpers()) == 1)
        before = helpers()
        rig.build.write_text(f"#!{sys.executable}\nraise SystemExit(3)\n")

        assert rig.command("restart").returncode == 1

        assert helpers() == before


def test_a_new_program_holds_no_other_master(rig: HandoverRig) -> None:
    rig.new("Build")
    rig.new("Test")
    _settle(rig)
    _restarted(rig)

    session = rig.new("After")
    _settle(rig)  # a starting shell opens and closes files of its own

    pid = next(item["pid"] for item in rig.listed() if item["session"] == session)
    held: list[str] = []
    for entry in Path(f"/proc/{pid}/fd").iterdir():
        with contextlib.suppress(FileNotFoundError):  # closed since it was listed
            held.append(str(entry.readlink()))
    assert held
    assert not [target for target in held if "ptmx" in target]
