"""TileNames -- the names on the tiles: what is under the pointer, what a click does.

A name straddles its tile's top edge, so its upper half lies outside the tile's
window. It belongs to the tile all the same.

``imgui`` is typed ``Any``: imgui_bundle ships no type stubs.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.terminal_name_box import TerminalNameBox
from punt_lux.display.terminal_renaming import TerminalRenaming
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.tile_action import RenameTerminal
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.tiling.tile_layout import TileLayout
    from punt_lux.display.window_placement import WindowPlacement

__all__ = ["TileNames"]


@final
class TileNames:
    """Own the hit test on tile names, over what the last pass painted."""

    _layout: TileLayout
    _renaming: TerminalRenaming
    # PY-TS-14 OK: None is nothing painted yet
    _painted: tuple[AddressRendering, WindowPlacement] | None
    __slots__ = ("_layout", "_painted", "_renaming")

    def __new__(cls, layout: TileLayout) -> Self:
        self = super().__new__(cls)
        self._layout = layout
        self._renaming = TerminalRenaming(layout)
        self._painted = None
        return self

    def under(
        self, imgui: Any
    ) -> HubScopedKey | None:  # PY-TS-14 OK: None is no tile's name under the pointer
        """Return the tile whose name the pointer is on.

        A frame, popup or widget over the name has the pointer instead.
        """
        if self._painted is None or not self._painted[1].shows_names:
            return None
        addressing, placement = self._painted
        box = TerminalNameBox(imgui, placement.theme)
        find = imgui.internal.find_window_by_name
        frames = {HubScopedKey(f.hub, f.frame_id): f for f in placement.frames}
        windows = {
            k: find(addressing.frame_window_label(f)).id_ for k, f in frames.items()
        }
        for key, frame in frames.items():
            if placement.of(frame).mode not in (Mode.TILED, Mode.FULLSCREEN):
                continue
            title = addressing.frame_title(frame)
            label = addressing.frame_window_label(frame)
            place = box.place(frame, title, label, is_tile=True)
            others = frozenset(i for k, i in windows.items() if k != key)
            is_selected = key == placement.selected
            if box.is_under_pointer(place, others, is_selected=is_selected):
                return key
        return None

    def render(
        self, imgui: Any, addressing: AddressRendering, placement: WindowPlacement
    ) -> bool:
        """Call after the frames: act on a click on a name, then paint the field.

        Returns whether a click selected a tile by its name, which leaves ImGui's
        keyboard focus behind when it fell outside the tile's window.
        """
        self._painted = (addressing, placement)
        is_clicked = self._click(imgui)
        self._renaming.render(imgui, addressing, placement)
        return is_clicked

    def _click(self, imgui: Any) -> bool:
        """Select the clicked name's tile; a double-click opens its field."""
        if not imgui.is_mouse_clicked(imgui.MouseButton_.left):
            return False
        if (key := self.under(imgui)) is None:
            return False
        self._layout.select(key)
        if imgui.is_mouse_double_clicked(imgui.MouseButton_.left):
            self._layout.apply(RenameTerminal())
        return True
