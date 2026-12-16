"""Give back the display-side optimism of interactions that never reached a Hub."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.display.evicted_compensation import CompensationTable

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.evictions import Evictions
    from punt_lux.display.replica.popup_ledger import PopupLedger
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.wire.model import RemoteEventHandlerInvocation

logger = logging.getLogger(__name__)

__all__ = ["EvictionCompensator"]

_POPUP_CLOSES = frozenset({"modal_closed", "dialog_closed"})


class EvictionCompensator:
    """Revert what a lost interaction latched in the display's replica.

    A lost close gives its popup back in the Hub it named; every other kind gives
    up its widget-state slots through ``CompensationTable``.
    """

    _widget_state_for: Callable[[str, str | None], WidgetState | None]
    _popups: PopupLedger

    def __new__(
        cls,
        *,
        widget_state_for: Callable[[str, str | None], WidgetState | None],
        popups: PopupLedger,
    ) -> Self:
        self = super().__new__(cls)
        self._widget_state_for = widget_state_for
        self._popups = popups
        return self

    def compensate(self, evicted: Evictions) -> None:
        """Revert lost interactions unless a newer gesture superseded them."""
        for event in evicted.compensable:
            self._compensate_one(event)
        for event in evicted.superseded:
            self._note_left(event)

    def _note_left(self, event: RemoteEventHandlerInvocation) -> None:
        """Tell a superseded interaction's kind it left, owing no revert."""
        ws = (
            self._widget_state_for(event.scene_id, event.hub_token)
            if event.scene_id
            else None
        )
        if ws is not None:
            CompensationTable.for_kind(event.event_kind).left(ws, event)

    def _compensate_one(self, event: RemoteEventHandlerInvocation) -> None:
        """Revert the optimistic state for one lost interaction.

        A scene-less event (a menu click) and one whose scene is gone both have no latch
        to give up: it lives in per-scene widget state, so no scene means none.
        """
        if event.scene_id is None:
            return
        if event.event_kind in _POPUP_CLOSES:
            self._reopen_popup(event.scene_id, event)
        ws = self._widget_state_for(event.scene_id, event.hub_token)
        if ws is None:
            return
        CompensationTable.for_kind(event.event_kind).revert(ws, event)

    def _reopen_popup(self, scene_id: str, event: RemoteEventHandlerInvocation) -> None:
        """Give back the popup of a lost close, in the Hub it named; warn if none."""
        generation = event.value
        matched = (
            self._popups.reopen(scene_id, event.element_id, event.hub_token, generation)
            if isinstance(generation, int)
            else 0
        )
        closing = self._popups.closing(scene_id, event.element_id)
        if matched > 1 or (matched == 0 and closing > 0):
            logger.warning(
                "lost close of %s in scene %s: %d slots matched of %d closing "
                "(hub=%s, showing=%r)",
                event.element_id,
                scene_id,
                matched,
                closing,
                event.hub_token,
                generation,
            )
