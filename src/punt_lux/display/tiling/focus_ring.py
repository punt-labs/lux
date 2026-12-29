"""FocusRing -- which frame is selected, and the order frames were selected in."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FocusRing"]


class FocusRing:
    """Own the selected frame and the most-recent-first history of selections.

    Knows no geometry. The selected frame is the one a new frame splits and the
    Lux chords act on; the input owner is where typed keys go.
    """

    # Passes in which a new window may still be found under the pointer: ImGui
    # hovers a window the pass after it begins, two after when it sizes itself.
    _LANDING: ClassVar[int] = 3

    _history: list[HubScopedKey]
    # Frames the person has not chosen, each with the landing passes it has left.
    _unchosen: dict[HubScopedKey, int]
    __slots__ = ("_history", "_unchosen")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._history = []
        self._unchosen = {}
        return self

    @property
    def history(self) -> tuple[HubScopedKey, ...]:
        """Return the frames, most recently selected first."""
        return tuple(self._history)

    def select(self, frame: HubScopedKey) -> None:
        """Make ``frame`` the selected frame and the most recent in the history."""
        self.forget(frame)
        self._history.insert(0, frame)

    def forget(self, frame: HubScopedKey) -> None:
        """Drop ``frame``; selection falls to the most recent survivor."""
        self._unchosen.pop(frame, None)
        if frame in self._history:
            self._history.remove(frame)

    def admit_unchosen(self, frame: HubScopedKey) -> None:
        """Add a new ``frame`` behind the others, to take no keys until chosen."""
        self.defer(frame)
        self._unchosen[frame] = self._LANDING

    def is_unchosen(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` arrived quietly and has not been chosen."""
        return frame in self._unchosen

    def is_landing(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` is so new that a still pointer may claim it."""
        return self._unchosen.get(frame, 0) > 0

    def next_pass(self) -> None:
        """Count one pass off every new window's landing."""
        for frame, left in self._unchosen.items():
            self._unchosen[frame] = max(0, left - 1)

    def defer(self, frame: HubScopedKey) -> None:
        """Make ``frame`` the least recent, so it takes the selection from none."""
        self.forget(frame)
        self._history.append(frame)

    def inherit(
        self,
        before: Sequence[HubScopedKey],
        successions: Iterable[tuple[HubScopedKey, HubScopedKey]],
    ) -> None:
        """Give each successor the place its predecessor had in ``before``."""
        order = list(before)
        for old, new in successions:
            if old in order:
                order[order.index(old)] = new
                if new in self._history:
                    self._reseat(new, order)

    def _reseat(self, frame: HubScopedKey, order: list[HubScopedKey]) -> None:
        """Put ``frame`` back ahead of whatever followed it in ``order``."""
        self._history.remove(frame)
        later = order[order.index(frame) + 1 :]
        kept = (self._history.index(f) for f in later if f in self._history)
        self._history.insert(next(kept, len(self._history)), frame)

    def most_recent(self, candidates: Iterable[HubScopedKey]) -> HubScopedKey:
        """Return the candidate selected most recently; never-selected ones come last.

        Raises:
            ValueError: ``candidates`` is empty.
        """
        wanted = list(candidates)
        if not wanted:
            msg = "no candidates to choose between"
            raise ValueError(msg)
        ranked = [f for f in self._history if f in wanted]
        return ranked[0] if ranked else wanted[0]

    def input_owner(
        self, accepts: Callable[[HubScopedKey], bool]
    ) -> HubScopedKey | None:  # PY-TS-14 OK: no frame accepts keyboard input
        """Return the most recently selected frame that accepts keyboard input.

        The selected frame is the owner when it accepts; otherwise typing goes
        on to the latest earlier selection that does.
        """
        return next((f for f in self._history if accepts(f)), None)

    def pointer_over(
        self,
        frame: HubScopedKey,
        *,
        moved: bool,
        button_held: bool,
        popup_open: bool,
    ) -> bool:
        """Select ``frame`` when the pointer moved over it; return whether it did.

        A stationary pointer never reclaims selection after a key moved it, and
        none is taken while a button is held or a popup is open. A window that
        just landed under a still pointer counts as one the pointer moved over.
        """
        if not (moved or self.is_landing(frame)) or button_held or popup_open:
            return False
        self.select(frame)
        return True
