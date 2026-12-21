"""FramePlacement — the fit-all state shared by every frame in one render pass."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, ClassVar, Self

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.frame_tiling import FrameTiling
from punt_lux.display.item_width import ItemWidth
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.title_bar_floor import TitleBarFloor

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from punt_lux.display.replica import Frame

__all__ = ["FramePlacement"]


@dataclasses.dataclass(frozen=True, slots=True)
class FramePlacement:
    """The fit-all state shared by every frame in one render pass, and where each goes.

    A frame a fit-all pass tiled is pinned to its cell every frame; any other
    frame takes a cascade slot offset from the previous one, on first use only,
    so the user's own moves and resizes stick. A frame that declares no size
    opens at its content's size, capped at ``max_size`` (it scrolls past that).
    """

    fitting: bool
    tile_layout: Mapping[str, tuple[float, float, float, float]]
    max_size: tuple[float, float]
    fits: ContentFits
    frames: Sequence[Frame]

    _FILL: ClassVar[float] = 0.75
    _CASCADE_BASE: ClassVar[tuple[float, float]] = (30.0, 40.0)
    _CASCADE_STEP: ClassVar[tuple[float, float]] = (30.0, 30.0)
    # Room left under a page-tall frame, so its bottom edge stays on screen.
    _PAGE_MARGIN: ClassVar[float] = 16.0
    # Title bar plus a couple of content lines, in title-bar heights.
    _MIN_BANDS: ClassVar[tuple[float, float]] = (8.0, 4.0)

    @classmethod
    def for_pass(
        cls,
        region: Any,
        *,
        fitting: bool,
        frames: Sequence[Frame],
        fits: ContentFits,
        imgui: Any,
    ) -> Self:
        """Build the placement of one render pass over ``frames``.

        A frame opens at most ``_FILL`` of the content ``region``, never below a
        floor of 400 by 300.
        """
        fits.keep_only(f.frame_id for f in frames)
        tile_layout = FrameTiling(frames, fitting=fitting).cells(imgui, region)
        return cls(
            fitting=fitting,
            tile_layout=tile_layout,
            max_size=(
                max(400.0, region.x * cls._FILL),
                max(300.0, region.y * cls._FILL),
            ),
            fits=fits,
            frames=frames,
        )

    def place(self, frame: Frame, imgui: Any, title: str) -> None:
        """Set the next window's position and size for ``frame``.

        Args:
            frame: The frame about to be painted.
            imgui: The ImGui module, or its scripted stand-in.
            title: The window label ImGui will draw; text after ``##`` is hidden.
        """
        tiled = self._tiled_cell(frame)
        if tiled is not None:
            cond = imgui.Cond_.always.value
            x, y, width, height = tiled
        else:
            cond = imgui.Cond_.first_use_ever.value
            x = self._CASCADE_BASE[0] + frame.cascade_index * self._CASCADE_STEP[0]
            y = self._CASCADE_BASE[1] + frame.cascade_index * self._CASCADE_STEP[1]
            width, height = FramePresentation.initial_size(frame, imgui)
            self._cap_fitted_size(frame, imgui, title)
        imgui.set_next_window_pos((x, y), cond)
        imgui.set_next_window_size((width, height), cond)

    @staticmethod
    def item_width(frame: Frame, imgui: Any) -> AbstractContextManager[None]:
        """Fix the width of inputs and combos in a content-fit frame.

        ImGui's default is a share of the window's width, which a window that sizes
        to its content has not settled on: the frame was fitted to inputs of one
        width and then drew them wider, pushing their labels past its edge.
        """
        return ItemWidth(frame, imgui)

    def keep_fitted(self, frame: Frame, imgui: Any) -> None:
        """Keep a content-fit frame sized to its content; call right after ``begin``."""
        self.fits.follow(frame, imgui.internal.get_current_window(), imgui)

    def _tiled_cell(self, frame: Frame) -> tuple[float, float, float, float] | None:
        """Return the cell a fit-all pass tiled ``frame`` into; None if untiled."""
        if not self.fitting:
            return None
        return self.tile_layout.get(frame.frame_id)

    def _cap_fitted_size(self, frame: Frame, imgui: Any, title: str) -> None:
        """Bound a frame that fits its content: its title bar below, ``max_size`` above.

        The floor keeps the collapse arrow, whole title, info glyph and close
        button from crowding when the content is tiny; past the cap the frame
        scrolls, and a title wider than the cap is clipped before the glyph.
        """
        if FramePresentation.is_content_fit(frame):
            band = imgui.get_frame_height()
            max_width = self.max_size[0]
            title_floor = TitleBarFloor(imgui).minimum_width(frame, title, max_width)
            imgui.set_next_window_size_constraints(
                (
                    min(max(self._MIN_BANDS[0] * band, title_floor), max_width),
                    self._MIN_BANDS[1] * band,
                ),
                (max_width, self.max_height(frame)),
            )

    def max_height(self, frame: Frame) -> float:
        """Return the tallest a content-fit frame opens: a page reads top to bottom.

        A frame holding markdown may use the whole work area below its cascade
        slot; any other frame stops at ``max_size``.
        """
        if not FrameContents(frame.scenes.values()).holds_markdown:
            return self.max_size[1]
        slot_y = self._CASCADE_BASE[1] + frame.cascade_index * self._CASCADE_STEP[1]
        work_height = self.max_size[1] / self._FILL
        return max(self.max_size[1], work_height - slot_y - self._PAGE_MARGIN)
