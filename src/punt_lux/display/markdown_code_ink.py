"""CodeInk -- a markdown code block in the palette's colours, with an edge."""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, ClassVar, Self, final

from punt_lux.display.terminal.legible_text import LegibleText
from punt_lux.display.theme.worn_palette import WornPalette
from punt_lux.display.vertex_ink import VertexInk

if TYPE_CHECKING:
    from punt_lux.display.theme.palette import Palette

__all__ = ["CodeInk"]


@final
class CodeInk:
    """Dress the code blocks rich_md draws, each in a child window of its own.

    The editor inside takes no palette from us: its text is repainted, its
    current-line wash erased, its ground filled and a hairline drawn around it.
    A syntax colour keeps its hue and moves only as far as it must to read on
    that ground. The copy button stays.
    """

    _OVERLAY: ClassVar[str] = "copy_overlay"  # the copy button's own window
    # The editor's colour names, for what a program is written in and what
    # marks the current line.
    _SYNTAX: ClassVar[tuple[str, ...]] = (
        "keyword",
        "declaration",
        "number",
        "string",
        "punctuation",
        "preprocessor",
        "identifier",
        "qualified_separator",
        "comment",
    )
    _WASHES: ClassVar[tuple[str, ...]] = (
        "current_line_highlight",
        "current_line_highlight_border",
    )

    _imgui: Any  # imgui_bundle ships no type stubs
    _editor: Any  # its TextEditor class, the same
    __slots__ = ("_editor", "_imgui")

    def __new__(cls, imgui: Any, editor: Any) -> Self:
        """Build the dress of blocks drawn by ``editor`` through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        self._editor = editor
        return self

    @contextmanager
    def over(self) -> Generator[None]:
        """Hold around one markdown render into the current window."""
        window = self._imgui.internal.get_current_window()
        before = len(window.dc.child_windows)
        yield
        for child in list(window.dc.child_windows)[before:]:
            if self._OVERLAY not in child.name:
                self._dress(child)

    def syntax_inks(self, palette: Palette) -> Mapping[int, int]:
        """Return each library syntax colour with the one drawn in its place."""
        behind = palette.code.bytes
        inks: dict[int, int] = {}
        for library in self._libraries():
            for name in self._SYNTAX:
                packed: int = library.get(getattr(self._editor.Color, name))
                red, green, blue, _ = packed.to_bytes(4, "little")
                read = LegibleText.colour_for((red, green, blue), behind)
                inks[packed] = int.from_bytes(bytes((*read, 0xFF)), "little")
        return inks

    def _libraries(self) -> tuple[Any, Any]:
        """Return the editor's light and dark palettes; rich_md draws with either."""
        editor = self._editor
        return editor.get_light_palette(), editor.get_dark_palette()

    def _dress(self, child: Any) -> None:
        imgui, color = self._imgui, self._editor.Color
        palette = WornPalette.current()
        ink: int = imgui.color_convert_float4_to_u32(
            imgui.ImVec4(*palette.text.as_tuple())
        )
        libraries = self._libraries()
        plain = {library.get(color.text): ink for library in libraries}
        vertex_ink = VertexInk(imgui, {**self.syntax_inks(palette), **plain})
        washes = (
            library.get(getattr(color, name))
            for library in libraries
            for name in self._WASHES
        )
        # The washes go first: black ones share their colour with punctuation.
        vertex_ink.erase(child.draw_list, washes)
        vertex_ink.repaint(child.draw_list, 0)
        # ImGui draws a child's ground into this window's list and its text into
        # its own, so a fill here lies between them. The inner rect spares the
        # scrollbars.
        imgui.get_window_draw_list().add_rect_filled(
            child.inner_rect.min,
            child.inner_rect.max,
            imgui.get_color_u32(palette.code.as_tuple()),
        )
        imgui.get_window_draw_list().add_rect(
            imgui.ImVec2(child.pos.x - 1.0, child.pos.y - 1.0),
            imgui.ImVec2(
                child.pos.x + child.size.x + 1.0, child.pos.y + child.size.y + 1.0
            ),
            imgui.get_color_u32(palette.border.as_tuple()),
        )
