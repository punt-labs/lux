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

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.messages.kept_frame import KeptFrame

__all__ = ["OwnedFrames"]


@final
class OwnedFrames:
    """``frame id → generation`` for each frame this owner holds."""

    _held: dict[str, FrameGeneration]
    _ended: set[tuple[str, FrameGeneration]]
    _entries: dict[str, str]  # menu callback id -> the frame a click on it asks for
    __slots__ = ("_ended", "_entries", "_held")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._held = {}
        self._ended = set()
        self._entries = {}
        return self

    def remember(self, frame_id: str, generation: FrameGeneration) -> None:
        """Hold ``generation`` for ``frame_id`` unless a later one of its boot is held.

        A generation from another Hub boot replaces the one held: the Hub restarted,
        and what the owner held belongs to a frame the Hub no longer has.
        """
        kept = self._held.get(frame_id)
        if kept is None or not kept.supersedes(generation):
            self._held[frame_id] = generation

    def adopt(self, kept: Iterable[KeptFrame]) -> None:
        """Hold each frame the Hub kept at its live generation.

        What the owner already holds stays: an older generation of the same boot
        only ever makes it skip a stale end, which is correct whatever the Hub kept.
        """
        for frame in kept:
            self.remember(frame.frame_id, frame.generation)

    def cleared_all(self) -> None:
        """Let go of every frame: the owner removed all its scenes."""
        self._held.clear()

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

    def click(self, callback_id: str) -> tuple[str, ...]:
        """Let go of the frame a click asks for; return it, or nothing if none."""
        frame_id = self._entries.get(callback_id)
        if frame_id is None:
            return ()
        self.forget(frame_id)
        return (frame_id,)

    def holds(self, frame_id: str) -> bool:
        """Return whether this owner holds a showing of ``frame_id``."""
        return frame_id in self._held

    def ended(self, frame_id: str, generation: FrameGeneration) -> None:
        """Note that the end handler ran for this showing, so it never runs again.

        The frame is no longer held: the owner's next scene for it is a new show.
        """
        self._ended.add((frame_id, generation))
        if self._held.get(frame_id) == generation:
            del self._held[frame_id]

    def forget(self, frame_id: str) -> None:
        """Stop holding ``frame_id``, so the owner's next scene for it is a show."""
        self._held.pop(frame_id, None)

    def replaced(self, frame_id: str, generation: FrameGeneration) -> bool:
        """Return whether this showing needs no end: replaced, or already ended.

        The owner holds a later showing of ``frame_id``'s boot, or ended this one
        earlier in this process.
        """
        held = self._held.get(frame_id)
        return (frame_id, generation) in self._ended or (
            held is not None and held.supersedes(generation)
        )
