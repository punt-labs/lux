"""The paintable text of a markdown block: dedented, embeds resolved."""

from __future__ import annotations

import re
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Final, Self, final

from punt_lux.display.element_cache import ElementCache
from punt_lux.display.embed_limit import EmbedLimit
from punt_lux.display.markdown_cell_ends import CellEnds
from punt_lux.display.markdown_files import MarkdownFiles

if TYPE_CHECKING:
    from punt_lux.display.markdown_reports import MarkdownReports
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownTexts"]

# The "![[" that opens an embed alone on its line.
_EMBED_OPENING: Final = re.compile(r"^([^\S\n]*)!\[\[", re.MULTILINE)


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
            cells = CellEnds(math=elem.features.dialect.latex)
            text = self._resolved(self._reports, elem)
            self._made.put(key, cells.marked(text))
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
        resolve = imgui_bundle.rich_md.resolve_transclusions
        # An embed must name a file beside or below a document, so the text is
        # given a (never read) name inside the root.
        document = str(Path(root, sources.base, "document.md"))

        def embedded() -> str:
            limit = EmbedLimit(
                files.text, resolve, root, most_text=MarkdownFiles.MAX_BYTES
            )
            if limit.is_exceeded_by(text, document):
                reports.warn_once(
                    "embeds",
                    "markdown embeds not shown: too many or too large embedded files",
                    elem.id,
                )
                # Escaped, so no later render can expand them either.
                return _EMBED_OPENING.sub(r"\1\\![[", text)
            return resolve(text, files.text, document, root)

        return reports.attempt(elem.id, "resolving embeds", embedded, text)
