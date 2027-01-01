"""OwnedFrames — the frames an owner holds, each at the generation the Hub numbered.

The owner never numbers a showing. It learns a frame's generation from the reply to
its show, or adopts the live one the Hub reports in the handshake after an absence.
The generation tells an owed end for a showing the owner already replaced from one
for the showing it holds.

A frame a menu entry names is let go only when the person clicks that entry, when
its end runs, or when the owner removes its content. The Hub saying it holds
nothing for it is not enough: the window was closed or went with a Hub restart,
and stays gone until somebody asks for it. A frame no entry names has no click to
wait for, so that answer lets it go.
"""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import Future
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.kept_frame import KeptFrame

__all__ = ["OwnedFrames"]

_SHOW_WAIT = 2.0


@final
class OwnedFrames:
    """``frame id → generation`` for each frame this owner holds."""

    _held: dict[str, FrameGeneration]
    _ended: set[tuple[str, FrameGeneration]]
    _entries: dict[str, str]  # menu callback id -> the frame a click on it asks for
    _pending: dict[str, set[Future[None]]]
    _lock: threading.Lock
    _reshow: set[str]
    __slots__ = ("_ended", "_entries", "_held", "_lock", "_pending", "_reshow")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = {}
        self._reshow = set()
        self._ended = set()
        self._entries = {}
        self._pending = {}
        self._lock = threading.Lock()
        return self

    @contextmanager
    def showing(self, frame_id: str) -> Generator[None]:
        """Cover the REST write through publication of its generation, even on error."""
        done: Future[None] = Future()
        with self._lock:
            self._pending.setdefault(frame_id, set()).add(done)
        try:
            yield
        finally:
            with self._lock:
                pending = self._pending[frame_id]
                pending.remove(done)
                if not pending:
                    del self._pending[frame_id]
            done.set_result(None)

    def remember(self, frame_id: str, generation: FrameGeneration) -> None:
        """Hold ``generation`` for ``frame_id`` unless a later one of its boot is held.

        A generation from another Hub boot replaces the one held: the Hub restarted,
        and what the owner held belongs to a frame the Hub no longer has.
        """
        with self._lock:
            kept = self._held.get(frame_id)
            if kept is None or not kept.supersedes(generation):
                self._held[frame_id] = generation
                self._reshow.discard(frame_id)

    def adopt(self, kept: Iterable[KeptFrame]) -> None:
        """Hold each frame the Hub kept at its live generation.

        What the owner already holds stays: an older generation of the same boot
        only ever makes it skip a stale end, which is correct whatever the Hub kept.
        """
        for frame in kept:
            self.remember(frame.frame_id, frame.generation)

    def cleared_all(self) -> None:
        """Let go of every frame: the owner removed all its scenes."""
        with self._lock:
            self._held.clear()
            self._reshow.clear()

    def refused(self, frame_id: str) -> None:
        """Let go of a frame the Hub holds nothing for, unless an entry names it."""
        if frame_id not in self._entries.values():
            self.forget(frame_id)

    def bind_entry(self, callback_id: str, frame_id: str | None) -> None:
        """Note the frame a click on ``callback_id`` asks for; None names no frame."""
        if frame_id is None:
            self._entries.pop(callback_id, None)
        else:
            self._entries[callback_id] = frame_id

    def entry_frame(self, callback_id: str) -> str | None:
        """Look up a click's target without requesting a new showing yet."""
        return self._entries.get(callback_id)

    def click(self, callback_id: str) -> tuple[str, ...]:
        """Request a new show without losing the last confirmed generation."""
        frame_id = self.entry_frame(callback_id)
        if frame_id is None:
            return ()
        with self._lock:
            self._reshow.add(frame_id)
        return (frame_id,)

    def holds(self, frame_id: str) -> bool:
        """Return whether this owner holds a showing of ``frame_id``."""
        with self._lock:
            return frame_id in self._held and frame_id not in self._reshow

    def ended(self, frame_id: str, generation: FrameGeneration) -> bool:
        """Retire this showing and say whether its buffered content can be dropped."""
        with self._lock:
            self._ended.add((frame_id, generation))
            held = self._held.get(frame_id)
            if held is not None and held != generation:
                return False
            self._held.pop(frame_id, None)
            self._reshow.discard(frame_id)
            return frame_id not in self._pending

    def forget(self, frame_id: str) -> None:
        """Stop holding ``frame_id``, so the owner's next scene for it is a show."""
        with self._lock:
            self._held.pop(frame_id, None)
            self._reshow.discard(frame_id)

    async def replaced(self, frame_id: str, generation: FrameGeneration) -> bool:
        """Return whether this showing needs no end: replaced, or already ended.

        The owner holds a later showing of ``frame_id``'s boot, or ended this one
        earlier in this process.
        """
        async with asyncio.timeout(_SHOW_WAIT):
            while True:
                with self._lock:
                    held = self._held.get(frame_id)
                    if held is not None and held.supersedes(generation):
                        self._ended.add((frame_id, generation))
                    if (frame_id, generation) in self._ended:
                        return True
                    pending = self._pending.get(frame_id)
                    if not pending:
                        return False
                    done = next(iter(pending))
                # A cancelled listener must not cancel the REST worker's completion.
                await asyncio.shield(asyncio.wrap_future(done))
