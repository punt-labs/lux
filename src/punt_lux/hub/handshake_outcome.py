"""What ``HandshakeConnector.dial`` produces: a result, or a failure.

The two outcomes of one operation, in one module -- a success value defined
here, and the failure exception re-exported from its own module
(:mod:`punt_lux.hub.display_not_connected`), where it lives because
two other, unrelated callers (``DisplayLink.connect``,
``HubReplicator``) also raise and catch it independently of any handshake.
Bundling both under the handshake's own vocabulary keeps its callers importing
one module for what a connect attempt can produce, rather than two.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from punt_lux.hub.mesh.introduction_feedback import IntroductionFeedback
    from punt_lux.hub.mesh.roster_handoff import RosterSession

from punt_lux.hub.display_not_connected import DisplayNotConnectedError
from punt_lux.wire.model import ReadyMessage

__all__ = ["DisplayNotConnectedError", "HandshakeResult"]


@final
@dataclass(frozen=True, slots=True)
class HandshakeResult:
    """The socket and ``ReadyMessage`` a completed handshake produced.

    ``sent_connect`` says the handshake wrote the ``ConnectMessage``, which is frame 1
    on the dial: the dial's own frames are numbered after it, and the display owes it an
    accept like any other.
    """

    sock: socket.socket
    endpoint: str  # log label: socket path, or host:port cross-host; never re-dialed
    ready: ReadyMessage
    sent_connect: bool = False
    mesh: RosterSession | None = None
    feedback: IntroductionFeedback | None = None
