"""The rehearsal reads all that adoption reads, and refuses what it cannot."""

from __future__ import annotations

import json
import os
import signal
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

pytest.importorskip("pyghostty")

from punt_lux.wire.stream.launcher_changes import LauncherAddRequest
from tests.pty.handover_rig import HandoverRig, handover_rig

pytestmark = pytest.mark.integration

_LAUNCHERS = r"""
allow_runtime_launchers = true

[[launcher]]
name = "held"
command = '''echo last-words; exit 3'''
"""

# A candidate that notes, per run, every record key read through the reader.
_NOTE_KEYS = """
import atexit, json, sys
from punt_lux.pty.record_fields import RecordFields

read, value, child, children = (
    set(), RecordFields._value, RecordFields.child, RecordFields.children
)

def path(fields, key):
    return getattr(fields, "_path", "") + "/" + key

def noted(fields, key):
    read.add(path(fields, key))
    return value(fields, key)

def under(found, at):
    found._path = at
    return found

RecordFields._value = noted
RecordFields.child = lambda f, k: under(child(f, k), path(f, k))
RecordFields.children = lambda f, k: tuple(under(c, path(f, k)) for c in children(f, k))

def save():
    mode = next((m for m in ("--rehearse", "--adopt") if m in sys.argv), None)
    if mode:
        with open({directory!r} + "/keys" + mode, "w") as out:
            json.dump(sorted(read), out)

"""

_UNREADABLE_MASTER = """
from punt_lux.pty.record_fields import RecordFields

integer = RecordFields.integer

def refusing(fields, key):
    if key == "master":
        raise ValueError("this build cannot read a master")
    return integer(fields, key)

RecordFields.integer = refusing
"""

# The first screen restored does not restore; ``{when}`` says in which runs.
_UNRESTORABLE_SCREEN = """
import sys
from punt_lux.pty import session_screen
from punt_lux.terminal.ffi_snapshot import SnapshotError

restore, calls = session_screen.restore_tracked, []

def failing(data):
    calls.append(data)
    if len(calls) == 1 and {when}:
        raise SnapshotError("made to fail")
    return restore(data)

session_screen.restore_tracked = failing
"""


@pytest.fixture
def rig() -> Iterator[HandoverRig]:
    with handover_rig(_LAUNCHERS) as running:
        yield running


def _replace_build(rig: HandoverRig, patch: str) -> None:
    """Install a build that applies ``patch`` before it runs."""
    main = "PtyEntryPoint.main()\n"
    script = rig.build.read_text()
    rig.build.write_text(script.replace(main, f"{patch}\n{main}"))


def _wait(is_done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 20
    while not is_done():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def _settled(rig: HandoverRig) -> list[dict[str, object]]:
    """List the sessions once the one shell has finished printing its prompt.

    A shell on a busy machine prints its prompt in pieces with pauses between
    them, so only output that has stopped for a while is the whole prompt.
    """
    _wait(lambda: rig.listed()[0]["position"] != 0)
    before = rig.listed()
    quiet_since = time.monotonic()
    while time.monotonic() - quiet_since < 2:
        time.sleep(0.1)
        if (now := rig.listed()) != before:
            before, quiet_since = now, time.monotonic()
    return before


def test_a_build_that_cannot_read_a_process_is_refused(rig: HandoverRig) -> None:
    rig.new("Build")
    before = _settled(rig)
    _replace_build(rig, _UNREADABLE_MASTER)

    refused = rig.command("restart")

    assert refused.returncode == 1
    assert "cannot read a master" in refused.stderr
    assert not rig.handed_over
    assert rig.listed() == before


def test_the_rehearsal_reads_every_key_adoption_reads(rig: HandoverRig) -> None:
    rig.new("Build", token="once")
    held = rig.new(launcher="held")
    _wait(
        lambda: any(i["state"] == "held" for i in rig.listed() if i["session"] == held)
    )
    rig.ask(LauncherAddRequest(rig.request_id(), "added", "true"))
    directory = str(rig.build.parent)
    note = _NOTE_KEYS.replace("{directory!r}", repr(directory))
    script = rig.build.read_text().replace(
        "PtyEntryPoint.main()\n",
        note + "atexit.register(save)\nPtyEntryPoint.main()\n",
    )
    rig.build.write_text(script)

    assert rig.command("restart").returncode == 0
    rig.close()  # the adopting run writes its keys when it ends

    rehearsed, adopted = (
        set(json.loads((Path(directory) / f"keys{mode}").read_text()))
        for mode in ("--rehearse", "--adopt")
    )
    assert "/core/live/sessions/process/master" in adopted
    assert adopted - rehearsed == set()


def test_a_screen_that_will_not_restore_refuses(rig: HandoverRig) -> None:
    rig.new("Build")
    before = _settled(rig)
    _replace_build(rig, _UNRESTORABLE_SCREEN.replace("{when}", "True"))

    refused = rig.command("restart")

    assert refused.returncode == 1
    assert "made to fail" in refused.stderr
    assert rig.listed() == before


def test_a_screen_lost_at_adoption_keeps_its_program(rig: HandoverRig) -> None:
    lost = rig.new("Lost", cols=100, rows=30)
    kept = rig.new("Kept")
    rig.type(lost, "MARK=same; echo old-words\n")
    rig.wait_screen(lost, "old-words", rows=30)
    rig.type(kept, "echo other-words\n")
    rig.wait_screen(kept, "other-words")
    before = rig.listed()
    _replace_build(rig, _UNRESTORABLE_SCREEN.replace("{when}", "'--adopt' in sys.argv"))

    assert rig.command("restart").returncode == 0

    after = rig.listed()
    assert [(i["session"], i["pid"]) for i in after] == [
        (i["session"], i["pid"]) for i in before
    ]
    # The line costs no output position.
    assert after[0]["position"] == before[0]["position"]
    assert rig.screen(lost, rows=30) == ["[the screen could not be restored]"]
    assert "other-words" in rig.screen(kept)
    rig.type(lost, "echo still-$MARK\n")
    rig.wait_screen(lost, "still-same")


def test_a_stop_during_a_rehearsal_is_prompt_and_ends_the_candidate() -> None:
    with handover_rig() as rig:
        rig.build.write_text(f"#!{sys.executable}\nimport time; time.sleep(60)\n")
        rig.hand_over_signal()
        _wait(lambda: rig.candidates() != [])
        (candidate,) = rig.candidates()
        started = time.monotonic()

        os.kill(rig.pid, signal.SIGTERM)

        assert rig.exit_status() == 0
        assert time.monotonic() - started < 5  # the rehearsal itself has 20 s
        with pytest.raises(ProcessLookupError):
            os.kill(candidate, 0)
