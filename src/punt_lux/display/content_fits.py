"""ContentFits — what each content-sized frame remembers of following its content."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.frame_presentation import FramePresentation, SizedBy
from punt_lux.display.free_window import FreeWindow
from punt_lux.display.replica import Frame
from punt_lux.display.replica.content_fit import ContentFit
from punt_lux.display.tiling.place_key import PlaceKey

if TYPE_CHECKING:
    from collections.abc import Iterable

    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["ContentFits"]


@final
class ContentFits:
    """The Display's per-frame :class:`ContentFit`, for frames that declare no size.

    It also says which frames must open anew: a size taken in one font does not
    fit the same content in another, nor a picture's size other content, on screen
    or while the frame is away.
    Display-local: nothing here reaches the Hub or the replica.
    """

    _by_frame: dict[HubScopedKey, ContentFit]
    _hand_sized: set[PlaceKey]  # outlives a lost frame and a restart
    _sized: set[PlaceKey]  # has floated at a size, so returns at it
    _sized_by: dict[PlaceKey, SizedBy]  # what gave it the size; unknown at a restart
    _outdated: set[PlaceKey]  # sized by content that another font has changed
    _font: object  # the face and size of the last pass
    _is_font_new: bool  # the font, or the bar that follows it, changed this pass
    _top: float  # where the room for frames began in the last pass
    _is_bar_behind: bool  # the menu bar may still be as tall as in the font before
    __slots__ = (
        "_by_frame",
        "_font",
        "_hand_sized",
        "_is_bar_behind",
        "_is_font_new",
        "_outdated",
        "_sized",
        "_sized_by",
        "_top",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._by_frame = {}
        self._hand_sized = set()
        self._sized = set()
        self._sized_by = {}
        self._outdated = set()
        self._font = None  # until the first pass says
        self._top = 0.0
        self._is_font_new = False
        self._is_bar_behind = False
        return self

    @property
    def hand_sized(self) -> frozenset[PlaceKey]:
        """Return the frames whose size is the user's own."""
        return frozenset(self._hand_sized)

    @property
    def is_font_new(self) -> bool:
        """Return whether text, or the room for frames, changed size this pass."""
        return self._is_font_new

    @property
    def outdated(self) -> frozenset[PlaceKey]:
        """Return the frames whose last size was taken in another font."""
        return frozenset(self._outdated)

    def restore(
        self,
        *,
        hand_sized: Iterable[PlaceKey],
        floated: Iterable[PlaceKey],
        outdated: Iterable[PlaceKey] = (),
    ) -> None:
        """Take what was saved of the floating frames.

        Args:
            hand_sized: Frames the user sized; content never resizes them.
            floated: Frames with a saved size; they return at it, and follow
                only content that changes afterwards.
            outdated: Those of them whose size was taken in another font.
        """
        self._hand_sized = set(hand_sized)
        self._sized = set(floated)
        self._outdated = set(outdated)

    def free_window(
        self,
        region: Any,  # imgui.ImVec2 -- imgui_bundle ships no type stubs
        work_area: Rect,
    ) -> FreeWindow:
        """Return the free window of one pass, which follows content through these."""
        return FreeWindow.within(region, work_area, self)

    def note_font(self, top: float) -> None:
        """Note the font of this pass; a new one outdates every fitted size.

        The menu bar takes the font a pass later, or once its open menu closes.
        The screen then has another height to give, so the sizes are outdated again.

        Args:
            top: Where the room for frames begins, below the menu bar.
        """
        font = FontLoader.in_force()
        is_new = self._font not in (None, font)
        has_caught_up = self._is_bar_behind and top != self._top
        self._is_font_new = is_new or has_caught_up
        if self._is_font_new:
            self._outdated = self._sized - self._hand_sized
        self._is_bar_behind = is_new or (self._is_bar_behind and not has_caught_up)
        self._font, self._top = font, top

    def is_hand_sized(self, frame: Frame) -> bool:
        """Return whether the size of ``frame`` is the user's own."""
        return PlaceKey.of(frame.key) in self._hand_sized

    def is_outdated(self, frame: Frame) -> bool:
        """Return whether ``frame`` must open anew: its size suits something else.

        That is another font, or a picture where it now shows other content, or
        the reverse. A size the user set suits whatever the frame shows.
        """
        place = PlaceKey.of(frame.key)
        sized_by = FramePresentation.sized_by(frame)
        if sized_by == "neither" or self.is_hand_sized(frame):
            return False
        is_swapped = self._sized_by.get(place, sized_by) != sized_by
        return is_swapped or place in self._outdated

    def begin_again(self, frame: Frame) -> None:
        """Follow ``frame`` as one that opens for the first time this pass."""
        key = frame.key
        place = PlaceKey.of(key)
        self._outdated.discard(place)
        # Still a size of Lux's own: the font may change again on the next pass.
        self._sized.add(place)
        self._sized_by[place] = FramePresentation.sized_by(frame)
        self._by_frame.pop(key, None)
        if FramePresentation.is_content_fit(frame):
            fit = ContentFit(is_user_sized=place in self._hand_sized)
            self._by_frame[key] = fit

    def forget(self, frame: HubScopedKey) -> None:
        """Give up the size the user set for frame: it was closed."""
        self._hand_sized.discard(PlaceKey.of(frame))
        self._sized.discard(PlaceKey.of(frame))
        self._sized_by.pop(PlaceKey.of(frame), None)
        self._outdated.discard(PlaceKey.of(frame))

    def follow(self, frame: Frame, window: Any, imgui: Any) -> None:
        """Keep ``frame`` fitted to its content; call right after ``begin``.

        A declared size or ``auto_resize`` is left alone. A frame that opened at
        its picture's shape does not follow it, since the picture fits the frame;
        only whose size it has is noted.

        Args:
            frame: The frame being painted.
            window: ImGui's current window (``imgui.internal`` has no stubs).
            imgui: The ImGui module, or its scripted stand-in.
        """
        sized_by = FramePresentation.sized_by(frame)
        if sized_by == "neither":
            return
        key = frame.key
        place = PlaceKey.of(key)
        self._sized_by[place] = sized_by
        if FramePresentation.is_content_fit(frame):
            fit = self._fit_of(key)
            fit.follow(window, imgui)
            is_by_hand = fit.is_user_sized
        else:
            is_by_hand = ContentFit.is_hand_resizing(window, imgui)
        if sized_by == "picture":  # content shown here later is followed afresh
            self._by_frame.pop(key, None)
        self._sized.add(place)
        if is_by_hand:
            self._hand_sized.add(place)

    def _fit_of(self, key: HubScopedKey) -> ContentFit:
        """Return how the frame follows its content, from now on if not yet."""
        if (fit := self._by_frame.get(key)) is None:
            place = PlaceKey.of(key)
            fit = self._by_frame[key] = ContentFit(
                is_user_sized=place in self._hand_sized,
                is_returning=place in self._sized,
            )
        return fit

    def keep_only(self, frames: Iterable[HubScopedKey]) -> None:
        """Forget every frame not in ``frames``."""
        keep = set(frames)
        self._by_frame = {k: v for k, v in self._by_frame.items() if k in keep}
