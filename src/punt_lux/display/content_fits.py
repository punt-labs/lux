"""ContentFits — what each content-sized frame remembers of following its content."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Self, final

from punt_lux.display.fonts import FontLoader
from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.replica import Frame
from punt_lux.display.replica.content_fit import ContentFit
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["ContentFits"]


@final
class ContentFits:
    """The Display's per-frame :class:`ContentFit`, for frames that declare no size.

    It also says which frames must open anew: a size taken in one font does not
    fit the same content in another, on screen or while the frame is away.
    Display-local: nothing here reaches the Hub or the replica.
    """

    _by_frame: dict[HubScopedKey, ContentFit]
    _hand_sized: set[PlaceKey]  # outlives a lost frame and a restart
    _sized: set[PlaceKey]  # has floated at a size, so returns at it
    _outdated: set[PlaceKey]  # sized by content that another font has changed
    _font: object  # the face and size of the last pass
    __slots__ = ("_by_frame", "_font", "_hand_sized", "_outdated", "_sized")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._by_frame = {}
        self._hand_sized = set()
        self._sized = set()
        self._outdated = set()
        self._font = None  # until the first pass says
        return self

    @property
    def hand_sized(self) -> frozenset[PlaceKey]:
        """Return the frames whose size is the user's own."""
        return frozenset(self._hand_sized)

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

    def note_font(self) -> None:
        """Note the font of this pass; a new one outdates every fitted size."""
        font = FontLoader.in_force()
        if self._font not in (None, font):
            self._outdated = self._sized - self._hand_sized
        self._font = font

    def is_outdated(self, frame: Frame) -> bool:
        """Return whether ``frame`` must open anew to fit its content."""
        place = PlaceKey.of(HubScopedKey(frame.hub, frame.frame_id))
        return place in self._outdated and FramePresentation.is_sized_by_content(frame)

    def begin_again(self, frame: Frame) -> None:
        """Follow ``frame`` as one that opens for the first time this pass."""
        key = HubScopedKey(frame.hub, frame.frame_id)
        self._by_frame.pop(key, None)
        self._sized.discard(PlaceKey.of(key))
        self._outdated.discard(PlaceKey.of(key))

    def forget(self, frame: HubScopedKey) -> None:
        """Give up the size the user set for frame: it was closed."""
        self._hand_sized.discard(PlaceKey.of(frame))
        self._sized.discard(PlaceKey.of(frame))
        self._outdated.discard(PlaceKey.of(frame))

    def follow(self, frame: Frame, window: Any, imgui: Any) -> None:
        """Keep ``frame`` fitted to its content; call right after ``begin``.

        A declared size or ``auto_resize`` is left alone.

        Args:
            frame: The frame being painted.
            window: ImGui's current window (``imgui.internal`` has no stubs).
            imgui: The ImGui module, or its scripted stand-in.
        """
        if FramePresentation.is_auto_resize(frame):
            self._sized.add(PlaceKey.of(HubScopedKey(frame.hub, frame.frame_id)))
        elif FramePresentation.is_content_fit(frame):
            key = HubScopedKey(frame.hub, frame.frame_id)
            place = PlaceKey.of(key)
            if (fit := self._by_frame.get(key)) is None:
                fit = ContentFit(
                    is_user_sized=place in self._hand_sized,
                    is_returning=place in self._sized,
                )
                self._by_frame[key] = fit
                self._sized.add(place)
            fit.follow(window, imgui)
            if fit.is_user_sized:
                self._hand_sized.add(place)

    def keep_only(self, frames: Iterable[HubScopedKey]) -> None:
        """Forget every frame not in ``frames``."""
        keep = set(frames)
        self._by_frame = {k: v for k, v in self._by_frame.items() if k in keep}
