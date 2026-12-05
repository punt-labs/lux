"""Who may be served: a peer that said hello with the versions this daemon speaks."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.refusal_log import RefusalLog
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.terminal.hello_versions import HelloVersions

if TYPE_CHECKING:
    from punt_lux.pty.peer import Peer
    from punt_lux.wire.stream.hello import HelloRequest


class PeerAdmission:
    """Admit a peer on a matching hello and refuse requests from one that skipped it."""

    _versions: HelloVersions
    _refusals: RefusalLog

    def __new__(cls, versions: HelloVersions) -> Self:
        self = super().__new__(cls)
        self._versions = versions
        self._refusals = RefusalLog()
        return self

    @classmethod
    def current(cls) -> Self:
        """Admit peers that speak this build's versions."""
        return cls(HelloVersions.current())

    def admit(self, peer: Peer, hello: HelloRequest) -> dict[str, object]:
        """Mark ``peer`` ready and return the hello reply body.

        Raises:
            SessionRejectedError: The hello names other wire or snapshot versions.
        """
        self._refusals.require(peer, self._versions, HelloVersions.of_hello(hello))
        peer.mark_ready()
        return self._versions.reply()

    def require_ready(self, peer: Peer) -> None:
        """Refuse a session request from a peer that has not been admitted."""
        if not peer.ready:
            raise SessionRejectedError("hello must precede session requests")
