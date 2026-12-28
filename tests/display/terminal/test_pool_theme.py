"""The pool declares the Display's theme to the daemon and keeps the link."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    TerminalEstablished,
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply
from tests.display.connection.connection_harness import HUB, terminal_requests


def _messages(handoff: Handoff) -> list[dict[str, object]]:
    """The control messages posted for the daemon since the last look."""
    return [
        json.loads(item.frame.payload)
        for item in terminal_requests(handoff)
        if isinstance(item, TerminalSend) and item.frame.channel == 0
    ]


def _accept(pool: RemotePool, link_id: int, request_id: object) -> None:
    assert isinstance(request_id, int)
    reply = ReplyCodec.encode(SuccessReply(request_id, {}))
    pool.apply(TerminalFrames(link_id, (Frame(0, FrameKind.DATA, reply),)))


def _connect(pool: RemotePool, handoff: Handoff, link_id: int) -> list[object]:
    """Bring link ``link_id`` up and return what was sent, as (op, theme) pairs."""
    pool.apply(TerminalUp(link_id))
    (hello,) = _messages(handoff)
    _accept(pool, link_id, hello["id"])
    sent = [hello, *_messages(handoff)]
    return [(m["op"], m.get("theme")) for m in sent]


def _declared_pool() -> tuple[RemotePool, Handoff]:
    handoff = Handoff.detached()
    pool = RemotePool(handoff, HUB)
    pool.wear("light")
    terminal_requests(handoff)
    _connect(pool, handoff, 1)
    return pool, handoff


def test_nothing_is_dialled_before_the_theme_is_worn() -> None:
    handoff = Handoff.detached()
    pool = RemotePool(handoff, HUB)
    pool.get("shell")
    assert terminal_requests(handoff) == ()


def test_a_saved_light_is_declared_after_hello_and_before_any_attach() -> None:
    handoff = Handoff.detached()
    pool = RemotePool(handoff, HUB)
    pool.get("shell")
    pool.wear("light")
    assert terminal_requests(handoff) == (TerminalWanted(1),)
    assert _connect(pool, handoff, 1) == [
        ("hello", None),
        ("theme", "light"),
        ("attach", None),
    ]


def test_wearing_a_theme_dials_with_no_terminal_open() -> None:
    handoff = Handoff.detached()
    RemotePool(handoff, HUB).wear("dark")
    assert terminal_requests(handoff) == (TerminalWanted(1, has_replicas=False),)


def test_a_change_is_sent_once() -> None:
    pool, handoff = _declared_pool()
    pool.wear("dark")
    pool.wear("dark")
    assert [(m["op"], m["theme"]) for m in _messages(handoff)] == [("theme", "dark")]


def test_a_choice_made_while_the_link_is_down_is_declared_on_reconnect() -> None:
    pool, handoff = _declared_pool()
    pool.apply(TerminalDown(1, "gone"))
    pool.wear("dark")
    assert _messages(handoff) == []
    assert _connect(pool, handoff, 1) == [("hello", None), ("theme", "dark")]


def test_the_daemons_answer_to_a_theme_is_expected() -> None:
    pool, handoff = _declared_pool()
    pool.wear("dark")
    (sent,) = _messages(handoff)
    _accept(pool, 1, sent["id"])
    assert terminal_requests(handoff) == ()


def test_settling_an_empty_pool_sends_nothing() -> None:
    pool, handoff = _declared_pool()
    pool.retain_only(set())
    assert terminal_requests(handoff) == ()


def test_dropping_the_last_replica_redials_once() -> None:
    pool, handoff = _declared_pool()
    pool.get("shell")
    terminal_requests(handoff)
    pool.retain_only(set())
    pool.retain_only(set())
    posted = [p for p in terminal_requests(handoff) if not isinstance(p, TerminalSend)]
    assert posted == [TerminalReleased(), TerminalWanted(2, has_replicas=False)]


def test_close_does_not_redial() -> None:
    pool, handoff = _declared_pool()
    pool.get("shell")
    terminal_requests(handoff)
    pool.close()
    posted = [p for p in terminal_requests(handoff) if not isinstance(p, TerminalSend)]
    assert posted == [TerminalReleased()]
    assert TerminalEstablished() not in posted
