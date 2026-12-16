"""Direct tests for :class:`TopicRecvCommand` (PL-TT-5)."""

from __future__ import annotations

import asyncio

from punt_lux.commands import Ctx, TopicOps, topic_recv
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.operations import OpError, Scope
from punt_lux.wire.operations.pubsub import BusEvent, Received
from punt_lux.wire.operations.recv_wait import RecvWait
from tests.commands._family_stubs import StubTopicOps
from tests.commands._scene_stub import identity

_SCOPE = Scope.in_process(ConnectionId("test-conn"))


def test_empty_inbox_renders_none() -> None:
    ops = StubTopicOps(receive=Received(event=None))
    ctx: Ctx[TopicOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(topic_recv(ctx, scope=_SCOPE, wait=RecvWait()))

    assert result.text == "none"
    assert result.error is False


def test_business_event_renders_shipped_line() -> None:
    event = BusEvent(topic="openTicket", payload={"id": 42})
    ops = StubTopicOps(receive=Received(event=event))
    ctx: Ctx[TopicOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(topic_recv(ctx, scope=_SCOPE, wait=RecvWait()))

    assert result.text == 'event:openTicket:{"id": 42}'
    assert result.error is False


def test_routes_scope_through_to_ops() -> None:
    ops = StubTopicOps(receive=Received(event=None))
    ctx: Ctx[TopicOps] = Ctx(ops=ops, identity=identity())

    asyncio.run(topic_recv.execute(ctx, scope=_SCOPE, wait=RecvWait()))

    assert ops.last_call == {
        "method": "receive",
        "scope": _SCOPE,
        "wait": RecvWait(),
    }


def test_wait_budget_is_routed_to_ops() -> None:
    ops = StubTopicOps(receive=Received(event=None))
    ctx: Ctx[TopicOps] = Ctx(ops=ops, identity=identity())

    asyncio.run(topic_recv(ctx, scope=_SCOPE, wait=RecvWait(7.5)))

    assert ops.last_call == {
        "method": "receive",
        "scope": _SCOPE,
        "wait": RecvWait(7.5),
    }


def test_a_session_ended_outcome_is_a_command_error() -> None:
    refusal = OpError(code="not_found", reason="the session ended while waiting")
    ops = StubTopicOps(receive=refusal)
    ctx: Ctx[TopicOps] = Ctx(ops=ops, identity=identity())

    result = asyncio.run(topic_recv(ctx, scope=_SCOPE, wait=RecvWait(1.0)))

    assert result.error is True
    assert "session ended" in result.text
