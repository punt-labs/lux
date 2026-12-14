"""The Display's record of which popups it opened, and what became of each."""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["PopupLedger", "PopupSlot", "PopupState"]


class PopupState(Enum):
    """Where one popup element is in its life on the Display."""

    NONE = "none"  # not opened, or its close was answered
    WAIT = "wait"  # wants to be open; another popup holds its level
    SHOWN = "shown"  # opened by the arbiter and expected in ImGui's stack
    CLOSING = "closing"  # the user dismissed it; the Hub has not yet answered


@final
class PopupSlot:
    """One popup element's state and what a dismissal of it must tell the Hub."""

    _state: PopupState
    _level: int
    _popup_id: int
    _seen: int
    _report: Callable[[], None]
    __slots__ = ("_level", "_popup_id", "_report", "_seen", "_state")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._state = PopupState.NONE
        self._level = 0
        self._popup_id = 0
        self._seen = 0
        self._report = _no_report
        return self

    @property
    def state(self) -> PopupState:
        """Return where the popup is in its life."""
        return self._state

    @property
    def level(self) -> int:
        """Return the ImGui popup-stack level the popup was opened at."""
        return self._level

    @property
    def popup_id(self) -> int:
        """Return the ImGui id the popup was opened under."""
        return self._popup_id

    @property
    def seen(self) -> int:
        """Return the last frame in which the popup's element was rendered."""
        return self._seen

    def show(
        self, level: int, popup_id: int, frame: int, report: Callable[[], None]
    ) -> None:
        """Record that the popup was opened at ``level`` in ``frame``."""
        self._state = PopupState.SHOWN
        self._level = level
        self._popup_id = popup_id
        self.refresh(frame, report)

    def refresh(self, frame: int, report: Callable[[], None]) -> None:
        """Record that the popup's element was rendered in ``frame``."""
        self._seen = frame
        self._report = report

    def wait(self) -> None:
        """Mark the popup as wanting to open again once its level is free."""
        self._state = PopupState.WAIT

    def close(self) -> None:
        """Mark the popup dismissed and tell the Hub, exactly once."""
        self._state = PopupState.CLOSING
        self._report()


def _no_report() -> None:
    """Stand in for the report of a popup nobody has opened yet."""


@final
class PopupLedger:
    """Every popup element's slot, keyed by its scene and its element id.

    ``retire`` runs on every path that takes an element out of the replica, so a
    popup shown again under the same id starts a new life instead of inheriting
    the last one's state.
    """

    _slots: dict[tuple[HubScopedKey, str], PopupSlot]
    __slots__ = ("_slots",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._slots = {}
        return self

    def slot(self, scene: HubScopedKey, element_id: str) -> PopupSlot:
        """Return the slot of ``element_id`` in ``scene``, creating it empty."""
        return self._slots.setdefault((scene, element_id), PopupSlot())

    def forget(self, scene: HubScopedKey, element_id: str) -> None:
        """Drop one element's slot: the Hub answered, or the element is gone."""
        self._slots.pop((scene, element_id), None)

    def retire(self, scene: HubScopedKey, element_ids: Iterable[str]) -> None:
        """Drop the slots of elements that left ``scene``."""
        for element_id in element_ids:
            self.forget(scene, element_id)

    def retire_scene(self, scene: HubScopedKey) -> None:
        """Drop every slot of a scene that left the replica."""
        self._slots = {k: s for k, s in self._slots.items() if k[0] != scene}

    def clear(self) -> None:
        """Drop every slot."""
        self._slots = {}

    def shown(self) -> list[PopupSlot]:
        """Return the slots expected in ImGui's stack, lowest level first."""
        shown = (s for s in self._slots.values() if s.state is PopupState.SHOWN)
        return sorted(shown, key=lambda s: s.level)

    def displace(self, level: int, keep: PopupSlot) -> None:
        """Mark every shown popup at ``level`` or above, but ``keep``, as waiting.

        ImGui closes a level and everything above it when another popup opens
        there, so the popups it closed are known at the moment of opening.
        """
        for slot in self.shown():
            if slot is not keep and slot.level >= level:
                slot.wait()

    def reopen(self, scene_id: str, element_id: str) -> None:
        """Give up a dismissal that never reached the Hub, in any Hub's ``scene_id``."""
        for (scene, eid), slot in self._slots.items():
            if (
                eid == element_id
                and scene.local == scene_id
                and slot.state is PopupState.CLOSING
            ):
                slot.wait()
