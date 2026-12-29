# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""Renderer for TextElement — handles style branches, color overrides, tooltips."""

from __future__ import annotations

from typing import ClassVar, Self

from imgui_bundle import ImVec4, imgui

from punt_lux.display.menus.popup_frame import PopupFrame
from punt_lux.display.renderers._color import parse_hex_color
from punt_lux.display.renderers.cut_text import CutText
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.wire.model.elements.text import TextElement

__all__ = ["TextRenderer"]


type _Rgba = tuple[float, float, float, float]


class TextRenderer:
    """Render a TextElement, honouring style + color + tooltip semantics."""

    # The palette role each coloured text style is drawn in.
    _STYLE_ROLES: ClassVar[dict[str, str]] = {
        "caption": "dim",
        "success": "ok",
        "error": "error",
    }

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def render(self, elem: TextElement) -> None:
        color = parse_hex_color(elem.color) if elem.color else None
        if elem.elide:
            self._render_elided(elem, color)
            return
        # Unstyled text with a tooltip uses selectable() for hover detection.
        if elem.tooltip and not elem.style:
            self._render_with_tooltip(elem, color)
            return
        self._render_styled(elem, color)

    def _render_with_tooltip(self, elem: TextElement, color: _Rgba | None) -> None:
        if color is not None:
            imgui.push_style_color(imgui.Col_.text.value, ImVec4(*color))
        try:
            selected = False
            imgui.selectable(f"{elem.content}##{elem.id}", selected)
        finally:
            if color is not None:
                imgui.pop_style_color()
        if imgui.is_item_hovered(imgui.HoveredFlags_.for_tooltip.value):
            with PopupFrame(imgui).edged():
                imgui.set_tooltip(elem.tooltip or "")

    def _render_elided(self, elem: TextElement, color: _Rgba | None) -> None:
        """Draw one line that keeps the end of the text, whatever the style."""
        line = " ".join(elem.content.splitlines())
        cut = CutText(line)
        # A window sizing itself to its content gives no width to cut to.
        sizing = imgui.internal.get_current_window().auto_fit_frames_x > 0
        shown = line if sizing else cut.fitted(imgui.get_content_region_avail().x)
        role = self._STYLE_ROLES.get(elem.style or "")
        if color is None and role is not None:
            color = getattr(WornPalette.current(), role).as_tuple()
        if color is not None:
            imgui.push_style_color(imgui.Col_.text.value, ImVec4(*color))
        try:
            imgui.text_unformatted(shown)
        finally:
            if color is not None:
                imgui.pop_style_color()
        if shown != line:
            cut.tell_on_hover()
        elif elem.tooltip and imgui.is_item_hovered(
            imgui.HoveredFlags_.for_tooltip.value
        ):
            with PopupFrame(imgui).edged():
                imgui.set_tooltip(elem.tooltip)

    def _render_styled(self, elem: TextElement, color: _Rgba | None) -> None:
        if color is not None:
            imgui.push_style_color(imgui.Col_.text.value, ImVec4(*color))
        try:
            self._emit_for_style(elem, color)
        finally:
            if color is not None:
                imgui.pop_style_color()

    def _emit_for_style(self, elem: TextElement, color: _Rgba | None) -> None:
        style = elem.style
        if style == "heading":
            imgui.separator_text(elem.content)
            return
        if style in self._STYLE_ROLES:
            self._emit_style_colored(elem.content, style, color)
            return
        if style == "code":
            imgui.indent(10.0)
            imgui.text(elem.content)
            imgui.unindent(10.0)
            return
        self._wrapped(elem.content)

    def _wrapped(self, content: str) -> None:
        """Draw ``content`` wrapped where the reader can see it end.

        In a window that scrolls sideways, ImGui wraps at the width of the
        widest thing in it, which may be far past the visible edge.
        """
        window = imgui.internal.get_current_window()
        edge = window.inner_rect.max.x - window.window_padding.x
        past_the_edge = (
            bool(window.flags & imgui.WindowFlags_.horizontal_scrollbar.value)
            # A window sizing itself to its content has no visible edge yet.
            and window.auto_fit_frames_x <= 0
            # A table cell has its own edge, and may itself be out of view.
            and imgui.internal.get_current_table() is None
            and window.work_rect.max.x > edge > imgui.get_cursor_screen_pos().x
        )
        if not past_the_edge:
            imgui.text_wrapped(content)
            return
        # The wrap position is window-local: ImGui takes the scroll off it.
        imgui.push_text_wrap_pos(edge - window.pos.x + window.scroll.x)
        try:
            imgui.text_wrapped(content)
        finally:
            imgui.pop_text_wrap_pos()

    def _emit_style_colored(
        self, content: str, style: str | None, color: _Rgba | None
    ) -> None:
        if color is not None or style is None:
            self._wrapped(content)
            return
        rgba = getattr(WornPalette.current(), self._STYLE_ROLES[style]).as_tuple()
        imgui.push_style_color(imgui.Col_.text.value, ImVec4(*rgba))
        try:
            self._wrapped(content)
        finally:
            imgui.pop_style_color()
