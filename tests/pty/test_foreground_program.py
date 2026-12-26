"""Which program leads a terminal, and whether it takes colour reports."""

from __future__ import annotations

import ctypes
import errno
import logging
import os
import subprocess
import sys
from pathlib import Path

import pytest

from punt_lux.pty.colour_askers import ColourAskers
from punt_lux.pty.foreground_program import ForegroundProgram
from tests.pty.fake_process import FakeProcess

QUESTION = b"\x1b]11;rgb:1616/1616/1616\x07"


@pytest.mark.parametrize(
    ("name", "is_raw", "takes"),
    [
        ("tmux: client", True, True),
        ("tmux", True, True),
        ("tmux: client", False, False),
        ("sh", True, False),
    ],
)
def test_only_a_raw_tmux_that_asked_takes_reports(
    name: str, is_raw: bool, takes: bool
) -> None:
    process = FakeProcess(leader=ForegroundProgram(7, name, is_raw))
    askers = ColourAskers(process)
    askers.reply(QUESTION)
    assert askers.takes_reports() is takes
    assert process.written == [QUESTION]


def test_another_process_of_the_same_name_has_not_asked() -> None:
    process = FakeProcess(leader=ForegroundProgram(7, "tmux", True))
    askers = ColourAskers(process)
    askers.reply(QUESTION)
    process.leader = ForegroundProgram(8, "tmux", True)
    assert not askers.takes_reports()


def test_other_replies_do_not_count_as_asking() -> None:
    process = FakeProcess(leader=ForegroundProgram(7, "tmux", True))
    askers = ColourAskers(process)
    askers.reply(b"\x1b[0n")
    assert not askers.takes_reports()


def test_a_descriptor_that_is_no_terminal_has_no_leader() -> None:
    assert ForegroundProgram.of(-1) == ForegroundProgram.none()


@pytest.mark.parametrize(("later", "is_read"), [(0, True), (1, False)])
def test_a_leader_that_changes_while_being_read_is_nobody(
    monkeypatch: pytest.MonkeyPatch, later: int, is_read: bool
) -> None:
    ids = iter([os.getpid(), os.getpid() + later])

    def read_id(_master: int) -> int:
        return next(ids)

    monkeypatch.setattr(os, "tcgetpgrp", read_id)
    master, slave = os.openpty()
    try:
        leader = ForegroundProgram.of(master)
    finally:
        os.close(master)
        os.close(slave)
    assert (leader.pid == os.getpid()) is is_read
    assert (leader == ForegroundProgram.none()) is not is_read


@pytest.mark.parametrize(
    ("errno_", "warnings"),
    [(errno.ESRCH, 0), (errno.EBADF, 0), (errno.EIO, 0), (errno.EACCES, 1)],
    ids=["exited", "closed", "hung-up", "refused"],
)
def test_only_an_unexpected_failure_is_logged_and_only_once(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    errno_: int,
    warnings: int,
) -> None:
    def fail(_master: int) -> int:
        raise OSError(errno_, "no")

    monkeypatch.setattr(os, "tcgetpgrp", fail)
    for _attempt in range(2):
        assert ForegroundProgram.of(0) == ForegroundProgram.none()
    logged = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(logged) == warnings


def test_a_macos_name_read_that_fails_is_a_failure(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Unreadable:
        def proc_name(self, _pid: int, _buffer: object, _size: int) -> int:
            return 0

    def load(_name: str, *, use_errno: bool = False) -> Unreadable:
        return Unreadable()

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(ctypes, "CDLL", load)
    monkeypatch.setattr(ctypes, "get_errno", lambda: errno.EPERM)

    def own_id(_master: int) -> int:
        return os.getpid()

    monkeypatch.setattr(os, "tcgetpgrp", own_id)
    master, slave = os.openpty()
    try:
        assert ForegroundProgram.of(master) == ForegroundProgram.none()
    finally:
        os.close(master)
        os.close(slave)
    assert [r.levelno for r in caplog.records] == [logging.WARNING]


# Runs as the script itself: take the name Node 24 gives its main thread.
MAIN_THREAD = (
    "import time; open('/proc/self/comm', 'w').write('MainThread');"
    " print(flush=True); time.sleep(60)"
)


@pytest.mark.skipif(sys.platform != "linux", reason="reads and sets /proc names")
@pytest.mark.parametrize(
    ("first", "command"), [("node", "server"), ("worker", "MainThread")]
)
def test_a_main_thread_leader_is_named_by_what_started_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, first: str, command: str
) -> None:
    (tmp_path / "server.js").write_text(MAIN_THREAD)
    master, slave = os.openpty()
    with subprocess.Popen(
        [first, "server.js"],
        executable=sys.executable,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
    ) as child:
        try:
            assert child.stdout is not None
            child.stdout.readline()

            def leader_id(_master: int) -> int:
                return child.pid

            monkeypatch.setattr(os, "tcgetpgrp", leader_id)
            assert ForegroundProgram.of(master).command == command
        finally:
            child.kill()
            os.close(master)
            os.close(slave)
