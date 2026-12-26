"""TerminalRenaming -- once a pass, draw and settle a terminal's name field.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.terminal_name_box import TerminalNameBox
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.tiling.tile_layout import TileLayout
    from punt_lux.display.window_placement import WindowPlacement

__all__ = ["TerminalRenaming"]


@final
class TerminalRenaming:
    """Tie the layout's open field to the frame that shows the name."""

    _layout: TileLayout
    __slots__ = ("_layout",)

    def __new__(cls, layout: TileLayout) -> Self:
        self = super().__new__(cls)
        self._layout = layout
        return self

    def render(
        self, imgui: Any, addressing: AddressRendering, placement: WindowPlacement
    ) -> None:
        """Call after the frames: paint the open field and settle it."""
        naming = self._layout.editing.terminal
        box = TerminalNameBox(imgui, placement.theme)
        frames = {HubScopedKey(f.hub, f.frame_id): f for f in placement.frames}
        if (edit := naming.edit) is None:
            return
        if (frame := frames.get(edit.frame)) is None:
            naming.cancel_name()
            return
        place = box.place(
            frame,
            addressing.frame_title(frame),
            addressing.frame_window_label(frame),
            is_tile=not placement.has_title_bar(frame),
        )
        box.paint(edit, place)
        naming.settle_name()
