"""With no terminal open, the link waits for a daemon quietly."""

from __future__ import annotations

import shutil
import socket
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Self
from unittest.mock import patch

import pytest

from punt_lux.display.connection.inbox import Inbox
from punt_lux.display.connection.link_arrivals import TerminalDown, TerminalUp
from punt_lux.display.connection.terminal_link import TerminalLink
from punt_lux.display.connection.wake_gate import WakeGate
from tests.display.connection.connection_harness import terminal_link_at


class _Clock:
    """A settable monotonic clock."""

    _now: float

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._now = 100.0
        return self

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


@pytest.fixture
def clock() -> Iterator[_Clock]:
    clock = _Clock()
    with patch("punt_lux.display.connection.redial_policy.time.monotonic", clock):
        yield clock


@pytest.fixture
def path() -> Iterator[Path]:
    directory = Path(tempfile.mkdtemp(prefix="lux-", dir="/tmp"))
    yield directory / "pty.sock"
    shutil.rmtree(directory, ignore_errors=True)


def _listen(path: Path) -> socket.socket:
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    listener.listen(4)
    return listener


def _link(path: Path, *, has_replicas: bool) -> tuple[TerminalLink, Inbox]:
    inbox = Inbox(WakeGate())
    link = terminal_link_at(inbox, path)
    link.wanted(1, has_replicas=has_replicas)
    return link, inbox


def _delays(link: TerminalLink, clock: _Clock, count: int) -> list[float]:
    """Fail ``count`` dials and return how long each put off the next."""
    delays: list[float] = []
    for _ in range(count):
        link.serve()
        delays.append(link._redial.seconds_until_due())
        clock.advance(delays[-1])
    return delays


def test_retries_back_off_to_thirty_seconds_and_post_nothing(
    path: Path, clock: _Clock
) -> None:
    link, inbox = _link(path, has_replicas=False)
    assert _delays(link, clock, 8) == [1, 2, 4, 8, 16, 30, 30, 30]
    assert inbox.drain() == ()


def test_a_waiting_terminal_is_redialled_every_second(
    path: Path, clock: _Clock
) -> None:
    link, inbox = _link(path, has_replicas=True)
    assert _delays(link, clock, 4) == [1, 1, 1, 1]
    assert len(inbox.drain()) == 4


def test_the_daemon_is_dialled_at_once_when_its_socket_appears(
    path: Path, clock: _Clock
) -> None:
    link, inbox = _link(path, has_replicas=False)
    _delays(link, clock, 6)
    clock.advance(-29.0)  # deep inside the 30 s wait
    listener = _listen(path)
    try:
        link.serve()
        assert inbox.drain() == (TerminalUp(1),)
    finally:
        link.close()
        listener.close()


def test_an_idle_link_looks_for_the_socket_each_second(
    path: Path, clock: _Clock
) -> None:
    link, _inbox = _link(path, has_replicas=False)
    _delays(link, clock, 6)
    clock.advance(-30.0)
    assert link.seconds_until_service() == 1.0


def test_a_terminal_opened_during_the_backoff_dials_at_once(
    path: Path, clock: _Clock
) -> None:
    link, inbox = _link(path, has_replicas=False)
    _delays(link, clock, 6)
    clock.advance(-29.0)
    link.wanted(1, has_replicas=True)
    link.serve()
    (down,) = inbox.drain()
    assert isinstance(down, TerminalDown)
    assert link.seconds_until_service() <= 1.0


def test_losing_an_open_idle_link_is_posted_once(path: Path, clock: _Clock) -> None:
    listener = _listen(path)
    link, inbox = _link(path, has_replicas=False)
    link.serve()
    listener.accept()[0].close()
    listener.close()
    path.unlink()
    link.serve()
    clock.advance(1.0)
    link.serve()
    assert [type(a) for a in inbox.drain()] == [TerminalUp, TerminalDown]
