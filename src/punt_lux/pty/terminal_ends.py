"""End a terminal's shell when the Hub reports its window closed (DES-109)."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Self

from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.stream.session_requests import KillRequest

if TYPE_CHECKING:
    from punt_lux.pty.window_remover import WindowRemover
    from punt_lux.wire.model.frame_generation import FrameGeneration

logger = logging.getLogger(__name__)

_REQUEST_ID = 2  # the daemon exchange is one hello (id 1) and one request


class TerminalEnds:
    """Answer the end of a terminal window by ending that terminal's shell.

    The window's frame is owned by this helper, so the user's close button
    reaches it instead of removing the window. Ending the shell is what ``exit``
    does: the daemon reports it ended and the keeper removes the window. A shell
    the daemon no longer holds reports nothing, so its window is cleared here.
    """

    _daemon: DaemonExchange
    _scenes: TerminalScenes
    _windows: WindowRemover

    def __new__(cls, daemon: DaemonExchange, windows: WindowRemover) -> Self:
        self = super().__new__(cls)
        self._daemon = daemon
        self._scenes = TerminalScenes()
        self._windows = windows
        return self

    async def end(self, frame_id: str, generation: FrameGeneration) -> None:
        """End the shell of the window ``frame_id``; idempotent.

        A frame that is not a terminal window of ours, and a shell the daemon
        no longer knows (``not_found``), are already ended; the window of the
        latter is cleared, because no ``ended`` event will ever remove it. Any
        other failure is raised: a live close then leaves the window in place,
        and an owed end stays owed until a later reconnect delivers it again.

        Raises:
            OSError: The daemon or the Hub is unreachable or slow.
            SessionRefusedError: The daemon refused for any reason but
                ``not_found``.
        """
        if not self._scenes.owns(frame_id):
            logger.warning("End of %s ignored: not a terminal window", frame_id)
            return
        session = self._scenes.session_of(frame_id)
        try:
            await asyncio.to_thread(self._daemon.ask, KillRequest(_REQUEST_ID, session))
        except SessionRefusedError as refusal:
            if refusal.code != "not_found":
                raise
            logger.info(
                "Terminal %s end accepted: the daemon no longer holds it", session
            )
            await self._windows.remove(session)
            return
        logger.info(
            "Terminal %s ended by its window (generation %s)", session, generation
        )
