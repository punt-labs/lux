"""What ``lux terminal restart`` does and says when a hand-over cannot happen."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(sys.platform != "linux", reason="the rig stands in for systemd"),
]

# The running daemon gives a candidate 2 s rather than 20.
_SHORT_LIMIT = """
from punt_lux.pty.rehearsal import Rehearsal
Rehearsal.TIMEOUT_S = 2.0
"""

_KEPT_OLD = "The terminal daemon kept its old code: "
_STILL_RUNNING = ". Your programs are still running.\n"

# What argparse says of a build that has no ``--rehearse``.
_TOO_OLD = """import sys
print('error: unrecognized arguments: --rehearse 0', file=sys.stderr)
raise SystemExit(2)
"""

# candidate script body -> the reason the command prints
_BROKEN = {
    "does-not-import": ("import punt_lux.pty.no_such_module", "does not start"),
    "syntax-error": ("def (", "does not start"),
    "exits-non-zero": ("raise SystemExit(3)", "does not start"),
    "too-old": (_TOO_OLD, "is too old to take over"),
    "hangs": ("import time; time.sleep(60)", "did not answer within 2 s"),
}


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    with handover_rig() as running:
        yield running


def _two_shells(rig: HandoverRig) -> list[object]:
    rig.new("Build")
    rig.new("Test")
    return [item["pid"] for item in rig.listed()]


def _show(said: subprocess.CompletedProcess[str]) -> str:
    print(said.stdout + said.stderr)  # the text a person reads, kept in the log
    return said.stdout + said.stderr


def _refused(rig: HandoverRig, pids: list[object]) -> str:
    """Restart, check nothing was lost, and return the reason printed."""
    said = rig.command("restart")
    printed = _show(said)
    assert said.returncode == 1, printed
    assert [item["pid"] for item in rig.listed()] == pids
    assert printed.startswith(_KEPT_OLD), printed
    assert printed.endswith(_STILL_RUNNING), printed
    return printed.removeprefix(_KEPT_OLD).removesuffix(_STILL_RUNNING)


@pytest.fixture
def impatient() -> Iterator[HandoverRig]:
    with handover_rig(prelude=_SHORT_LIMIT) as running:
        yield running


@pytest.mark.parametrize("name", sorted(_BROKEN.keys() - {"hangs"}))
def test_a_broken_candidate_changes_nothing(rig: HandoverRig, name: str) -> None:
    body, reason = _BROKEN[name]
    pids = _two_shells(rig)
    rig.build.write_text(f"#!{sys.executable}\n{body}\n")

    assert _refused(rig, pids) == f"the new build {reason}"


def test_a_candidate_that_hangs_is_given_up_on(impatient: HandoverRig) -> None:
    body, reason = _BROKEN["hangs"]
    pids = _two_shells(impatient)
    impatient.build.write_text(f"#!{sys.executable}\n{body}\n")

    assert _refused(impatient, pids) == f"the new build {reason}"


def test_a_newer_record_format_is_refused(rig: HandoverRig) -> None:
    pids = _two_shells(rig)
    rig.replace_build(
        "from punt_lux.pty.handover_record import HandoverRecord\n"
        "HandoverRecord.FORMAT = 0"
    )

    assert _refused(rig, pids) == "it cannot read hand-over format 1"


def test_another_terminal_engine_names_how_to_take_it(rig: HandoverRig) -> None:
    pids = _two_shells(rig)
    rig.replace_build(
        "from punt_lux.pty import handover_record\n"
        "handover_record.snapshot_version = lambda: 'ghostty-next'"
    )

    printed = _refused(rig, pids)

    assert "another terminal engine" in printed
    assert printed.endswith("run 'lux terminal restart --end-programs'")


def test_a_build_that_cannot_be_executed_changes_nothing(rig: HandoverRig) -> None:
    pids = _two_shells(rig)
    rig.replace_build(
        "import os, sys\nif '--rehearse' in sys.argv: os.unlink(sys.argv[0])"
    )

    printed = _refused(rig, pids)

    assert printed == "the new build would not start (No such file or directory)"


_DISK_FILLS_AT_ADOPTION = """
import sys
from punt_lux.service import handover_files
if "--adopt" in sys.argv:
    real = handover_files._PrivateJson.replace

    def full(path, fields):
        if fields.get("result") == "kept":
            raise OSError(28, "No space left on device")
        real(path, fields)

    handover_files._PrivateJson.replace = staticmethod(full)
"""


def test_a_result_that_cannot_be_written_after_exec_is_said_at_once(
    rig: HandoverRig,
) -> None:
    pids = _two_shells(rig)
    rig.replace_build(_DISK_FILLS_AT_ADOPTION)
    started = time.monotonic()

    said = rig.command("restart")

    assert time.monotonic() - started < 15
    assert said.returncode == 1
    assert _show(said) == (
        "The terminal daemon could not write the result of the restart. Your "
        "programs are still running. See ~/.punt-labs/lux/logs/lux.log.\n"
    )
    assert [item["pid"] for item in rig.listed()] == pids


def test_end_programs_says_how_many_and_which(rig: HandoverRig) -> None:
    _two_shells(rig)

    said = rig.command("restart", "--end-programs")

    assert said.returncode == 0, _show(said)
    assert _show(said) == "Ended 2 terminals: Build, Test.\nluxd-pty restarted.\n"
    rig.wait_restarted()
    assert rig.listed() == []


def test_a_daemon_with_no_note_is_never_signalled(rig: HandoverRig) -> None:
    _two_shells(rig)
    old = rig.pid
    (rig.state / "pty-owner.json").unlink()

    said = rig.command("restart")

    assert said.returncode == 0, _show(said)
    assert _show(said) == "Ended 2 terminals: Build, Test.\nluxd-pty restarted.\n"
    assert "SIGUSR2" not in (rig.state / "logs" / "lux.log").read_text()
    assert len(rig.supervised_pids) == 2
    assert rig.supervised_pids[0] == old


def test_an_older_daemon_is_counted_without_its_help(rig: HandoverRig) -> None:
    """A daemon that writes no outcome, as the one installed today does not."""
    _two_shells(rig)
    (rig.state / "pty-owner.json").unlink()
    (rig.state / "pty-handover.json").mkdir()  # nothing can be written there

    said = rig.command("restart")

    assert said.returncode == 0, _show(said)
    assert _show(said) == "Ended 2 terminals.\nluxd-pty restarted.\n"


@pytest.mark.parametrize("arguments", [("--end-programs",), ()])
def test_ending_programs_is_refused_inside_a_lux_terminal(
    rig: HandoverRig, arguments: tuple[str, ...]
) -> None:
    pids = _two_shells(rig)
    if not arguments:  # the first upgrade: a restart that would end programs
        (rig.state / "pty-owner.json").unlink()

    said = rig.command("restart", *arguments, LUX_IN_TERMINAL="1")

    assert said.returncode == 1
    assert _show(said) == (
        "This would end the terminal you are typing in. Run it from a terminal "
        "outside Lux. Your programs are still running.\n"
    )
    assert [item["pid"] for item in rig.listed()] == pids


def test_a_hand_over_is_allowed_inside_a_lux_terminal(rig: HandoverRig) -> None:
    _two_shells(rig)

    said = rig.command("restart", LUX_IN_TERMINAL="1")

    assert (said.returncode, _show(said)) == (0, "Kept 2 terminals: Build, Test.\n")


def test_another_socket_in_the_environment_does_not_end_the_programs(
    rig: HandoverRig,
) -> None:
    pids = _two_shells(rig)
    elsewhere = str(rig.build.parent / "elsewhere.sock")

    said = rig.command("restart", LUX_PTY_SOCKET=elsewhere)

    assert (said.returncode, _show(said)) == (0, "Kept 2 terminals: Build, Test.\n")
    assert [item["pid"] for item in rig.listed()] == pids
    assert len(rig.supervised_pids) == 1


def test_an_active_service_that_does_not_answer_is_left_running(
    rig: HandoverRig,
) -> None:
    _two_shells(rig)
    rig.socket.unlink()

    said = rig.command("restart")

    assert said.returncode == 1
    assert _show(said) == (
        "The terminal service is running but its daemon does not answer, so a "
        "restart could end programs. Nothing was changed. "
        "'lux terminal restart --end-programs' restarts it anyway.\n"
    )
    assert rig.running
    assert len(rig.supervised_pids) == 1


def test_end_programs_restarts_a_daemon_that_does_not_answer(
    rig: HandoverRig,
) -> None:
    _two_shells(rig)
    rig.socket.unlink()

    said = rig.command("restart", "--end-programs")

    assert said.returncode == 0, _show(said)
    assert _show(said) == (
        "The daemon did not answer, so how many terminals ended is not known.\n"
        "luxd-pty restarted.\n"
    )
    assert len(rig.supervised_pids) == 2
    rig.wait_restarted()


def test_a_daemon_that_dies_mid_hand_over_is_noticed_at_once(
    rig: HandoverRig,
) -> None:
    _two_shells(rig)
    rig.replace_build("import os, sys\nif '--adopt' in sys.argv: os._exit(9)")
    started = time.monotonic()

    said = rig.command("restart")

    assert time.monotonic() - started < 15
    assert said.returncode == 1
    assert _show(said) == (
        "The terminal daemon stopped during the hand-over, so its programs ended "
        "(2 terminals: Build, Test). See ~/.punt-labs/lux/logs/lux.log.\n"
    )


def test_an_outcome_that_cannot_be_written_is_said_at_once(
    rig: HandoverRig,
) -> None:
    pids = _two_shells(rig)
    (rig.state / "pty-handover.json").mkdir()
    started = time.monotonic()

    said = rig.command("restart")

    assert time.monotonic() - started < 15
    assert said.returncode == 1
    printed = _show(said)
    assert printed.startswith("Nothing was changed: the result of a restart cannot")
    assert printed.endswith("(Is a directory). Your programs are still running.\n")
    assert [item["pid"] for item in rig.listed()] == pids


def test_the_daemon_has_one_thread_before_and_after_exec(rig: HandoverRig) -> None:
    rig.new("Build")
    tasks = Path(f"/proc/{rig.pid}/task")
    assert len(list(tasks.iterdir())) == 1

    assert rig.command("restart").returncode == 0

    assert len(list(tasks.iterdir())) == 1
