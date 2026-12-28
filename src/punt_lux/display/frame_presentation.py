"""Frame presentation hints, independent of render-loop lifecycle and IO."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from punt_lux.display.images.picture_window import PictureWindow
from punt_lux.display.replica import Frame
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.terminal.frame_size import TerminalFrameSize

type Gesture = Literal["none", "info", "minimized", "ended"]
# What a frame's size answers to; "neither" is a declared size or a terminal.
type SizedBy = Literal["content", "picture", "neither"]


class FramePresentation:
    """Translate a frame's hints into window arguments; read its gesture back."""

    _FLAG_MAP: ClassVar[dict[str, str]] = {
        "no_resize": "no_resize",
        "no_collapse": "no_collapse",
        "auto_resize": "always_auto_resize",
        "no_title_bar": "no_title_bar",
        "no_background": "no_background",
        "no_scrollbar": "no_scrollbar",
    }
    # Two panes side by side or stacked have no content width to fit.
    _SPLIT_SIZE: ClassVar[tuple[float, float]] = (900.0, 600.0)

    @staticmethod
    def flags(frame: Frame, imgui: Any) -> int:
        """Map frame flag names to an ImGui window flags bitmask."""
        result = FramePresentation.document_flags(frame, imgui)
        if not frame.hints.flags:
            return result
        for key, enabled in frame.hints.flags.items():
            if not enabled:
                continue
            attr = FramePresentation._FLAG_MAP.get(key)
            if attr is None:  # includes ``floating``, which is not a window flag
                continue
            flag = getattr(imgui.WindowFlags_, attr, None)
            if flag is not None:
                result |= flag.value
        return result

    @staticmethod
    def document_flags(frame: Frame, imgui: Any) -> int:
        """Return the flags that keep a frame still around what scrolls itself.

        A document scrolls itself, so the frame holding it must not grow a second
        scrollbar beside the document's. A lone picture's viewer fills its frame
        and takes the wheel, so that frame does not scroll either.
        """
        contents = FrameContents.of(frame)
        if not (contents.holds_document or contents.viewed_picture):
            return 0
        flags = imgui.WindowFlags_
        return int(flags.no_scrollbar.value | flags.no_scroll_with_mouse.value)

    @staticmethod
    def initial_size(frame: Frame, imgui: Any) -> tuple[float, float]:
        """Return the size ``frame`` opens at.

        A declared size is used as given. A terminal frame opens at 132 by 40
        cells, a lone picture at its own shape and a split at 900 by 600; any other
        frame gets ``(0, 0)``, which lets ImGui fit its content.
        """
        if size := frame.hints.initial_size:
            return float(size[0]), float(size[1])
        contents = FrameContents.of(frame)
        if picture := contents.viewed_picture:
            return PictureWindow(picture, has_tabs=len(frame.scenes) > 1).size(imgui)
        if contents.holds_terminal:
            has_tabs = len(frame.scenes) > 1 and frame.hints.layout == "tab"
            return TerminalFrameSize.measure(imgui, has_tabs=has_tabs)
        if contents.holds_split:
            return FramePresentation._SPLIT_SIZE
        return 0.0, 0.0

    @staticmethod
    def is_auto_resize(frame: Frame) -> bool:
        """Report whether ImGui fits ``frame`` to its content on every frame."""
        return bool(frame.hints.flags.get("auto_resize"))

    @classmethod
    def is_sized_by_content(cls, frame: Frame) -> bool:
        """Report whether the content of ``frame`` gives it its size.

        A declared size is used as given unless ``auto_resize`` overrules it. A
        terminal sizes its grid to the frame, so its content cannot size the frame,
        and nor can a viewer that fills it, or a split.
        """
        if not cls.is_auto_resize(frame) and frame.hints.initial_size is not None:
            return False
        contents = FrameContents.of(frame)
        return not (
            contents.holds_terminal or contents.viewed_picture or contents.holds_split
        )

    @staticmethod
    def opens_at_picture(frame: Frame) -> bool:
        """Report whether ``frame`` opens at its lone picture's shape.

        The room for the title, the buttons and a small picture is in text lines,
        so this size depends on the font too.
        """
        contents = FrameContents.of(frame)
        return frame.hints.initial_size is None and bool(contents.viewed_picture)

    @classmethod
    def is_content_fit(cls, frame: Frame) -> bool:
        """Report whether ``frame`` opens at its content size and the user may resize.

        The user cannot resize an ``auto_resize`` frame, and the cap does not
        bound it.
        """
        return not cls.is_auto_resize(frame) and cls.is_sized_by_content(frame)

    @classmethod
    def sized_by(cls, frame: Frame) -> SizedBy:
        """Return what gives ``frame`` the size it opens at."""
        if cls.opens_at_picture(frame):
            return "picture"
        return "content" if cls.is_sized_by_content(frame) else "neither"

    @staticmethod
    def gesture(*, open_: bool | None) -> Gesture:
        """Read the title-bar gesture ``begin`` reported: the close button ends.

        ``open_`` is None when no close button was drawn.
        """
        return "ended" if open_ is False else "none"
