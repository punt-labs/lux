"""A full accept ledger, over a real socket pair: a write waits, or the dial ends."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest

from punt_lux.hub import dial_socket, socket_line
from punt_lux.hub.accept_ledger import MAX_UNACCEPTED
from punt_lux.hub.connection_closed import UnresponsiveError
from tests.link_access import generation_of
from tests.wire.model.display_double import Call, Display, Responder, until
from tests.wire.model.test_retire_cause import _linked, _scene

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def display() -> Iterator[Display]:
    d = Display()
    yield d
    d.close()


def _short_deadline(monkeypatch: pytest.MonkeyPatch, seconds: float = 0.3) -> None:
    monkeypatch.setattr(socket_line, "SCENE_WRITE_DEADLINE_SECONDS", seconds)
    monkeypatch.setattr(dial_socket, "SEND_TIMEOUT_CEILING_SECONDS", seconds + 0.5)


class TestAWriteAtTheBound:
    def test_it_waits_with_the_line_free_and_completes_when_an_accept_is_read(
        self, display: Display
    ) -> None:
        # The display holds its accepts, as a busy one would, until swap().
        responder = Responder(display, at_swap=True, auto_swap=False)
        link = _linked(display)  # listening: the reader delivers accepts
        generation = generation_of(link)
        try:
            for i in range(MAX_UNACCEPTED):
                generation.send(_scene(f"s{i}"))
            assert generation.unaccepted == MAX_UNACCEPTED
            assert until(lambda: len(responder.seen) == MAX_UNACCEPTED)

            writing = Call(lambda: generation.send(_scene("over")))
            time.sleep(0.3)
            assert not writing.done, "the write went out past the bound"

            # The reader needs the line to deliver an accept: a writer that held it
            # while it waited would deadlock here.
            responder.swap()

            assert writing.wait(), "the write never completed: the line was held"
            assert generation.ended is None
        finally:
            responder.stop()


class TestAFullLedgerAndASilentPeer:
    def test_the_dial_ends_as_unresponsive(
        self, display: Display, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _short_deadline(monkeypatch)
        link = _linked(display, listening=False)  # a display that answers nothing
        generation = generation_of(link)
        for i in range(MAX_UNACCEPTED):
            generation.send(_scene(f"s{i}"))
            # Read and never accept: unread frames would fill a small socket buffer
            # (macOS) before the ledger, and end the dial for a different reason.
            assert display.peer.read(1)
        assert generation.unaccepted == MAX_UNACCEPTED

        with pytest.raises(UnresponsiveError):
            generation.send(_scene("over"))

        assert generation.ended == "unresponsive"
