"""FrameTurn -- one frame's steps, and what is flushed once its swap completes.

Each frame runs its steps in order: apply the connection thread's arrivals, draw,
then offer the interactions the clients are owed. After the buffer swap completes the
turn flushes what only a completed swap may release: the paint clock and a screenshot
waiting for the frame just painted. It never touches a socket.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.frame_timing import FrameTiming

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.client_queries import ClientQueries
    from punt_lux.display.frame_meter import FrameMeter
    from punt_lux.display.query_dispatcher import QueryRouter

__all__ = ["FrameTurn"]


@final
class FrameTurn:
    """Runs the display's steps each frame; flushes after a swap."""

    _timing: FrameTiming
    _queries: ClientQueries
    __slots__ = ("_queries", "_timing")

    def __new__(cls, *, queries: ClientQueries, timing: FrameTiming) -> Self:
        self = super().__new__(cls)
        self._timing = timing
        self._queries = queries
        return self

    @classmethod
    def standard(
        cls, *, queries: ClientQueries, router: QueryRouter, meter: FrameMeter
    ) -> Self:
        """Build a frame turn timing frames on *meter*, which ``router`` reports."""
        timing = FrameTiming.standard(meter)

        def frame_perf(**_params: object) -> dict[str, object]:
            return meter.summary().to_payload()

        router.register_handler("frame_perf", frame_perf)
        return cls(queries=queries, timing=timing)

    @staticmethod
    def run(*steps: Callable[[], None]) -> None:
        """Run each step of ``steps`` in order."""
        for step in steps:
            step()

    def scene_received(self, scene_id: str) -> None:
        """Start the clock on a scene that has just arrived."""
        self._timing.scene_received(scene_id)

    def scene_painted(self, scene_id: str) -> None:
        """Note that a scene was drawn this frame: its swap is the one to time."""
        self._timing.scene_painted(scene_id)

    def before_swap(self) -> None:
        """Read the drawn frame while GL_BACK still holds it: a queued screenshot."""
        self._queries.before_swap()

    def after_swap(self) -> None:
        """Time the swap, then flush what it releases: the screenshot."""
        self._timing.swapped()
        self._queries.after_swap()
