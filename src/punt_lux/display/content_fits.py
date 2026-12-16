"""ContentFits — what each content-sized frame remembers of following its content."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Self, final

from punt_lux.display.frame_presentation import FramePresentation
from punt_lux.display.replica import Frame
from punt_lux.display.replica.content_fit import ContentFit

__all__ = ["ContentFits"]


@final
class ContentFits:
    """The Display's per-frame :class:`ContentFit`, for frames that declare no size.

    Display-local: nothing here reaches the Hub or the replica.
    """

    _by_frame: dict[str, ContentFit]
    __slots__ = ("_by_frame",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._by_frame = {}
        return self

    def follow(self, frame: Frame, window: Any, imgui: Any) -> None:
        """Keep ``frame`` fitted to its content; call right after ``begin``.

        A declared size or ``auto_resize`` is left alone.

        Args:
            frame: The frame being painted.
            window: ImGui's current window (``imgui.internal`` has no stubs).
            imgui: The ImGui module, or its scripted stand-in.
        """
        if FramePresentation.is_content_fit(frame):
            fit = self._by_frame.setdefault(frame.frame_id, ContentFit())
            fit.follow(window, imgui)

    def keep_only(self, frame_ids: Iterable[str]) -> None:
        """Forget every frame not in ``frame_ids``."""
        keep = set(frame_ids)
        self._by_frame = {k: v for k, v in self._by_frame.items() if k in keep}
