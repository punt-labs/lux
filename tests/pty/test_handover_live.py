"""``lux terminal restart`` hands a running shell to new daemon code."""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest

pytest.importorskip("pyghostty")

from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = pytest.mark.integration


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    with handover_rig() as running:
        yield running


def test_restart_keeps_a_running_shell(rig: HandoverRig) -> None:
    session = rig.new("Build")
    rig.type(session, "MARK=kept; echo before-$MARK\n")
    before_screen = rig.wait_screen(session, "before-kept")
    (before,) = rig.listed()

    restarted = rig.command("restart")

    assert restarted.returncode == 0, restarted.stderr
    assert restarted.stdout.strip() == "Kept 1 terminal: Build."
    assert rig.running
    (after,) = rig.listed()
    assert (after["session"], after["label"], after["pid"]) == (
        session,
        "Build",
        before["pid"],
    )
    assert rig.screen(session)[: len(before_screen)] == before_screen
    # The same shell, not a new one: it still holds the variable.
    rig.type(session, "echo after-$MARK\n")
    rig.wait_screen(session, "after-kept")


def _block(rig: HandoverRig, *names: str) -> None:
    """Make each status file unwritable, as a full or read-only disk would.

    A directory in the file's place: Lux resets the state folder's permissions
    whenever a process starts, so those cannot stand in for a disk that fails.
    """
    for name in names:
        (rig.state / name).unlink(missing_ok=True)
        (rig.state / name / "full").mkdir(parents=True)


def _assert_still_serving(rig: HandoverRig, session: str, pid: object) -> None:
    time.sleep(0.5)  # long enough for a daemon that was going to stop
    assert rig.running
    (listed,) = rig.listed()
    assert (listed["session"], listed["pid"]) == (session, pid)
    rig.type(session, "echo still-$((1+1))\n")
    rig.wait_screen(session, "still-2")


def test_refusal_that_cannot_be_written_keeps_serving(rig: HandoverRig) -> None:
    session = rig.new("Build")
    (before,) = rig.listed()
    rig.build.write_text("#!/bin/sh\necho broken >&2\nexit 1\n")
    _block(rig, "pty-handover.json")

    rig.hand_over_signal()

    rig.wait_logged("Terminal hand-over refused")
    _assert_still_serving(rig, session, before["pid"])


def test_adoption_with_nowhere_to_write_keeps_serving(rig: HandoverRig) -> None:
    session = rig.new("Build")
    (before,) = rig.listed()
    _block(rig, "pty-handover.json", "pty-owner.json")

    rig.hand_over_signal()

    deadline = time.monotonic() + 20
    while "--adopt" not in rig.arguments():
        assert rig.running and time.monotonic() < deadline
        time.sleep(0.05)
    _assert_still_serving(rig, session, before["pid"])
