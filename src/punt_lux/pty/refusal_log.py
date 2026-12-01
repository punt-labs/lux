"""Report a refused terminal client once per version pair, naming its process."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.peer_process import PeerProcess

if TYPE_CHECKING:
    from punt_lux.pty.peer import Peer
    from punt_lux.terminal.hello_versions import HelloVersions

logger = logging.getLogger(__name__)


class RefusalLog:
    """Warn on the first refusal of a version pair; log repeats at debug."""

    _first: FirstReport

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._first = FirstReport(logger)
        return self

    def require(self, peer: Peer, mine: HelloVersions, theirs: HelloVersions) -> None:
        """Accept ``theirs`` or log the refusal and raise ``ValueError``."""
        try:
            mine.require_peer(theirs)
        except ValueError as refusal:
            try:
                who = str(PeerProcess.pid(peer.socket))
            except OSError:
                who = "unknown"  # the peer may already have gone
            self._first.report(
                theirs,
                "terminal client refused (pid %s): %s",
                who,
                refusal,
            )
            raise
