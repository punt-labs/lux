"""Frame presentation hints, independent of render-loop lifecycle and IO."""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from punt_lux.display.replica import Frame
from punt_lux.display.replica.element_walk import SceneTreeWalk
from punt_lux.display.terminal.frame_size import TerminalFrameSize
from punt_lux.wire.model.elements.markdown import MarkdownElement

type Gesture = Literal["none", "minimized", "ended"]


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
            if attr is None:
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
        if not FramePresentation.holds_document(frame):
            return 0
        flags = imgui.WindowFlags_
        return int(flags.no_scrollbar.value | flags.no_scroll_with_mouse.value)

    @staticmethod
    def holds_document(frame: Frame) -> bool:
        """Report whether any scene in ``frame`` shows a markdown document."""
        walk = SceneTreeWalk()
        return any(
            walk.any_where(s.elements, FramePresentation._is_document)
            for s in frame.scenes.values()
        )

    @staticmethod
    def _is_document(element: object) -> bool:
        """Report whether ``element`` is markdown in document mode."""
        return (
            isinstance(element, MarkdownElement)
            and element.features.document is not None
        )

    @staticmethod
    def initial_size(frame: Frame, imgui: Any) -> tuple[float, float]:
        """Return the size ``frame`` opens at.

        A declared size is used as given. A terminal frame opens at 132 by 40
        cells; any other frame gets ``(0, 0)``, which lets ImGui fit its content.
        """
        if frame.initial_size:
            return float(frame.initial_size[0]), float(frame.initial_size[1])
        if FramePresentation.holds_terminal(frame):
            has_tabs = len(frame.scenes) > 1 and frame.hints.layout == "tab"
            return TerminalFrameSize.measure(imgui, has_tabs=has_tabs)
        return 0.0, 0.0

    @staticmethod
    def holds_terminal(frame: Frame) -> bool:
        """Report whether any scene in ``frame`` shows a terminal."""
        walk = SceneTreeWalk()
        return any(walk.terminal_sessions(s.elements) for s in frame.scenes.values())

    @staticmethod
    def holds_markdown(frame: Frame) -> bool:
        """Report whether any scene in ``frame`` shows a markdown block."""
        walk = SceneTreeWalk()
        return any(
            walk.contains(s.elements, MarkdownElement) for s in frame.scenes.values()
        )

    @staticmethod
    def is_content_fit(frame: Frame) -> bool:
        """Report whether ``frame`` opens at its content size and the user may resize.

        A declared size is used as given, and ``auto_resize`` fits the content on
        every frame with no user resize, so neither is bounded by the cap. A
        terminal sizes its grid to the frame, so its content cannot size the frame.
        """
        flags = frame.hints.flags or {}
        return (
            frame.initial_size is None
            and not flags.get("auto_resize")
            and not FramePresentation.holds_terminal(frame)
        )

    @staticmethod
    def gesture(imgui: Any, *, expanded: bool, open_: bool | None) -> Gesture:
        """Read the title-bar gesture ``begin`` reported: close ends, collapse docks.

        ``open_`` is None when no close button was drawn. ImGui transiently reports
        ``expanded=False`` mid-docking; a docked-collapsed frame still paints
        its tab, so it is not a minimize.
        """
        if open_ is False:
            return "ended"
        if not expanded and not imgui.is_window_docked():
            imgui.set_window_collapsed(False)
            return "minimized"
        return "none"
