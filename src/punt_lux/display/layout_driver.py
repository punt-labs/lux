"""LayoutDriver -- reads the pointer and popups from ImGui for the tile layout."""

from __future__ import annotations

from string import ascii_lowercase
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.tiling.placement import Mode
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame
    from punt_lux.display.tiling.tile_layout import TileLayout

__all__ = ["LayoutDriver"]


@final
class LayoutDriver:
    """Read the pointer and popups from ImGui to steer the layout's selection."""

    _CLAIM_PASSES: ClassVar[int] = 2

    _layout: TileLayout
    _claimed: tuple[HubScopedKey | None, HubScopedKey | None]  # (owner, selected)
    _claims_left: int
    _selected: HubScopedKey | None  # PY-TS-14 OK: no frames, no selection
    _is_reclaiming: bool
    _was_naming: bool
    __slots__ = (
        "_claimed",
        "_claims_left",
        "_is_reclaiming",
        "_layout",
        "_selected",
        "_was_naming",
    )

    def __new__(cls, layout: TileLayout) -> Self:
        """Build a driver for ``layout``."""
        self = super().__new__(cls)
        self._layout = layout
        self._claimed = (None, None)
        self._claims_left = 0
        self._selected = None
        self._is_reclaiming = False
        self._was_naming = False
        return self

    def focus_for(
        self, imgui: Any, *, panel_held: bool = False
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is no focus to assert
        """Return the frame whose window must take ImGui focus this pass, if any.

        A newly selected frame takes it once when that does something, and waits
        while a popup is open. While a frame that cannot read keys is selected, the
        input owner holds it so typed keys still reach it. The owner claims it once
        when the owner or the selection changes, not on every pass: a claim lands on
        the clicked window's release frame and clears its active widget. It also
        waits while a button is down or was just released. When the selected frame
        leaves, the next one takes focus, unless ``panel_held`` says a panel had it.
        After ``reclaim`` the frame that reads the keys takes it, or the selected
        frame when none does. Nothing is claimed while a name field is open, and
        focus is reclaimed when a key closes it.
        """
        if self._note_naming(imgui) or self._popup_open(imgui):
            return None
        requested = self._layout.take_focus_request()
        reclaiming, self._is_reclaiming = self._is_reclaiming, False
        left = self._take_departure()
        if left and panel_held:
            self._settle_claim()
            return None
        if requested is not None and (left or self._wants_window_focus(requested)):
            return requested
        if reclaiming:
            return self._layout.input_owner or self._layout.selected
        return self._owner_claim(imgui)

    def _note_naming(self, imgui: Any) -> bool:
        """Return whether a name field is open, reclaiming focus as it closes.

        A click that closed it has put focus where the user wants it.
        """
        is_naming = self._layout.editing.is_naming
        if is_naming and not self._was_naming:
            self._is_reclaiming = False  # asked for before the field opened
        if self._was_naming and not is_naming:
            clicked = imgui.is_mouse_down(0) or imgui.is_mouse_released(0)
            self._is_reclaiming = self._is_reclaiming or not clicked
        self._was_naming = is_naming
        return is_naming

    def note_typing(self, imgui: Any) -> None:
        """Tell a layout still awaiting a frame that the user has typed."""
        if self._layout.is_awaiting and self._is_typing(imgui):
            self._layout.typed()

    def reclaim(self) -> None:
        """Ask for focus again: a click outside every frame has taken it."""
        self._is_reclaiming = True

    def _take_departure(self) -> bool:
        """Return whether the selected frame left since the last pass.

        ImGui then hands its focus to whatever is in front, such as a panel, so
        the next frame must take it, keys or no keys.
        """
        left = self._selected is not None and not self._layout.holds(self._selected)
        self._selected = self._layout.selected
        return left

    def _settle_claim(self) -> None:
        """Count the current owner and selection as claimed, with no passes left."""
        self._claimed = (self._layout.input_owner, self._layout.selected)
        self._claims_left = 0

    def _owner_claim(
        self, imgui: Any
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is no focus to assert
        """Claim focus for the input owner on the two passes after a change.

        Nothing is claimed untiled, or when the selected frame reads keys itself.
        The second pass lets a window ImGui focused on its own first appearance
        hand focus back.
        """
        owner = self._layout.input_owner
        if not self._layout.is_tiling or owner == self._layout.selected:
            self._settle_claim()
            return None
        key = (owner, self._layout.selected)
        if key != self._claimed:
            self._claimed = key
            self._claims_left = self._CLAIM_PASSES
        if (
            self._claims_left == 0
            or imgui.is_mouse_down(0)
            or imgui.is_mouse_released(0)
        ):
            return None
        self._claims_left -= 1
        return owner

    def select_under_pointer(self, frame: Frame, imgui: Any) -> None:
        """Select the hovered frame on a click, or when the pointer moved onto it."""
        key = HubScopedKey(frame.hub, frame.frame_id)
        if imgui.is_mouse_clicked(0):
            self._layout.select(key)
            return
        delta = imgui.get_io().mouse_delta
        self._layout.pointer_over(
            key,
            moved=bool(delta.x or delta.y),
            button_held=imgui.is_mouse_down(0),
            popup_open=self._popup_open(imgui),
        )

    def _wants_window_focus(self, frame: HubScopedKey) -> bool:
        """Return whether ImGui focus does anything for ``frame``.

        Tiles never overlap, so focus matters in a tile only as the keyboard's
        target; a floating, full-screen or untiled frame also needs it to come
        to the front.
        """
        if self._layout.placement(frame).mode is not Mode.TILED:
            return True
        return frame == self._layout.input_owner

    @staticmethod
    def _is_typing(imgui: Any) -> bool:
        """Return whether text, an editing key or a Ctrl letter arrived."""
        io = imgui.get_io()
        if len(io.input_queue_characters):
            return True
        key = imgui.Key
        editing = (
            key.enter,
            key.keypad_enter,
            key.tab,
            key.backspace,
            key.delete,
            key.escape,
            key.left_arrow,
            key.right_arrow,
            key.up_arrow,
            key.down_arrow,
            key.home,
            key.end,
            key.page_up,
            key.page_down,
        )
        letters = ascii_lowercase if io.key_ctrl else ""
        pressed = (*editing, *(getattr(key, letter) for letter in letters))
        return any(imgui.is_key_pressed(k) for k in pressed)

    @staticmethod
    def _popup_open(imgui: Any) -> bool:
        return bool(imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id.value))
