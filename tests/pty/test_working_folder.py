"""Which folder a relative path clicked in a terminal starts from."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

from punt_lux.pty.foreground_program import ForegroundProgram
from punt_lux.pty.holder import PtyHolder
from punt_lux.pty.relayed_request import RelayedRequest
from punt_lux.pty.working_folder import WorkingFolder
from punt_lux.wire.stream.control import ControlCodec, FolderRequest
from punt_lux.wire.stream.folder_reply import FolderReply

_NO_PROCESS = 2**22 + 1  # past the largest process id either system gives out


def _here() -> ForegroundProgram:
    return ForegroundProgram(os.getpid(), "python", is_raw=False)


def test_it_is_the_folder_of_the_program_in_front(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    found = WorkingFolder.of(_here(), _NO_PROCESS)
    assert found == FolderReply(str(tmp_path.resolve()))


def test_it_follows_a_program_that_changes_folder(tmp_path: Path) -> None:
    (tmp_path / "inner").mkdir()
    script = f"cd {tmp_path} && read line && cd inner && exec sleep 30"
    holder = PtyHolder(["/bin/sh", "-c", script])
    deadline = time.monotonic() + 10

    def settled(want: FolderReply) -> FolderReply:
        found = WorkingFolder.of(holder.foreground(), holder.pid)
        while found != want and time.monotonic() < deadline:
            time.sleep(0.02)
            found = WorkingFolder.of(holder.foreground(), holder.pid)
        return found

    before = FolderReply(str(tmp_path.resolve()))
    after = FolderReply(str((tmp_path / "inner").resolve()))
    try:
        first = settled(before)
        holder.write(b"\n")
        then = settled(after)
    finally:
        holder.close()
        while not holder.reap() and time.monotonic() < deadline + 10:
            time.sleep(0.02)
    assert (first, then) == (before, after)


@pytest.mark.skipif(
    sys.platform != "linux", reason="only Linux says so without looking at the disk"
)
def test_a_deleted_folder_is_said_to_be(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    assert WorkingFolder.of(_here(), _NO_PROCESS).problem == "deleted"


def test_the_folder_itself_is_never_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # On a dead network mount any look at the folder waits, and the daemon's one
    # thread serves every terminal.
    monkeypatch.chdir(tmp_path)

    def hang(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("looked at the folder")

    with monkeypatch.context() as patched:
        patched.setattr(os, "stat", hang)
        found = WorkingFolder.of(_here(), _NO_PROCESS)
    assert found == FolderReply(str(tmp_path.resolve()))


def test_tmux_in_front_has_no_folder_to_give() -> None:
    tmux = ForegroundProgram(os.getpid(), "tmux: client", is_raw=True)
    assert WorkingFolder.of(tmux, os.getpid()).problem == "tmux"


def test_a_leader_that_has_gone_leaves_the_shells_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    gone = ForegroundProgram(_NO_PROCESS, "cat", is_raw=False)
    found = WorkingFolder.of(gone, os.getpid())
    assert found == FolderReply(str(tmp_path.resolve()))


def test_no_process_left_means_the_terminal_has_ended() -> None:
    found = WorkingFolder.of(ForegroundProgram.none(), _NO_PROCESS)
    assert found.problem == "ended"


@pytest.mark.skipif(
    sys.platform != "linux" or os.geteuid() == 0,
    reason="needs a process of another user, at pid 1",
)
def test_another_users_program_is_not_guessed_from_the_shell() -> None:
    other = ForegroundProgram(1, "init", is_raw=False)
    assert WorkingFolder.of(other, os.getpid()).problem == "unreadable"


def test_the_helper_and_the_daemon_accept_the_folder_request() -> None:
    relayed = RelayedRequest("terminal", "folder", {"session": "s1"})
    request = relayed.control_request()
    assert ControlCodec.decode(ControlCodec.encode(request)) == FolderRequest(2, "s1")


@pytest.mark.parametrize("reply", [FolderReply("/srv/x"), FolderReply(problem="tmux")])
def test_a_folder_reply_crosses_as_it_was(reply: FolderReply) -> None:
    assert FolderReply.from_result(reply.to_result()) == reply
