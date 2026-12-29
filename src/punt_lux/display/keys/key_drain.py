"""KeyDrain -- keep the Display's own key presses from the focused terminal."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, Self, final

from imgui_bundle import imgui

from punt_lux.display.terminal.keymap import KEYMAP

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.display.keys.key_claims import KeyClaims

__all__ = ["DrainedPanel", "KeyDrain"]


class DrainedPanel(Protocol):
    """A panel whose keys a terminal must not read the tail of."""

    @property
    def is_open(self) -> bool:
        """Return whether the panel is showing."""
        ...

    @property
    def has_focus(self) -> bool:
        """Return whether the panel reads the keyboard."""
        ...

    @property
    def is_awaiting_release(self) -> bool:
        """Return whether the panel has acted and waits for the key to come up."""
        ...


@final
class KeyDrain:
    """Withhold from terminals the keys a chord or a panel took, until they are up.

    Both act on the press. Its repeats and release arrive on later frames,
    when the panel may be gone or a new terminal may have taken focus. Only the
    keys down at that moment are withheld, so typing that follows gets through.
    """

    _panel: DrainedPanel
    _claims: KeyClaims
    _held: frozenset[int]
    _was_open: bool
    _was_awaiting: bool
    _is_taken: bool
    __slots__ = (
        "_claims",
        "_held",
        "_is_taken",
        "_panel",
        "_was_awaiting",
        "_was_open",
    )

    def __new__(cls, panel: DrainedPanel, claims: KeyClaims) -> Self:
        self = super().__new__(cls)
        self._panel = panel
        self._claims = claims
        self._held = frozenset()
        self._was_open = False
        self._was_awaiting = False
        self._is_taken = False
        return self

    def take(self) -> None:
        """Withhold the keys now down, for a press that may open no panel."""
        self._is_taken = True

    def run(self) -> None:
        """Withhold this frame's share; call after the dispatch, before the tiles."""
        if self._has_begun():
            self._held |= self._down(KEYMAP)
        self._held = self._down(self._held)
        self._claims.withhold(self._held)

    def _has_begun(self) -> bool:
        """Return whether the panel has just acted, and note how it stands."""
        is_open = self._panel.is_open
        awaiting = self._panel.is_awaiting_release
        # A panel that waited for its key has already had it withheld.
        closed = self._was_open and not is_open and not self._was_awaiting
        begun = self._is_taken or closed or (awaiting and not self._was_awaiting)
        self._was_open = is_open
        self._was_awaiting = awaiting
        self._is_taken = False
        return begun

    @staticmethod
    def _down(keys: Iterable[int]) -> frozenset[int]:
        """Return those of ``keys`` that are down, or came up this frame."""
        return frozenset(
            key
            for key in keys
            if imgui.is_key_down(imgui.Key(key))
            or imgui.is_key_released(imgui.Key(key))
        )
