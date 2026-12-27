"""How many terminals the daemon holds, and how many have a frame in Lux."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.kernel.peer_text import PeerText
from punt_lux.pty.daemon_exchange import SessionRefusedError
from punt_lux.pty.session_listing import SessionListing
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.wire.operations import OpError
from punt_lux.wire.stream.session_requests import ListRequest

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.pty.daemon_exchange import DaemonExchange
    from punt_lux.wire.operations.query_scenes import SceneList


@final
class TerminalCensus:
    """Ask the daemon what it holds and the Hub which have frames; change neither."""

    _exchange: DaemonExchange
    _hub_scenes: Callable[[], SceneList | OpError]

    def __new__(
        cls,
        exchange: DaemonExchange,
        hub_scenes: Callable[[], SceneList | OpError],
    ) -> Self:
        """``hub_scenes`` lists the Hub's scenes; ``OSError`` when it cannot."""
        self = super().__new__(cls)
        self._exchange, self._hub_scenes = exchange, hub_scenes
        return self

    def sentence(self) -> str:
        """Return the counts, or say plainly which of them cannot be known."""
        try:
            reply = self._exchange.ask(ListRequest(2))
            held = SessionListing.from_result(reply.result).live
        except OSError as error:
            return (
                "its daemon does not answer, so how many terminals it holds "
                f"is not known ({PeerText(str(error)).line(200)})"
            )
        except SessionRefusedError as error:
            return f"how many terminals it holds is not known ({error})"
        count = f"{len(held)} terminal{'' if len(held) == 1 else 's'}"
        if not held:
            return f"{count}, 0 with a frame in Lux"
        try:
            framed = self._framed(frozenset(held))
        except OSError as error:
            return self._unknown_frames(count, str(error))
        return f"{count}, {framed} with a frame in Lux"

    def _framed(self, held: frozenset[str]) -> int:
        """Count the held terminals that have a frame the Hub replicates.

        Raises:
            OSError: The Hub cannot be reached, or refused to list its scenes.
        """
        result = self._hub_scenes()
        if isinstance(result, OpError):
            raise OSError(result.reason)
        naming = TerminalScenes()
        windows = {
            naming.session_of(scene.local_id)
            for scene in result.scenes
            if naming.owns(scene.local_id) and scene.status == "live"
        }
        return len(held & windows)

    @staticmethod
    def _unknown_frames(count: str, reason: str) -> str:
        said = PeerText(reason).line(200)
        return f"{count}; how many have a frame in Lux is not known ({said})"
