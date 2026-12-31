"""Draw a block that is one code listing over all the height its pane has left."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Final, Self, final

import imgui_bundle
from imgui_bundle import imgui

from punt_lux.display.element_cache import ElementCache
from punt_lux.display.line_arrival import MarkedEditor
from punt_lux.display.live_context import LiveContext
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FencedListing", "MarkdownSourceView"]

_OPENING: Final = re.compile(r"(`{3,}|~{3,})[ \t]*([^\s`]*)[^\n`]*")
# The editor knows a language by a file suffix; these fences say the name.
_SUFFIXES: Final = {"python": "py", "markdown": "md", "csharp": "cs"}


@dataclass(frozen=True, slots=True)
class FencedListing:
    """The language and code of a text that is one fenced block and nothing else."""

    language: str  # the fence's first word; empty when it has none
    code: str

    @classmethod
    def of(cls, text: str) -> Self | None:
        """Return the listing ``text`` is, or None when it holds anything else."""
        # None is an answer, not a failure: prose is not a listing.
        first, _, rest = text.strip("\n").partition("\n")
        opening = _OPENING.fullmatch(first.rstrip())
        if opening is None:
            return None
        fence, language = opening.groups()
        closing = re.compile(rf"^ {{0,3}}{fence[0]}{{{len(fence)},}}[ \t]*$", re.M)
        closed = closing.search(rest)
        if closed is None or rest[closed.end() :].strip():
            return None
        return cls(language.lower(), rest[: closed.start()].removesuffix("\n"))


@final
class MarkdownSourceView:
    """Keep an editor per listing, so each holds its scroll and selection."""

    _editors: ElementCache[MarkedEditor[imgui_bundle.imgui_color_text_edit.TextEditor]]
    __slots__ = ("_editors",)

    LIMIT: ClassVar[int] = 32
    MIN_LINES: ClassVar[int] = 5
    # In a frame that sizes to its content there is no height left to take.
    FITTED_LINES: ClassVar[int] = 30

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._editors = ElementCache(cls.LIMIT)
        return self

    def draw(
        self,
        listing: FencedListing,
        elem_id: str,
        scene: HubScopedKey,
        state: WidgetState,
    ) -> MarkedEditor[imgui_bundle.imgui_color_text_edit.TextEditor]:
        """Draw ``listing`` to the bottom of the window being built.

        ``state`` is the scene's. Return the editor that drew it.
        """
        marked = self._marked(listing, (elem_id, repr(scene)), state)
        editor = marked.editor
        text_editor = imgui_bundle.imgui_color_text_edit.TextEditor
        editor.set_palette(
            text_editor.get_light_palette()
            if sum(WornPalette.current().frame.bytes) > 384
            else text_editor.get_dark_palette()
        )
        font = imgui_bundle.rich_md.get_code_font()
        imgui.push_font(font.font, font.size)
        try:
            line = imgui.get_text_line_height_with_spacing()
            if LiveContext().is_fitting_content:
                height = line * min(editor.get_line_count() + 1, self.FITTED_LINES)
            else:
                # One pixel short, so the edge drawn around the block shows.
                room = imgui.get_content_region_avail().y - 1.0
                height = max(room, line * self.MIN_LINES)
            editor.render(f"##listing-{elem_id}", imgui.ImVec2(0.0, height))
        finally:
            imgui.pop_font()
        return marked

    def _marked(
        self, listing: FencedListing, owner: tuple[str, str], state: WidgetState
    ) -> MarkedEditor[imgui_bundle.imgui_color_text_edit.TextEditor]:
        key = (*owner, listing.language, listing.code)
        # A window closed and opened again starts with a new editor, unmarked.
        if key not in self._editors or not self._editors[key].belongs_to(state):
            text_editor = imgui_bundle.imgui_color_text_edit.TextEditor
            editor = text_editor()
            editor.set_text(listing.code)
            editor.set_read_only_enabled(True)
            editor.set_show_whitespaces_enabled(False)
            editor.set_show_current_line_highlight_enabled(False)
            suffix = _SUFFIXES.get(listing.language, listing.language)
            found = text_editor.lookup_language_by_extension(f".{suffix}")
            if found is not None:
                editor.set_language(found)
            self._editors.put(key, MarkedEditor(editor, state))
        return self._editors[key]
