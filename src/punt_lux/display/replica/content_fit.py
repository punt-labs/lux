"""Whether a frame that declares no size still follows its content."""

from __future__ import annotations

from typing import Any, ClassVar, Self, final  # Any: ImGui has no type stubs

__all__ = ["ContentFit"]


@final
class ContentFit:
    """Decide when a frame sized to its content must be sized again.

    A frame with no declared size opens at its content's size. It keeps following
    the content as it grows or shrinks, until the user resizes the frame by hand;
    from then on the size is theirs. Display-local: never sent to the Hub.
    A new typeface or text size changes how wide the same content is, so it sizes
    the width too, once.
    """

    # The passes a window put back at a saved size takes to measure its content.
    _SETTLE_PASSES: ClassVar[int] = 5
    # The passes content takes to be measured in a new font: a table reports the
    # width its columns need one pass after they are drawn.
    _RESTYLE_PASSES: ClassVar[int] = 3

    _seen: float
    _settling: int
    _is_user_sized: bool
    _has_room: bool
    _font: object
    __slots__ = ("_font", "_has_room", "_is_user_sized", "_seen", "_settling")

    def __new__(
        cls,
        *,
        is_user_sized: bool = False,
        is_returning: bool = False,
        font: object = None,
    ) -> Self:
        """Follow a frame that opens in ``font``, any value that tells two apart."""
        self = super().__new__(cls)
        self._seen = 0.0
        self._is_user_sized = is_user_sized
        self._has_room = False
        self._font = font
        self._settling = cls._SETTLE_PASSES if is_returning else 0
        return self

    @property
    def is_user_sized(self) -> bool:
        """Return whether the user has set the size by hand."""
        return self._is_user_sized

    def must_refit(self, content: float, *, user_resizing: bool) -> bool:
        """Return whether the frame must be sized to ``content`` again.

        Args:
            content: The content height ImGui last measured for the frame.
            user_resizing: The user holds a border or the corner grip now.
        """
        if user_resizing:
            self._is_user_sized = True
        changed = content != self._seen
        self._seen = content
        if self._settling:
            self._settling -= 1
            return False
        return changed and not self._is_user_sized

    def must_restyle(self, font: object) -> bool:
        """Return whether ``font`` is new here and the frame must be sized to it."""
        is_new, self._font = font != self._font, font
        return is_new and not self._is_user_sized

    def width_for_scrollbar(self, *, has_scrollbar: bool, bar: float) -> float:
        """Return the width to add (or, negative, give back) for the scrollbar.

        A frame capped in height scrolls, and the scrollbar must not sit over the
        text: the frame is widened by the bar once, and narrowed when it leaves.

        Args:
            has_scrollbar: The frame shows a vertical scrollbar now.
            bar: The scrollbar's width.
        """
        if self._is_user_sized or has_scrollbar == self._has_room:
            return 0.0
        self._has_room = has_scrollbar
        if self._settling:  # a saved width already counts the scrollbar
            return 0.0
        return bar if has_scrollbar else -bar

    @staticmethod
    def _is_hand_resizing(window: Any, imgui: Any) -> bool:
        """Return whether the user holds a border or a corner grip of ``window``.

        ImGui reports a held border on the window, but a held corner grip only as
        the active item, under an id derived from the window's.
        """
        if window.resize_border_held >= 0:
            return True
        active = imgui.get_current_context().active_id
        return active != 0 and any(
            active == imgui.internal.get_window_resize_corner_id(window, corner)
            for corner in range(4)
        )

    def follow(self, window: Any, imgui: Any, font: object = None) -> None:
        """Size the window to its content again, and keep a scrollbar off the text.

        Call right after ``begin``. The height drives a refit; a widget that
        stretches to the width would shrink the frame on every refit and never
        settle, so the width is left alone except for the scrollbar and a new font.

        Args:
            window: ImGui's current window (``imgui.internal`` has no stubs).
            imgui: The ImGui module, or its scripted stand-in.
            font: What the interface is drawn in now.
        """
        must_refit = self.must_refit(
            window.content_size.y, user_resizing=self._is_hand_resizing(window, imgui)
        )
        if self.must_restyle(font):
            window.auto_fit_only_grows = False
            window.auto_fit_frames_x = window.auto_fit_frames_y = self._RESTYLE_PASSES
            self._has_room = False  # ImGui fits the width without the scrollbar
        elif must_refit:
            window.auto_fit_only_grows = False
            window.auto_fit_frames_y = 2
        elif window.auto_fit_frames_y == 0 and window.scrollbar_y != self._has_room:
            # A hand resize while a refit runs would cancel it, hence the wait.
            grow = self.width_for_scrollbar(
                has_scrollbar=window.scrollbar_y, bar=imgui.get_style().scrollbar_size
            )
            size = imgui.get_window_size()
            imgui.set_window_size((size.x + grow, size.y))
