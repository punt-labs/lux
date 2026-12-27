"""Frame presentation hints, independent of render-loop lifecycle and IO."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from punt_lux.display.replica import Frame
from punt_lux.display.replica.frame_contents import FrameContents
from punt_lux.display.terminal.frame_size import TerminalFrameSize

type Gesture = Literal["none", "info", "minimized", "ended"]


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
        """Return the flags that keep a frame still around a markdown document.

        A document scrolls itself, so the frame holding it must not grow a second
        scrollbar beside the document's.
        """
        if not FrameContents(frame.scenes.values()).holds_document:
            return 0
        flags = imgui.WindowFlags_
        return int(flags.no_scrollbar.value | flags.no_scroll_with_mouse.value)

    @staticmethod
    def initial_size(frame: Frame, imgui: Any) -> tuple[float, float]:
        """Return the size ``frame`` opens at.

        A declared size is used as given. A terminal frame opens at 132 by 40
        cells; any other frame gets ``(0, 0)``, which lets ImGui fit its content.
        """
        if size := frame.hints.initial_size:
            return float(size[0]), float(size[1])
        if FrameContents(frame.scenes.values()).holds_terminal:
            has_tabs = len(frame.scenes) > 1 and frame.hints.layout == "tab"
            return TerminalFrameSize.measure(imgui, has_tabs=has_tabs)
        return 0.0, 0.0

    @staticmethod
    def is_auto_resize(frame: Frame) -> bool:
        """Report whether ImGui fits ``frame`` to its content on every frame."""
        return bool(frame.hints.flags.get("auto_resize"))

    @classmethod
    def is_sized_by_content(cls, frame: Frame) -> bool:
        """Report whether the content of ``frame`` gives it its size.

        A declared size is used as given unless ``auto_resize`` overrules it. A
        terminal sizes its grid to the frame, so its content cannot size the frame.
        """
        if not cls.is_auto_resize(frame) and frame.hints.initial_size is not None:
            return False
        return not FrameContents(frame.scenes.values()).holds_terminal

    @classmethod
    def is_content_fit(cls, frame: Frame) -> bool:
        """Report whether ``frame`` opens at its content size and the user may resize.

        The user cannot resize an ``auto_resize`` frame, and the cap does not
        bound it.
        """
        return not cls.is_auto_resize(frame) and cls.is_sized_by_content(frame)

    @staticmethod
    def gesture(*, open_: bool | None) -> Gesture:
        """Read the title-bar gesture ``begin`` reported: the close button ends.

        ``open_`` is None when no close button was drawn.
        """
        return "ended" if open_ is False else "none"
