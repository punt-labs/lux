"""The Display's record of which popups it opened, and what became of each."""

from __future__ import annotations

from dataclasses import dataclass, replace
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


@dataclass(frozen=True, slots=True)
class _Showing:
    """What was opened: the ImGui level and id, and the Hub's showing number."""

    level: int
    popup_id: int
    generation: int


@final
class PopupSlot:
    """One popup element's state and what a dismissal of it must tell the Hub."""

    _scene: HubScopedKey
    _state: PopupState
    _showing: _Showing
    _seen: int
    _report: Callable[[HubScopedKey], None]
    __slots__ = ("_report", "_scene", "_seen", "_showing", "_state")

    def __new__(cls, scene: HubScopedKey) -> Self:
        self = super().__new__(cls)
        self._scene = scene
        self._state = PopupState.NONE
        self._showing = _Showing(0, 0, 0)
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
        return self._showing.level

    @property
    def popup_id(self) -> int:
        """Return the ImGui id the popup was opened under."""
        return self._showing.popup_id

    @property
    def seen(self) -> int:
        """Return the last frame in which the popup's element was rendered."""
        return self._seen

    @property
    def generation(self) -> int:
        """Return the showing the popup was last rendered as."""
        return self._showing.generation

    def show(
        self,
        level: int,
        popup_id: int,
        frame: int,
        report: Callable[[HubScopedKey], None],
        generation: int,
    ) -> None:
        """Record that the popup, showing ``generation``, was opened at ``level``."""
        self._state = PopupState.SHOWN
        self._showing = _Showing(level, popup_id, generation)
        self.refresh(frame, report, generation)

    def refresh(
        self, frame: int, report: Callable[[HubScopedKey], None], generation: int
    ) -> None:
        """Record that the element, showing ``generation``, rendered in ``frame``.

        A close in flight stays tied to the showing it reported, so a refresh of
        a closing slot is never made.
        """
        self._seen = frame
        self._report = report
        self._showing = replace(self._showing, generation=generation)

    def is_closing(self, generation: int | None) -> bool:
        """Return whether the dismissal of showing ``generation`` is in flight.

        A ``generation`` of ``None`` matches any showing.
        """
        return self._state is PopupState.CLOSING and generation in (
            None,
            self._showing.generation,
        )

    def wait(self) -> None:
        """Mark the popup as wanting to open again once its level is free."""
        self._state = PopupState.WAIT

    def close(self) -> None:
        """Mark the popup dismissed and tell its scene's Hub, exactly once."""
        self._state = PopupState.CLOSING
        self._report(self._scene)


def _no_report(scene: HubScopedKey) -> None:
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
        return self._slots.setdefault((scene, element_id), PopupSlot(scene))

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

    @staticmethod
    def _at(
        key: tuple[HubScopedKey, str], where: tuple[str, str], hub_token: str | None
    ) -> bool:
        """Return whether a slot key is the scene id and element id ``where``."""
        scene, eid = key
        return (scene.local, eid) == where and (
            hub_token is None or scene.hub.wire_token == hub_token
        )

    @staticmethod
    def _is_closing(
        slot: PopupSlot,
        key: tuple[HubScopedKey, str],
        want: tuple[str, str, int | None],
        hub_token: str | None,
    ) -> bool:
        """Return whether ``slot`` is closing ``want``: scene id, element id, showing.

        A showing of ``None`` and a ``hub_token`` of ``None`` each match any.
        """
        return slot.is_closing(want[2]) and PopupLedger._at(key, want[:2], hub_token)

    def closing(self, scene_id: str, element_id: str) -> int:
        """Return how many Hubs' popups of that scene and id are closing."""
        want = (scene_id, element_id, None)
        return sum(
            self._is_closing(slot, key, want, None) for key, slot in self._slots.items()
        )

    def reopen(
        self,
        scene_id: str,
        element_id: str,
        hub_token: str | None,  # PY-TS-14: None = the lost close's Hub is unknown
        generation: int,
    ) -> int:
        """Give back the popup whose close of showing ``generation`` was lost.

        Only a closing slot of that scene, id and showing is given back, so a
        newer showing's own close is left alone. With the Hub's token known, only
        its scene's popup matches, whether or not that Hub is still connected.
        Without one, a single match is unambiguous; two Hubs' matches are left
        shut, since neither can be told to be the lost one, and the caller is
        told the count to report. Return the number of
        slots that matched.
        """
        want = (scene_id, element_id, generation)
        matched = [
            slot
            for key, slot in self._slots.items()
            if self._is_closing(slot, key, want, hub_token)
        ]
        if len(matched) == 1:
            matched[0].wait()
        return len(matched)
