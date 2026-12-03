"""Report a refused terminal client once per version pair, naming its process."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.socket_owner import SocketOwner
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.terminal.hello_versions import HelloVersions

if TYPE_CHECKING:
    from punt_lux.pty.peer import Peer

logger = logging.getLogger(__name__)


class RefusalLog:
    """Warn on the first refusal of a version pair; log repeats at debug."""

    _first: FirstReport

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._first = FirstReport(logger)
        return self

    def require(self, peer: Peer, mine: HelloVersions, theirs: HelloVersions) -> None:
        """Accept ``theirs`` or log the refusal and raise ``SessionRejectedError``."""
        try:
            mine.require_peer(theirs)
        except ValueError as refusal:
            # The pid is advisory: it names the process that connected, which
            # proves nothing about who wrote the text in the hello.
            pid = SocketOwner.peer_pid_of(peer.socket)
            # The peer chooses both values, so neither forms part of the key: at
            # most three keys exist, however many values a peer tries.
            self._first.report(
                (theirs.wire != mine.wire, theirs.snapshot != mine.snapshot),
                "terminal client refused (advisory pid %s): %s",
                "unknown" if pid is None else pid,
                refusal,
            )
            raise SessionRejectedError(str(refusal)) from refusal
