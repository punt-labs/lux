"""The live Dear ImGui context, which every paint-path reader may assume exists."""

from __future__ import annotations

from typing import Self, cast, final

from imgui_bundle import imgui

__all__ = ["LiveContext"]


@final
class LiveContext:
    """The current ImGui context's internal state, read during a frame.

    imgui-bundle 1.93 types ``get_current_context()`` as optional. Painting runs
    inside a frame, so a missing context is a programming error, raised here once
    rather than checked at every reader.
    """

    __slots__ = ("_context",)

    _context: imgui.internal.Context

    def __new__(cls) -> Self:
        context = imgui.get_current_context()
        if context is None:
            msg = "no ImGui context is current"
            raise RuntimeError(msg)
        self = super().__new__(cls)
        self._context = context
        return self

    @property
    def windows(self) -> list[imgui.internal.Window]:
        """Every window ImGui has created in this context."""
        return list(self._context.windows)

    @property
    def current_window(self) -> imgui.internal.Window:
        """The window being built right now."""
        # The binding yields None outside a frame, though the stub says Window.
        window = cast("imgui.internal.Window | None", self._context.current_window)
        if window is None:
            msg = "no ImGui window is being built"
            raise RuntimeError(msg)
        return window

    @property
    def focused_window(self) -> imgui.internal.Window | None:
        # absence is the contract: no window may have the focus.
        return cast("imgui.internal.Window | None", self._context.nav_window)

    @property
    def focus_is_on_root_of_current(self) -> bool:
        """Whether keyboard focus sits on the root window of the one being built.

        True when the focus went to a window as a whole, and not to a child of it:
        a child that wants the keys then claims them for itself.
        """
        window = self.current_window
        focused = self.focused_window
        return focused is not None and focused == window.root_window

    @property
    def is_fitting_content(self) -> bool:
        """Whether the window being built is sizing itself to its content."""
        window = self.current_window
        always = int(imgui.WindowFlags_.always_auto_resize.value)
        return window.auto_fit_frames_x > 0 or bool(window.flags & always)

    @property
    def room_to_grow(self) -> float:
        """Return the width content at the cursor may take in a fitting window.

        Inside a table that is the cell's width. Elsewhere it runs to the width
        of the screen's work area, past which no window is fitted.
        """
        if self.is_in_table:
            return imgui.get_content_region_avail().x
        window = self.current_window.root_window
        # ImGui fits no window wider than the work area less its safe margin.
        safe = imgui.get_style().display_safe_area_padding.x
        widest = imgui.get_main_viewport().work_size.x - 2.0 * safe
        used = imgui.get_cursor_screen_pos().x - window.pos.x
        # A one-off fitting pass starts at a tiny size, whose scrollbar is not
        # one the fitted window keeps.
        bar = 0.0 if window.auto_fit_frames_x > 0 else window.scrollbar_sizes.x
        margin = imgui.get_style().window_padding.x + bar
        return widest - used - margin

    @property
    def is_in_tile(self) -> bool:
        """Whether the layout, not its content, sizes the window being built."""
        flags = imgui.WindowFlags_
        fixed = flags.no_move.value | flags.no_resize.value | flags.no_title_bar.value
        return self.current_window.root_window.flags & fixed == fixed

    @property
    def hovered_window(self) -> imgui.internal.Window | None:
        # absence is the contract: the pointer may be over no window.
        return self._context.hovered_window

    @property
    def hovered_id(self) -> int:
        """The id of the item under the pointer, 0 for none."""
        return self._context.hovered_id

    @property
    def open_popup_depth(self) -> int:
        """How many popups are open."""
        return len(self._context.open_popup_stack)

    @property
    def open_popup_ids(self) -> list[int]:
        """The ids of the open popups, outermost first."""
        return [popup.popup_id for popup in self._context.open_popup_stack]

    @property
    def begin_popup_depth(self) -> int:
        """How many popups are being built, one per nested ``begin_popup``."""
        return len(self._context.begin_popup_stack)

    @property
    def is_in_table(self) -> bool:
        """Whether a table is being built."""
        return bool(self._context.current_table)
