"""MCP tools for Agent Subscribe / Publish and menu callbacks."""

from __future__ import annotations

import asyncio

from fastmcp.exceptions import ToolError

from punt_lux.commands import (
    CallbackPendingOps,
    CallbackRegisterOps,
    Ctx as CommandCtx,
    TopicOps,
    callback_pending as callback_pending_command,
    callback_register as callback_register_command,
    topic_publish as topic_publish_command,
    topic_recv as topic_recv_command,
    topic_subscribe as topic_subscribe_command,
    topic_unsubscribe as topic_unsubscribe_command,
)
from punt_lux.commands.callback_unregister import (
    callback_unregister as callback_unregister_command,
)
from punt_lux.hub.inbox import drain_inbox, inbox_for
from punt_lux.tools import tools as _core
from punt_lux.tools._signal import signal
from punt_lux.tools.server import mcp
from punt_lux.tools.tools import scope
from punt_lux.wire.operations import PublishRequest
from punt_lux.wire.operations.callback_fields import CallbackFields
from punt_lux.wire.operations.callbacks import (
    RegisterCallbackRequest,
    UnregisterCallbackRequest,
)
from punt_lux.wire.operations.recv_wait import RecvWait

__all__ = [
    "drain_inbox",
    "inbox_for",
    "pending_callbacks",
    "publish",
    "recv",
    "register_callback",
    "subscribe",
    "unsubscribe",
]


def _topic_ctx() -> CommandCtx[TopicOps]:
    """Build the topic command context around the calling session's identity."""
    return CommandCtx(ops=_core.OPERATIONS, identity=_core._identity())


@mcp.tool(name="topic_subscribe")
def subscribe(topic: str) -> str:
    """Subscribe the calling session to topic within its own scope; the first subscribe
    or publish declares the topic there. Returns "subscribed:<topic>". An invalid
    topic, or one starting with the reserved "lux." prefix, raises a tool error.
    """
    return signal(
        asyncio.run(topic_subscribe_command(_topic_ctx(), topic, scope=scope()))
    )


@mcp.tool(name="topic_unsubscribe")
def unsubscribe(topic: str) -> str:
    """Drop the calling session's subscription to topic without affecting other
    sessions. Returns "unsubscribed:<topic>", even if there was no subscription. An
    invalid topic, or one starting with the reserved "lux." prefix, raises a tool
    error.
    """
    return signal(
        asyncio.run(topic_unsubscribe_command(_topic_ctx(), topic, scope=scope()))
    )


@mcp.tool(name="topic_publish")
def publish(topic: str, payload: dict[str, object] | None = None) -> str:
    """Fan payload, a JSON object (default empty), out to topic's subscribers in the
    caller's scope. Returns "delivered:<count>" with the number of in-scope
    recipients. An invalid topic, or one starting with the reserved "lux." prefix,
    raises a tool error.
    """
    request = PublishRequest(payload=payload or {})
    return signal(
        asyncio.run(topic_publish_command(_topic_ctx(), topic, request, scope=scope()))
    )


@mcp.tool(name="topic_recv")
async def recv(timeout_seconds: float = 0.0) -> str:
    """Take the next business event for this session: "event:<topic>:<json-payload>",
    or "none". timeout_seconds, 0 to 60 (default 0 polls; outside is an error), waits
    that long and returns the moment an event arrives. Events come from topics you
    subscribed to, and menu clicks as {"menu": ..., "item": "<id>"} on lux.menu,
    which need no subscribe. Errors if the session ended or never subscribed or
    called menu_set: do both again. Element clicks and drags are not delivered.
    """
    try:
        wait = RecvWait(timeout_seconds)
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    result = await topic_recv_command(_topic_ctx(), scope=scope(), wait=wait)
    return signal(result)


@mcp.tool(name="callback_pending")
def pending_callbacks() -> str:
    """Peek at the caller's held callback invocations without draining them, returning
    "pending:<count>". Delivery still happens on the listen leg's take drain.
    """
    ctx: CommandCtx[CallbackPendingOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    result = asyncio.run(callback_pending_command(ctx, scope=scope()))
    return signal(result)


@mcp.tool(name="callback_register")
def register_callback(callback_id: str, label: str) -> str:
    """Register a menu callback, callback_id with menu label label, until the caller's
    session lease ends. Returns "registered:<callback_id>". Invalid fields, or a
    caller that has not identified itself and connected a listener for push
    delivery, raise a tool error.
    """
    ctx: CommandCtx[CallbackRegisterOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    request = RegisterCallbackRequest.parse(CallbackFields(callback_id, label))
    result = asyncio.run(callback_register_command(ctx, request, scope=scope()))
    return signal(result)


@mcp.tool(name="callback_unregister")
def unregister_callback(callback_id: str) -> str:
    """Withdraw the caller's menu callback callback_id. Returns
    "unregistered:<callback_id>", also when the caller held no such entry. An
    empty id raises a tool error. A click already on its way is still delivered.
    """
    ctx: CommandCtx[CallbackRegisterOps] = CommandCtx(
        ops=_core.OPERATIONS, identity=_core._identity()
    )
    request = UnregisterCallbackRequest.parse(callback_id)
    result = asyncio.run(callback_unregister_command(ctx, request, scope=scope()))
    return signal(result)
