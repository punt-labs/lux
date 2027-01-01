"""The ``LuxClient`` public library surface -- one facade, noun-grouped accessors.

Accessors include ``scene``, ``frame``, ``menu``, ``session``, ``callback``,
``board``, ``service``, ``display``, ``event``, ``error`` -- nouns that reach the
Hub through the shipped REST surface. ``topic`` (publish/subscribe/receive) and
``callback.pending`` are omitted this cycle: neither has a REST route today
(publish/subscribe/receive have no REST module; callback.pending is
architecturally REST-unreachable because delivery is the listen-leg drain --
see :class:`~punt_lux.wire.ops.CallbackPendingOps`). They land with a
follow-on bead that either wires them through the WebSocket listener or grows
an in-process transport variant.
"""

from __future__ import annotations

from punt_lux.client.board import BoardAccessor
from punt_lux.client.callback import CallbackAccessor
from punt_lux.client.display import DisplayAccessor
from punt_lux.client.error import ErrorAccessor
from punt_lux.client.event import EventAccessor
from punt_lux.client.facade import LuxClient
from punt_lux.client.frame import FrameAccessor
from punt_lux.client.menu import MenuAccessor
from punt_lux.client.request_server import RequestRefusedError
from punt_lux.client.scene import SceneAccessor
from punt_lux.client.service import ServiceAccessor
from punt_lux.client.session import SessionAccessor
from punt_lux.client.terminal import LauncherAccessor, TerminalAccessor

__all__ = [
    "BoardAccessor",
    "CallbackAccessor",
    "DisplayAccessor",
    "ErrorAccessor",
    "EventAccessor",
    "FrameAccessor",
    "LauncherAccessor",
    "LuxClient",
    "MenuAccessor",
    "RequestRefusedError",
    "SceneAccessor",
    "ServiceAccessor",
    "SessionAccessor",
    "TerminalAccessor",
]
