"""Read the private Xvfb Display's event log for the demo operator."""

from __future__ import annotations

import json
import socket
from typing import TYPE_CHECKING

from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.wire.model import (
    AcceptedMessage,
    QueryRequest,
    QueryResponse,
    ReadyMessage,
)
from punt_lux.wire.model.framing import recv_message, send_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY
from tools.demo_stack.errors import StackError

if TYPE_CHECKING:
    from tools.demo_stack.state import StackState


def demo_events(state: StackState, count: int) -> str:
    """Observe only this stack's Display; never ask a Room client for global events."""
    if not state.is_demo_root() or not state.socket.resolve().is_relative_to(
        state.root.resolve()
    ):
        raise StackError("event socket outside the demo stack")
    display = state.processes["display"]
    try:
        with socket.socket(socket.AF_UNIX) as peer:
            peer.settimeout(3)
            peer.connect(str(state.socket))
            if (
                SocketOwner.peer_pid_of(peer) != display.pid
                or display.identity() != "same"
            ):
                raise StackError("event socket does not belong to the demo Display")
            return _read(peer, count)
    except (OSError, ValueError) as exc:
        raise StackError(f"demo Display event query failed: {exc}") from exc


def _read(peer: socket.socket, count: int) -> str:
    if not isinstance(recv_message(peer, DISPLAY_VOCABULARY), ReadyMessage):
        raise StackError("demo Display did not greet the event observer")
    query = QueryRequest(id=1, method="list_recent_events", params={"count": count})
    send_message(peer, query, 1)
    reply = recv_message(peer, DISPLAY_VOCABULARY)
    if isinstance(reply, AcceptedMessage):
        reply = recv_message(peer, DISPLAY_VOCABULARY)
    if not isinstance(reply, QueryResponse) or (reply.id, reply.method) != (
        query.id,
        query.method,
    ):
        raise StackError("demo Display did not answer the event query")
    if reply.error:
        raise StackError(reply.error)
    return json.dumps({"kind": "ok", **reply.result})
