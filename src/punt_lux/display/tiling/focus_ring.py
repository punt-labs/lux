"""FocusRing -- which frame is selected, and the order frames were selected in."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FocusRing"]


class FocusRing:
    """Own the selected frame and the most-recent-first history of selections.

    Knows no geometry. The selected frame is the one a new frame splits and the
    Lux chords act on; the input owner is where typed keys go.
    """

    _history: list[HubScopedKey]
    __slots__ = ("_history",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._history = []
        return self

    @property
    def selected(self) -> HubScopedKey | None:  # PY-TS-14 OK: no frames, no selection
        """Return the selected frame, or ``None`` when no frame exists."""
        return self._history[0] if self._history else None

    @property
    def history(self) -> tuple[HubScopedKey, ...]:
        """Return the frames, most recently selected first."""
        return tuple(self._history)

    def select(self, frame: HubScopedKey) -> None:
        """Make ``frame`` the selected frame and the most recent in the history."""
        if frame in self._history:
            self._history.remove(frame)
        self._history.insert(0, frame)

    def forget(self, frame: HubScopedKey) -> None:
        """Drop ``frame``; selection falls to the most recent survivor."""
        if frame in self._history:
            self._history.remove(frame)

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
        none is taken while a button is held or a popup is open.
        """
        if not moved or button_held or popup_open:
            return False
        self.select(frame)
        return True
