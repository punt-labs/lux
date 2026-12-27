"""One rich_md context per dialect: the parser options a markdown block asked for."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.context_options import ContextOptions
from punt_lux.display.fenced_tables import FencedTable
from punt_lux.display.fonts import FontLoader

if TYPE_CHECKING:
    from collections.abc import Generator
    from contextlib import AbstractContextManager

    from imgui_bundle import rich_md

    from punt_lux.display.loaded_face import LoadedFace
    from punt_lux.display.markdown_font import MarkdownFont
    from punt_lux.display.markdown_images import MarkdownImages
    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.display.markdown_reports import MarkdownReports
    from punt_lux.wire.model.elements.markdown_features import (
        FencedKind,
        MarkdownFeatures,
    )
    from punt_lux.wire.model.elements.markdown_option_groups import (
        MarkdownDialect,
        MarkdownSizes,
    )

__all__ = ["MarkdownContexts"]

type ContextKey = tuple[MarkdownDialect, tuple[FencedKind, ...], MarkdownSizes]


@final
class MarkdownContexts:
    """Make rich_md current with the options of the block about to paint.

    rich_md keeps LaTeX, autolinks, sub/superscripts and the rest per context,
    so each combination blocks ask for gets a context, made on first use and kept.
    A context reads its fonts once, so a change of interface face ends them all.
    The one the application started with paints nothing: it was made before there
    were fonts, and it outlives every face. An option this build lacks (formulas,
    image downloads) is reported once for the block that asked.
    """

    _options: ContextOptions
    _reports: MarkdownReports
    _tables: FencedSupport
    _started: rich_md.Context | None  # unknown until the first block paints
    _face: LoadedFace | None  # what the contexts made so far draw in
    _made: dict[ContextKey, rich_md.Context]
    __slots__ = ("_face", "_made", "_options", "_reports", "_started", "_tables")

    def __new__(
        cls,
        links: MarkdownLinks,
        images: MarkdownImages,
        font: MarkdownFont,
        reports: MarkdownReports,
    ) -> Self:
        self = super().__new__(cls)
        self._options = ContextOptions(font, links, images)
        self._reports = reports
        self._tables = FencedSupport(links, reports)
        self._started = None
        self._face = None
        self._made = {}
        return self

    def options(
        self, dialect: MarkdownDialect, sizes: MarkdownSizes
    ) -> rich_md.MarkdownOptions:
        """Return rich_md's options for ``dialect``, wired to this Display."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        options = rich_md.MarkdownOptions()
        self._options.apply(options, dialect, sizes)
        return options

    @contextmanager
    def using(self, features: MarkdownFeatures, elem_id: str) -> Generator[None]:
        """Make the context for the block's features current while it paints."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        if self._started is None:
            self._started = rich_md.get_current_context()
        self._warn_missing(self._reports, features, elem_id)
        self._follow_face()
        context = self._context((features.dialect, features.fenced, features.sizes))
        rich_md.set_current_context(context)
        self._options.resize(rich_md.get_font_options(), features.sizes)
        rich_md.push_selectable_text(features.selectable)
        try:
            yield
        finally:
            rich_md.pop_selectable_text()
            rich_md.set_current_context(self._started)

    def close(self) -> None:
        """Destroy every context this made; call while the GPU backend is alive."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        for context in self._made.values():
            rich_md.destroy_context(context)
        self._made.clear()

    def _follow_face(self) -> None:
        """End the contexts that draw in a face since released."""
        if self._face is not FontLoader.face:
            self.close()
            self._face = FontLoader.face

    @staticmethod
    def _warn_missing(
        reports: MarkdownReports, features: MarkdownFeatures, elem_id: str
    ) -> None:
        """Record once each option the block asked for that this build cannot do."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        if features.dialect.latex and not rich_md.has_latex():
            reports.warn_once(
                "latex", "formulas are not available in this build", elem_id
            )
        if features.sources.image_urls and not rich_md.has_url_images():
            reports.warn_once(
                "image_urls", "image downloads are not available in this build", elem_id
            )

    def _context(self, key: ContextKey) -> rich_md.Context:
        """Return the context for ``key``, making it on first use."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        found = self._made.get(key)
        if found is not None:
            return found
        dialect, fenced, sizes = key
        options = rich_md.MarkdownOptions()
        self._options.apply(options, dialect, sizes)
        context = rich_md.create_context(options)
        # A new context is not current while another exists, and renderers
        # register on the current one.
        rich_md.set_current_context(context)
        for kind in fenced:
            rich_md.register_fenced_block_renderer(
                kind, FencedTable.drawing(kind, self._tables)
            )
        self._made[key] = context
        return context


@final
class FencedSupport:
    """A fenced table's host: reports, guard and bold face, for the block painting."""

    _links: MarkdownLinks
    _reports: MarkdownReports
    __slots__ = ("_links", "_reports")

    def __new__(cls, links: MarkdownLinks, reports: MarkdownReports) -> Self:
        self = super().__new__(cls)
        self._links = links
        self._reports = reports
        return self

    def broken(self, kind: FencedKind, block_id: str) -> None:
        """Warn once that the ``kind`` block ``block_id`` could not be parsed."""
        elem = self._links.active
        if elem is not None:
            self._reports.warn_once(
                f"table:{block_id}", f"a {kind} block could not be parsed", elem.id
            )

    def guarding(self) -> AbstractContextManager[None]:
        """Return a guard that records a fault in drawing a table, once."""
        elem = self._links.active
        if elem is None:
            return nullcontext()
        return self._reports.guarding(elem.id, "drawing a table")

    @staticmethod
    def bold_face() -> rich_md.SizedFont:
        """Return the face rich_md draws bold text in."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        return rich_md.get_font(rich_md.MarkdownFontSpec(bold_=True))
