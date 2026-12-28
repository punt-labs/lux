"""The paintable text of a markdown block: dedented, embeds resolved."""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.element_cache import ElementCache
from punt_lux.display.markdown_files import MarkdownFiles

if TYPE_CHECKING:
    from punt_lux.display.markdown_reports import MarkdownReports
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownTexts"]


@final
class MarkdownTexts:
    """Give each block its paintable text, reading embed files once per content.

    The key is the element, its content and its sources, so a change to either
    reads again and an unchanged block never touches the disk while it
    paints. The table is bounded; the oldest entry goes first.
    """

    _reports: MarkdownReports
    _made: ElementCache[str]
    __slots__ = ("_made", "_reports")

    LIMIT: ClassVar[int] = 64

    def __new__(cls, reports: MarkdownReports) -> Self:
        self = super().__new__(cls)
        self._reports = reports
        self._made = ElementCache(self.LIMIT)
        return self

    def of(self, elem: MarkdownElement) -> str:
        """Return the text ``elem`` paints."""
        key = (elem.id, elem.content, *elem.features.sources.read_key)
        if key not in self._made:
            self._made.put(key, self._resolved(self._reports, elem))
        return self._made[key]

    def forget(self, elem_ids: frozenset[str]) -> None:
        """Drop the texts of ``elem_ids``, so the next paint reads its embeds again."""
        self._made.forget(elem_ids)

    @staticmethod
    def _resolved(reports: MarkdownReports, elem: MarkdownElement) -> str:
        """Return the source with its common indent removed and its embeds resolved."""
        import imgui_bundle  # optional extra, absent on stripped builds

        text = textwrap.dedent(elem.content)
        sources = elem.features.sources
        if not (root := sources.files_root):
            return text
        files = MarkdownFiles(sources, reports, elem.id)
        # An embed must name a file beside or below a document, so the text is
        # given a (never read) name inside the root.
        return reports.attempt(
            elem.id,
            "resolving embeds",
            lambda: imgui_bundle.rich_md.resolve_transclusions(
                text, files.text, str(Path(root, sources.base, "document.md")), root
            ),
            text,
        )
