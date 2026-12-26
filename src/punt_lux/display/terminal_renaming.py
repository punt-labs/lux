"""TerminalRenaming -- once a pass, open, draw and settle a terminal's name field.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.terminal_name_box import TerminalNameBox
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.tile_action import RenameTerminal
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
        """Call after the frames: a double-click opens the field, then it paints."""
        naming = self._layout.editing.terminal
        box = TerminalNameBox(imgui, placement.theme)
        frames = {HubScopedKey(f.hub, f.frame_id): f for f in placement.frames}
        if naming.edit is None:
            self._open_on_double_click(imgui, box, addressing, placement)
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

    def _open_on_double_click(
        self,
        imgui: Any,
        box: TerminalNameBox,
        addressing: AddressRendering,
        placement: WindowPlacement,
    ) -> None:
        """Select the tile whose name was double-clicked and open its field."""
        key = self._double_clicked(imgui, box, addressing, placement)
        if key is not None:
            self._layout.select(key)
            self._layout.apply(RenameTerminal())

    def _double_clicked(
        self,
        imgui: Any,
        box: TerminalNameBox,
        addressing: AddressRendering,
        placement: WindowPlacement,
    ) -> HubScopedKey | None:  # PY-TS-14 OK: None is no tile's name double-clicked
        """Return the tile whose name was just double-clicked.

        Every tile is tested: a name straddles its tile's top edge, so a click
        on its upper half lands on no tile and has selected nothing.
        """
        if not placement.shows_names:
            return None
        if not imgui.is_mouse_double_clicked(imgui.MouseButton_.left):
            return None
        frames = {HubScopedKey(f.hub, f.frame_id): f for f in placement.frames}
        find = imgui.internal.find_window_by_name
        windows = {
            k: find(addressing.frame_window_label(f)).id_ for k, f in frames.items()
        }
        for key, frame in frames.items():
            if self._layout.placement(key).mode not in (Mode.TILED, Mode.FULLSCREEN):
                continue
            title = addressing.frame_title(frame)
            label = addressing.frame_window_label(frame)
            place = box.place(frame, title, label, is_tile=True)
            others = frozenset(i for k, i in windows.items() if k != key)
            if box.is_double_clicked(place, others):
                return key
        return None
