"""FreeWindow -- where and how big a frame opens when the layout leaves it free."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any, ClassVar, final

from punt_lux.display.cascade_slot import CascadeSlot, WindowHold
from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.title_bar_floor import TitleBarFloor

if TYPE_CHECKING:
    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame
    from punt_lux.wire.model.geometry import Rect

__all__ = ["FreeWindow"]


@final
@dataclasses.dataclass(frozen=True, slots=True)
class FreeWindow:
    """The size, bounds and position Lux gives a window the layout does not pin.

    A frame opens at a cascade slot offset from the previous one, wholly inside
    ``work_area``, and stays there until the user moves or resizes it. A frame
    that declares no size opens at its content's size, capped at ``max_size``
    (it scrolls past that).
    """

    max_size: tuple[float, float]
    # Between the menu bar and the Room bar; empty leaves frames unbounded.
    work_area: Rect
    fits: ContentFits

    _FILL: ClassVar[float] = 0.75
    # Room left under a page-tall frame, so its bottom edge stays on screen.
    _PAGE_MARGIN: ClassVar[float] = 16.0
    # Title bar plus a couple of content lines, in title-bar heights.
    _MIN_BANDS: ClassVar[tuple[float, float]] = (8.0, 4.0)
    # A maximum no frame reaches, where only the minimum is wanted.
    _UNBOUNDED: ClassVar[float] = 1.0e9
    # What a content-fit window that opens anew is given for its first pass: ImGui
    # measures stretching widgets against the size the window has, so a window
    # that kept its old width fits to that width again unless it starts small.
    _SEED_SIZE: ClassVar[tuple[float, float]] = (1.0, 1.0)

    @classmethod
    def size_cap(
        cls,
        region: Any,  # imgui.ImVec2 -- imgui_bundle ships no type stubs
    ) -> tuple[float, float]:
        """Return the largest a frame opens within the content ``region``.

        At most ``_FILL`` of the region, never below a floor of 400 by 300.
        """
        return (
            max(400.0, region.x * cls._FILL),
            max(300.0, region.y * cls._FILL),
        )

    def place(self, frame: Frame, imgui: Any, title: str, *, is_again: bool) -> None:
        """Place a free frame at its cascade slot and declared or content size.

        A frame opening for the first time takes them on first use only; one freed
        after being a tile takes them once, always, since ImGui kept the tile's rect.

        Args:
            frame: The frame about to be painted.
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
            is_again: Whether the frame was a tile and is free again.
        """
        cond = (imgui.Cond_.always if is_again else imgui.Cond_.first_use_ever).value
        slot = self._slot(frame)
        width, height = slot.size(*FramePresentation.initial_size(frame, imgui))
        self._bound_fitted_size(frame, imgui, title, is_again=is_again)
        imgui.set_next_window_pos(slot.position(width, height), cond)
        imgui.set_next_window_size((width, height), cond)

    def opens_anew(self, frame: Frame, imgui: Any, mode: Mode) -> bool:
        """Return whether ``frame`` gets the first fit of a new window this pass.

        One that fits its content does when it is freed with no size of its own to
        return to, and when its size was taken in another font.

        Args:
            frame: The frame about to be painted, or being painted.
            imgui: The ImGui module, or its scripted stand-in.
            mode: How the layout places the frame; never a tile or full screen.
        """
        if mode is Mode.FREE_AGAIN:
            return FramePresentation.initial_size(frame, imgui) == (0.0, 0.0)
        return self.fits.is_outdated(frame)

    def seed(self, frame: Frame, imgui: Any, title: str) -> None:
        """Start a frame that opens anew small, leaving its position alone."""
        self._bound_fitted_size(frame, imgui, title, is_again=True)
        imgui.set_next_window_size(self._SEED_SIZE, imgui.Cond_.always.value)

    def keep(self, frame: Frame, imgui: Any, mode: Mode) -> None:
        """Fit a free or floating window to its content and hold it inside.

        Call right after ``begin``. A frame that opens anew was started small by
        ``seed``; it is given the one fitting pass a window that opens for the
        first time gets, and is not seen during it.

        Args:
            frame: The frame being painted.
            imgui: The ImGui module, or its scripted stand-in.
            mode: How the layout places the frame; never a tile or full screen.
        """
        window = imgui.internal.get_current_window()
        if self.opens_anew(frame, imgui, mode):
            window.auto_fit_frames_x = window.auto_fit_frames_y = 1
            window.auto_fit_only_grows = False
            window.hidden = True
            self.fits.begin_again(frame)
        else:
            self.fits.follow(frame, window, imgui)
        self._hold_inside(frame, imgui, mode)

    def max_height(self, frame: Frame) -> float:
        """Return the tallest a content-fit frame opens: a page reads top to bottom.

        A frame holding markdown may use the whole work area below its cascade
        slot; any other frame stops at ``max_size``. Neither passes the work
        area's own height.
        """
        slot = self._slot(frame)
        tallest = self.max_size[1]
        if FrameContents(frame.scenes.values()).holds_markdown:
            work_height = tallest / self._FILL
            tallest = max(tallest, work_height - slot.top - self._PAGE_MARGIN)
        return slot.size(self.max_size[0], tallest)[1]

    def _hold_inside(self, frame: Frame, imgui: Any, mode: Mode) -> None:
        """Keep a window Lux placed inside the work area."""
        if not self._slot(frame).is_bounded:
            return
        hold = WindowHold(imgui, self.work_area)
        if mode is Mode.FREE_AGAIN:
            hold.forget()
        if mode in (Mode.FREE, Mode.FREE_AGAIN):
            hold.keep_inside()
        else:
            hold.restored()

    def _slot(self, frame: Frame) -> CascadeSlot:
        return CascadeSlot(frame.cascade_index, self.work_area)

    def _bound_fitted_size(
        self, frame: Frame, imgui: Any, title: str, *, is_again: bool
    ) -> None:
        """Bound a frame that sizes to its content: its title below, ``max_size`` above.

        The floor keeps the whole title clear of the title bar's buttons when the
        content is tiny. A content-fit frame is also never narrower than a few
        title bars; past the cap it scrolls, and a title wider than the cap is
        cut short of the buttons. An ``auto_resize`` frame follows its content, so
        it takes the title's floor alone, and none without a title bar.
        """
        is_fit = FramePresentation.is_content_fit(frame)
        if not is_fit and not FramePresentation.is_auto_resize(frame):
            return
        max_width = self.max_size[0]
        title_floor = TitleBarFloor(imgui).minimum_width(frame, title, max_width)
        if not is_fit:
            self._bound_auto_resized(self._slot(frame), imgui, title_floor)
            return
        band = imgui.get_frame_height()
        width = min(max(self._MIN_BANDS[0] * band, title_floor), max_width)
        imgui.set_next_window_size_constraints(
            (width, self._MIN_BANDS[1] * band),
            (max_width, self._tallest(frame, imgui, title, is_again=is_again)),
        )

    def _bound_auto_resized(
        self, slot: CascadeSlot, imgui: Any, title_floor: float
    ) -> None:
        """Give an ``auto_resize`` frame its title's floor and the area's ceiling."""
        if title_floor or slot.is_bounded:
            imgui.set_next_window_size_constraints(
                (title_floor, 0.0), slot.size(self._UNBOUNDED, self._UNBOUNDED)
            )

    def _tallest(
        self, frame: Frame, imgui: Any, title: str, *, is_again: bool
    ) -> float:
        """Return the height cap, never less than an open window already has.

        The cap bounds a fit to content. It comes from the frame cascade slot,
        which a restart can change under a window returned at its saved size. A
        frame that opens anew still has a height it gives up, so it is capped.
        """
        cap = self.max_height(frame)
        window = imgui.internal.find_window_by_name(title)
        if window is None or is_again:
            return cap
        return max(cap, float(window.size_full.y))
