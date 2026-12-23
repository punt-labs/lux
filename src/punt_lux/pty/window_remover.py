"""Remove the window of a terminal whose shell the daemon no longer holds."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.operations import OpError

if TYPE_CHECKING:
    from punt_lux.pty.menu_clients import TerminalClients


class WindowRemover:
    """Clear a terminal's scene through the Hub when no ``ended`` event will.

    The Hub clients are built around the end handler that uses this object, so
    they are bound after construction; removing before then is a programming
    error, never a silent no-op.
    """

    _scenes: TerminalScenes
    # Bound once the Hub clients exist; they need the end handler built first.
    _clients: TerminalClients | None

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._scenes = TerminalScenes()
        self._clients = None
        return self

    def bind(self, clients: TerminalClients) -> None:
        """Remove windows through ``clients``."""
        self._clients = clients

    async def remove(self, session: str) -> None:
        """Remove ``session``'s window; one the Hub no longer holds is gone.

        Raises:
            OSError: The Hub is unreachable or refused the removal.
            ProgrammerError: No Hub clients were bound.
        """
        if self._clients is None:
            msg = f"terminal window of {session} removed before clients were bound"
            raise ProgrammerError(msg)
        scene = self._scenes.scene_id(session)
        result = await self._clients.client().scene.clear(scene)
        if isinstance(result, OpError) and result.code != "not_found":
            msg = f"terminal window {scene} not cleared: {result.reason}"
            raise OSError(msg)
