"""What restart and uninstall say when they end programs, or cannot."""

from __future__ import annotations

import sys
from collections.abc import Iterator

import pytest

pytest.importorskip("pyghostty")

from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(sys.platform != "linux", reason="the rig stands in for systemd"),
]

_LOG = "See ~/.punt-labs/lux/logs/lux.log."
_NOT_STARTED = f"The new terminal service did not answer within 30 s. {_LOG}\n"


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    with handover_rig() as running:
        yield running


def _two_shells(rig: HandoverRig) -> list[object]:
    rig.new("Build")
    rig.new("Test")
    return [item["pid"] for item in rig.listed()]


def _break_the_build(rig: HandoverRig) -> None:
    rig.build.write_text(f"#!{sys.executable}\nraise SystemExit(3)\n")


def test_a_replacement_that_never_answers_fails_the_restart(
    rig: HandoverRig,
) -> None:
    _two_shells(rig)
    _break_the_build(rig)

    said = rig.command("restart", "--end-programs")

    assert (said.returncode, said.stdout) == (1, ""), said.stdout + said.stderr
    assert said.stderr == f"Ended 2 terminals: Build, Test. {_NOT_STARTED}"


def test_it_fails_too_when_the_old_one_never_answered(rig: HandoverRig) -> None:
    _two_shells(rig)
    _break_the_build(rig)
    rig.socket.unlink()

    said = rig.command("restart", "--end-programs")

    assert (said.returncode, said.stdout) == (1, ""), said.stdout + said.stderr
    assert said.stderr == (
        "The old terminal service gave no answer, so how many terminals ended is "
        f"not known. {_NOT_STARTED}"
    )


@pytest.mark.parametrize("arguments", [("--end-programs",), ()])
def test_a_restart_that_cannot_reach_the_process_is_refused(
    rig: HandoverRig, arguments: tuple[str, ...]
) -> None:
    pids = _two_shells(rig)
    rig.disown()
    if not arguments:  # an older build, which cannot hand over
        (rig.state / "pty-owner.json").unlink()

    said = rig.command("restart", *arguments)

    assert (said.returncode, said.stdout) == (1, ""), said.stdout + said.stderr
    assert said.stderr == (
        "Nothing was changed. Your programs are still running. Stopping process "
        f"{rig.pid} ends them, and then this command can run. Your system did "
        "not start that process, so it cannot restart it.\n"
    )
    assert [item["pid"] for item in rig.listed()] == pids


def test_uninstall_says_how_many_and_which(rig: HandoverRig) -> None:
    _two_shells(rig)

    said = rig.command("uninstall")

    assert said.returncode == 0, said.stdout + said.stderr
    assert said.stdout == (
        f"Ended 2 terminals: Build, Test.\nluxd-pty uninstalled. Removed {rig.unit}.\n"
    )
    assert not rig.running


def test_uninstall_does_not_claim_an_end_it_did_not_cause(rig: HandoverRig) -> None:
    pids = _two_shells(rig)
    rig.disown()

    said = rig.command("uninstall")

    assert said.returncode == 0, said.stdout + said.stderr
    assert said.stdout == (
        f"luxd-pty uninstalled. Removed {rig.unit}.\n"
        f"Process {rig.pid} is still running your terminals. No terminal was "
        "ended. Your system did not start that process, so it did not stop it.\n"
    )
    assert [item["pid"] for item in rig.listed()] == pids


def test_uninstall_of_one_that_does_not_answer_says_the_count_is_unknown(
    rig: HandoverRig,
) -> None:
    _two_shells(rig)
    rig.socket.unlink()

    said = rig.command("uninstall")

    assert said.returncode == 0, said.stdout + said.stderr
    assert said.stdout == (
        "The terminal service gave no answer, so how many terminals ended is not "
        f"known.\nluxd-pty uninstalled. Removed {rig.unit}.\n"
    )
