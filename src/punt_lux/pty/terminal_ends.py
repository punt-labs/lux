"""End a terminal's shell when the Hub reports its window closed (DES-109)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.client.end_server import EndServer
from punt_lux.kernel.peer_text import PeerText
from punt_lux.pty.daemon_exchange import (
    DaemonExchange,
    RetryableRefusalError,
    SessionRefusedError,
)
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.stream.session_requests import KillRequest

if TYPE_CHECKING:
    from punt_lux.wire.model.frame_generation import FrameGeneration

logger = logging.getLogger(__name__)

_REQUEST_ID = 2  # the daemon exchange is one hello (id 1) and one request


class TerminalEnds:
    """Answer the end of a terminal window by ending that terminal's shell.

    The window's frame is owned by this helper, so the user's close button
    reaches it instead of removing the window. Ending the shell is what ``exit``
    does: the daemon reports it ended and the keeper removes the window.
    """

    _daemon: DaemonExchange
    _scenes: TerminalScenes

    def __new__(cls, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._daemon = daemon
        self._scenes = TerminalScenes()
        return self

    def server(self) -> EndServer:
        """Return the end server that runs :meth:`end` for each reported end."""
        return EndServer(self.end)

    def end(self, frame_id: str, generation: FrameGeneration) -> None:
        """End the shell of the window ``frame_id``; idempotent.

        A frame that is not a terminal window of ours, and a shell the daemon
        no longer knows, are already ended. Delivery is at least once. A refusal
        the daemon calls final is logged and acknowledged: trying again cannot
        end the shell, and an end that stays owed would keep this helper from
        connecting. The keeper shows a window again for any shell still running.

        Raises:
            OSError: The daemon is unreachable or slow; the end stays owed.
            RetryableRefusalError: The daemon refused and said to try again.
        """
        if not self._scenes.owns(frame_id):
            logger.warning("End of %s ignored: not a terminal window", frame_id)
            return
        session = self._scenes.session_of(frame_id)
        try:
            self._daemon.ask(KillRequest(_REQUEST_ID, session))
        except RetryableRefusalError:
            raise
        except SessionRefusedError as refusal:
            self._accepted_refusal(session, refusal)
            return
        logger.info(
            "Terminal %s ended by its window (generation %s)", session, generation
        )

    @staticmethod
    def _accepted_refusal(session: str, refusal: SessionRefusedError) -> None:
        """Log a final refusal; an unknown session is simply already ended."""
        if refusal.code == "not_found":
            logger.info(
                "Terminal %s end accepted: the daemon no longer holds it", session
            )
            return
        logger.error(
            "Terminal %s not ended: the daemon refused (%s): %s",
            session,
            refusal.code,
            PeerText(str(refusal)).logged(),
        )
