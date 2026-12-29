"""TypingTarget -- whether typing would reach a widget in the frame being painted."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import imgui

from punt_lux.display.keys.key_claims import KeyClaims

if TYPE_CHECKING:
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TypingReach", "TypingTarget"]


@dataclasses.dataclass(frozen=True, slots=True)
class TypingReach:
    """Where typing would go this pass, as the layout worked it out."""

    # PY-TS-14 OK: none while nothing reads keys, or something else holds them
    owner: HubScopedKey | None = None
    is_app_active: bool = True


@final
class TypingTarget:
    """What the layout last said about the frame whose window just began.

    A frame's content is painted right after its window begins, so a widget
    inside it asks here without knowing which frame holds it.
    """

    __slots__ = ("_is_app_active", "_is_current")

    _is_app_active: bool
    _is_current: bool

    def __new__(cls) -> Self:
        """Build a record with no frame begun."""
        self = super().__new__(cls)
        self._is_app_active = True
        self._is_current = False
        return self

    @classmethod
    def shared(cls) -> TypingTarget:
        """Return the Display's one record."""
        return _SHARED

    def begun(self, reach: TypingReach, frame: HubScopedKey) -> None:
        """Record that ``frame``'s window has just begun, under ``reach``."""
        self._is_app_active = reach.is_app_active
        self._is_current = reach.owner == frame

    def reaches(self, *, focused: bool) -> bool:
        """Return whether typing would reach a widget with or without focus."""
        return self._is_app_active and (focused or self._is_current)

    def takes_next_key(self, *, focused: bool, hovered: bool) -> bool:
        """Return whether a key typed after this frame would go to a widget.

        Not one typing reaches only until this frame ends, because a click has
        just landed elsewhere, nor one whose keys the Display has claimed.
        """
        is_leaving = imgui.is_mouse_clicked(imgui.MouseButton_.left) and not hovered
        is_kept = is_leaving or KeyClaims.shared().any_claimed
        return self.reaches(focused=focused) and not is_kept


_SHARED = TypingTarget()
