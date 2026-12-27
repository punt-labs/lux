"""No program the daemon starts holds another terminal's PTY master."""

from __future__ import annotations

import subprocess
import sys
import time
from typing import TYPE_CHECKING

import pytest

from punt_lux.pty.holder import PtyHolder
from tests.pty.test_holder_live import OutputWait

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.integration

# A master shares /dev/ptmx's major number on Linux and macOS; a slave does not.
_PROBE = """
import os, stat
ptmx = os.major(os.stat("/dev/ptmx").st_rdev)
held = []
for fd in range(3, 256):
    try:
        info = os.fstat(fd)
    except OSError:
        continue
    if stat.S_ISCHR(info.st_mode) and os.major(info.st_rdev) == ptmx:
        held.append(fd)
print(f"MASTERS={held};", flush=True)
"""

# The detached child leaves the terminal's process group, so no shutdown signal
# reaches it: only the master closing for good can end its wait.
_HANG_UP_WITNESS = """
import os, pathlib, select, sys, time
if os.fork() == 0:
    os.setsid()
    print("READY", flush=True)
    if select.select([0], [], [], 20)[0]:
        pathlib.Path(sys.argv[1]).touch()
    os._exit(0)
time.sleep(20)
"""


def _masters_in_a_new_terminal() -> bytes:
    holder = PtyHolder([sys.executable, "-u", "-c", _PROBE])
    try:
        output = OutputWait.until(holder, b";")
        OutputWait.exited(holder)
    finally:
        holder.close()
    return output.strip()


def _masters_in_a_plain_subprocess() -> bytes:
    """Ask a child that keeps every inheritable descriptor."""
    return subprocess.run(
        [sys.executable, "-c", _PROBE],
        close_fds=False,
        capture_output=True,
        check=True,
        timeout=8,
    ).stdout.strip()


def test_a_later_terminal_holds_no_earlier_master() -> None:
    alone = _masters_in_a_new_terminal()
    first = PtyHolder(["/bin/sleep", "20"])
    try:
        assert _masters_in_a_new_terminal() == alone
    finally:
        first.close()
        OutputWait.exited(first)


def test_another_subprocess_holds_no_terminal_master() -> None:
    alone = _masters_in_a_plain_subprocess()
    first = PtyHolder(["/bin/sleep", "20"])
    try:
        assert _masters_in_a_plain_subprocess() == alone
    finally:
        first.close()
        OutputWait.exited(first)


def test_closing_a_terminal_hangs_it_up_while_a_later_one_lives(
    tmp_path: Path,
) -> None:
    hung_up = tmp_path / "hung-up"
    first = PtyHolder([sys.executable, "-u", "-c", _HANG_UP_WITNESS, str(hung_up)])
    second: PtyHolder | None = None
    try:
        OutputWait.until(first, b"READY")
        second = PtyHolder(["/bin/sleep", "20"])
        first.close()
        OutputWait.exited(first)
        deadline = time.monotonic() + 5
        while not hung_up.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert hung_up.exists(), "the first terminal never hung up"
    finally:
        for holder in (first, second):
            if holder is not None:
                holder.close()
                OutputWait.exited(holder)
