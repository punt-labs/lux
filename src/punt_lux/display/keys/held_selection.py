"""HeldSelection -- whether the focused frame shows text selected to copy."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Self, final

import imgui_bundle

from punt_lux.display.live_context import LiveContext

if TYPE_CHECKING:
    from imgui_bundle import imgui

__all__ = ["HeldSelection"]


@final
class HeldSelection:
    """Look for a selection's highlight in what the focused frame last painted.

    A document's text and a code block keep their selections to themselves, so
    the highlight is the one sign of them. Only the focused window is read: a
    highlight left in another window stays painted, but its copy chord is dead.
    Ask before the window begins again, while its draw list still holds the last
    frame.
    """

    __slots__ = ("_imgui",)

    _COPY_BUTTON: ClassVar[str] = "copy_overlay"  # the button's window name

    _imgui: Any  # imgui_bundle ships no type stubs

    def __new__(cls, imgui: Any) -> Self:
        """Read selections through ``imgui``."""
        self = super().__new__(cls)
        self._imgui = imgui
        return self

    def exists(self) -> bool:
        """Return whether the window with ImGui's focus highlights any text."""
        focused = LiveContext().focused_window
        return focused is not None and self._paints(focused, self._inks())

    def is_in_code_block(self) -> bool:
        """Return whether the focus is in a code block's editor.

        The markdown library gives each one a sideways-scrolling child window
        with a copy button's window beside it.
        """
        focused = LiveContext().focused_window
        if focused is None:
            return False
        flags = self._imgui.WindowFlags_
        editor = int(flags.child_window.value | flags.horizontal_scrollbar.value)
        return focused.flags & editor == editor and any(
            self._COPY_BUTTON in sibling.name
            for sibling in focused.parent_window.dc.child_windows
        )

    def _inks(self) -> frozenset[int]:
        """Return the colours ImGui and the code editor highlight with."""
        document = self._imgui.get_color_u32(self._imgui.Col_.text_selected_bg.value)
        editor = imgui_bundle.imgui_color_text_edit.TextEditor
        code = (
            palette().get(editor.Color.selection)
            for palette in (editor.get_dark_palette, editor.get_light_palette)
        )
        return frozenset((document, *code))

    @staticmethod
    def _paints(window: imgui.internal.Window, inks: frozenset[int]) -> bool:
        vertices = window.draw_list.vtx_buffer
        return any(vertices[n].col in inks for n in range(vertices.size()))
