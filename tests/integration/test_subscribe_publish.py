"""MCP subscribe / publish tool surface — per-session topic scoping end-to-end."""

from __future__ import annotations

import pytest
from fastmcp.exceptions import ToolError

from punt_lux.hub import hub
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools.subscribe_tools import (
    drain_inbox,
    publish,
    subscribe,
    unsubscribe,
)
from punt_lux.wire.model.ids import Topic
from tests.placed_caller import placed_caller, unplaced_caller


def test_unplaced_session_cannot_subscribe_or_publish() -> None:
    with unplaced_caller() as scope:
        with pytest.raises(ToolError, match="Room access unavailable"):
            subscribe("work.saved")
        with pytest.raises(ToolError, match="Room access unavailable"):
            publish("work.saved", {"id": "save_btn"})
        assert not hub.topics_for(scope.connection_id)
        assert not hub.has_writer(scope.connection_id)


def test_subscribe_returns_subscribed_acknowledgement() -> None:
    with placed_caller("s-sub-ack"):
        result = subscribe("work.saved")
    assert result == "subscribed:work.saved"


def test_publish_with_no_subscribers_returns_zero() -> None:
    with placed_caller("s-pub-empty"):
        result = publish("ghost.topic", {})
    assert result == "delivered:0"


def test_subscribe_then_publish_delivers_one() -> None:
    with placed_caller("s-pub-deliver") as session_key:
        subscribe("work.saved")
        result = publish("work.saved", {"id": "save_btn"})
        inbox = drain_inbox(ConnectionId(session_key))
    assert result == "delivered:1"
    assert len(inbox) == 1
    assert inbox[0].topic == "work.saved"
    assert inbox[0].payload == {"id": "save_btn"}


def test_publish_scoped_to_caller_does_not_leak_to_other_sessions() -> None:
    # Subscribe under session A.
    with placed_caller("s-leak-a"):
        subscribe("shared.name")
        # Switch to session B and publish on the same topic name.
        with placed_caller("s-leak-b") as b_key:
            published = publish("shared.name", {"k": "v"})
            b_inbox = drain_inbox(ConnectionId(b_key))
        a_inbox = drain_inbox(ConnectionId("s-leak-a"))
    assert published == "delivered:0"
    assert a_inbox == ()  # A's subscriber never received B's publish
    assert b_inbox == ()  # B had no subscribers of its own


def test_unsubscribe_drops_subsequent_publishes() -> None:
    with placed_caller("s-unsub") as session_key:
        subscribe("work.saved")
        unsubscribe("work.saved")
        result = publish("work.saved", {"k": 1})
        inbox = drain_inbox(ConnectionId(session_key))
    assert result == "delivered:0"
    assert inbox == ()


def test_publish_without_explicit_subscribe_is_noop() -> None:
    """Implicit declaration on publish; with no subscribers nothing is delivered."""
    with placed_caller("s-implicit") as session_key:
        result = publish("new.topic", {"id": 1})
        inbox = drain_inbox(ConnectionId(session_key))
    assert result == "delivered:0"
    assert inbox == ()


def test_topic_set_records_active_subscription() -> None:
    with placed_caller("s-topics") as session_key:
        subscribe("a")
        subscribe("b")
        topics = hub.topics_for(ConnectionId(session_key))
    assert topics == frozenset({Topic("a"), Topic("b")})
