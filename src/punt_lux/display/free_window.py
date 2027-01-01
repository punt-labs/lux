"""FreeWindow -- where and how big a frame opens when the layout leaves it free."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.cascade_slot import CascadeSlot, WindowHold
from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.tiling.placement import Mode, Placement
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
    def within(
        cls,
        region: Any,  # imgui.ImVec2 -- imgui_bundle ships no type stubs
        work_area: Rect,
        fits: ContentFits,
    ) -> Self:
        """Build the free window whose size is capped by the content ``region``."""
        return cls(cls.size_cap(region), work_area, fits)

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

    def place(self, frame: Frame, imgui: Any, title: str, placement: Placement) -> None:
        """Place a free frame at its cascade slot and declared or content size.

        A frame opening for the first time takes them on first use only; one freed
        after being a tile takes them once, always, since ImGui kept the tile's rect.
        A corner the layout gives stands in for the slot.

        Args:
            frame: The frame about to be painted.
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
            placement: How the layout places the frame: free, or free again.
        """
        is_again = placement.mode is Mode.FREE_AGAIN
        cond = (imgui.Cond_.always if is_again else imgui.Cond_.first_use_ever).value
        slot = self._slot(frame)
        width, height = slot.size(*FramePresentation.initial_size(frame, imgui))
        self._bound_fitted_size(frame, imgui, title, is_again=is_again)
        corner = slot.position(width, height)
        if placement.has_corner:
            corner = (placement.rect.x, placement.rect.y)
        imgui.set_next_window_pos(corner, cond)
        imgui.set_next_window_size((width, height), cond)

    def opens_anew(self, frame: Frame, imgui: Any, mode: Mode) -> bool:
        """Return whether ``frame`` is sized as a new window would be this pass.

        One that fits its content is when it is freed with no size of its own to
        return to. Any frame Lux sized is when that was done in another font, or for
        a picture where it now shows other content, or the reverse.

        Args:
            frame: The frame about to be painted, or being painted.
            imgui: The ImGui module, or its scripted stand-in.
            mode: How the layout places the frame; never a tile or full screen.
        """
        if mode is Mode.FREE_AGAIN:
            return FramePresentation.initial_size(frame, imgui) == (0.0, 0.0)
        return self.fits.is_outdated(frame)

    def seed(self, frame: Frame, imgui: Any, title: str, mode: Mode) -> None:
        """Size a frame that opens anew, leaving its position alone.

        A picture frame takes the size it would open at; a frame that fits its
        content starts small, for ``keep`` to fit. ImGui would pull a small window
        hung over an edge back into sight, so the frame's own place is set again.

        Args:
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
            mode: How the layout places the frame; one it moves is left to it.
        """
        self._bound_fitted_size(frame, imgui, title, is_again=True)
        size = self._SEED_SIZE
        if FramePresentation.opens_at_picture(frame):
            opening = FramePresentation.initial_size(frame, imgui)
            size = self._slot(frame).size(*opening)
        imgui.set_next_window_size(size, imgui.Cond_.always.value)
        window = imgui.internal.find_window_by_name(title)
        if window is not None and mode in (Mode.FREE, Mode.FLOATING):
            place = (window.pos.x, window.pos.y)
            imgui.set_next_window_pos(place, imgui.Cond_.always.value)

    def place_held(self, imgui: Any, title: str, mode: Mode) -> None:
        """Place a window Lux holds before it begins, so it is placed once a pass.

        Call after ``place``, for a frame that does not open anew.

        Args:
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
            mode: How the layout places the frame; one it moves is left to it.
        """
        # Every slot shares the work area, so any one says whether it bounds.
        is_bounded = CascadeSlot(0, self.work_area).is_bounded
        if not is_bounded or mode not in (Mode.FREE, Mode.FLOATING):
            return
        if (window := imgui.internal.find_window_by_name(title)) is not None:
            WindowHold(imgui, self.work_area, window).place_before_begin()

    def keep(self, frame: Frame, imgui: Any, mode: Mode) -> None:
        """Fit a free or floating window to its content and hold it inside.

        Call right after ``begin``. A frame that opens anew and fits its content
        was started small by ``seed``; it is given the one fitting pass a window
        that opens for the first time gets, and is not seen during it.

        Args:
            frame: The frame being painted.
            imgui: The ImGui module, or its scripted stand-in.
            mode: How the layout places the frame; never a tile or full screen.
        """
        window = imgui.internal.get_current_window()
        is_anew = self.opens_anew(frame, imgui, mode)
        if not is_anew:
            self.fits.follow(frame, window, imgui)
        else:
            self.fits.begin_again(frame)
            if not FramePresentation.opens_at_picture(frame):
                window.auto_fit_frames_x = window.auto_fit_frames_y = 1
                window.auto_fit_only_grows = False
                window.hidden = True
        is_refit = is_anew or self.fits.is_font_new
        self._hold_inside(frame, imgui, mode, is_refit=is_refit)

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

    def _hold_inside(
        self, frame: Frame, imgui: Any, mode: Mode, *, is_refit: bool
    ) -> None:
        """Keep a window Lux placed, or gives another size, inside the work area."""
        if not self._slot(frame).is_bounded:
            return
        window = imgui.internal.get_current_window()
        hold = WindowHold(imgui, self.work_area, window)
        if mode is Mode.FREE_AGAIN:
            hold.forget()
        elif mode is not Mode.FREE:
            hold.restored(is_returning=mode is Mode.RETURNING)
        if is_refit:
            hold.refit()
        hold.keep_inside()

    def _slot(self, frame: Frame) -> CascadeSlot:
        return CascadeSlot(frame.cascade_index, self.work_area)

    def _bound_fitted_size(
        self, frame: Frame, imgui: Any, title: str, *, is_again: bool
    ) -> None:
        """Bound a frame that sizes to its content: its title below, ``max_size`` above.

        The floor keeps the whole title clear of the title bar's buttons when the
        content is tiny. A content-fit frame is also never narrower than a few
        title bars; past the cap it scrolls, and a title wider than the cap is
        cut short of the buttons. An ``auto_resize`` frame follows its content, and
        a picture frame opens at its picture's shape, so both take the title's
        floor alone, and none without a title bar.
        """
        is_fit = FramePresentation.is_content_fit(frame)
        is_picture = FrameContents.of(frame).viewed_picture
        if not (is_fit or is_picture or FramePresentation.is_auto_resize(frame)):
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
            self._largest(frame, imgui, title, is_again=is_again),
        )

    def _bound_auto_resized(
        self, slot: CascadeSlot, imgui: Any, title_floor: float
    ) -> None:
        """Give an ``auto_resize`` frame its title's floor and the area's ceiling."""
        if title_floor or slot.is_bounded:
            imgui.set_next_window_size_constraints(
                (title_floor, 0.0), slot.size(self._UNBOUNDED, self._UNBOUNDED)
            )

    def _largest(
        self, frame: Frame, imgui: Any, title: str, *, is_again: bool
    ) -> tuple[float, float]:
        """Return the size cap, never less than an open window already has.

        The cap bounds a fit to content. Its height comes from the frame's cascade
        slot, which a restart can change under a window returned at its saved size.
        Its width gives way only to one the user set, up to the work area's. A
        frame that opens anew still has a size it gives up, so it is capped.
        """
        width, height = self.max_size[0], self.max_height(frame)
        window = imgui.internal.find_window_by_name(title)
        if window is None or is_again:
            return width, height
        if self.fits.is_hand_sized(frame):
            by_hand = float(window.size_full.x)
            if self._slot(frame).is_bounded:
                by_hand = min(by_hand, self.work_area.width)
            width = max(width, by_hand)
        return width, max(height, float(window.size_full.y))
