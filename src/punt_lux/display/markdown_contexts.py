"""One rich_md context per dialect: the parser options a markdown block asked for."""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.context_options import ContextOptions
from punt_lux.display.fenced_tables import FencedTable
from punt_lux.wire.model.elements.markdown_option_groups import (
    MarkdownDialect,
    MarkdownSizes,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from contextlib import AbstractContextManager

    import imgui_bundle

    from punt_lux.display.markdown_font import MarkdownFont
    from punt_lux.display.markdown_images import MarkdownImages
    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.display.markdown_reports import MarkdownReports
    from punt_lux.wire.model.elements.markdown_features import (
        FencedKind,
        MarkdownFeatures,
    )

__all__ = ["MarkdownContexts"]

type ContextKey = tuple[MarkdownDialect, tuple[FencedKind, ...], MarkdownSizes]

_DEFAULT: ContextKey = (MarkdownDialect(), (), MarkdownSizes())


@final
class MarkdownContexts:
    """Make rich_md current with the options of the block about to paint.

    rich_md keeps LaTeX, autolinks, sub/superscripts and the rest per context,
    so a block that differs from the default gets a context of its own, made on
    first use and kept. The context the application started with serves every
    block that asks for nothing special. An option this build lacks (formulas,
    image downloads) is reported once for the block that asked.
    """

    _options: ContextOptions
    _reports: MarkdownReports
    _tables: FencedSupport
    _default: (
        imgui_bundle.rich_md.Context | None
    )  # unknown until the first block paints
    _made: dict[ContextKey, imgui_bundle.rich_md.Context]
    __slots__ = ("_default", "_made", "_options", "_reports", "_tables")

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
        self._default = None
        self._made = {}
        return self

    def options(
        self,
        dialect: MarkdownDialect,
        sizes: MarkdownSizes,
        register: Callable[[str], None],
    ) -> imgui_bundle.rich_md.MarkdownOptions:
        """Return rich_md's options for ``dialect``, wired to this Display."""
        import imgui_bundle  # optional extra, absent on stripped builds

        options = imgui_bundle.rich_md.MarkdownOptions()
        self._options.apply(options, dialect, sizes, register)
        return options

    @contextmanager
    def using(self, features: MarkdownFeatures, elem_id: str) -> Generator[None]:
        """Make the context for the block's features current while it paints."""
        import imgui_bundle  # optional extra, absent on stripped builds

        if self._default is None:
            self._default = imgui_bundle.rich_md.get_current_context()
        self._warn_missing(self._reports, features, elem_id)
        key: ContextKey = (features.dialect, features.fenced, features.sizes)
        if key == _DEFAULT:
            imgui_bundle.rich_md.set_current_context(self._default)
        else:
            imgui_bundle.rich_md.set_current_context(self._context(key))
        try:
            yield
        finally:
            imgui_bundle.rich_md.set_current_context(self._default)

    def close(self) -> None:
        """Destroy every context this made; call while the GPU backend is alive."""
        import imgui_bundle  # optional extra, absent on stripped builds

        for context in self._made.values():
            imgui_bundle.rich_md.destroy_context(context)
        self._made.clear()

    @staticmethod
    def _warn_missing(
        reports: MarkdownReports, features: MarkdownFeatures, elem_id: str
    ) -> None:
        """Record once each option the block asked for that this build cannot do."""
        import imgui_bundle  # optional extra, absent on stripped builds

        if features.dialect.latex and not imgui_bundle.rich_md.has_latex():
            reports.warn_once(
                "latex", "formulas are not available in this build", elem_id
            )
        if features.sources.image_urls and not imgui_bundle.rich_md.has_url_images():
            reports.warn_once(
                "image_urls", "image downloads are not available in this build", elem_id
            )

    def _context(self, key: ContextKey) -> imgui_bundle.rich_md.Context:
        """Return the context for ``key``, making it on first use."""
        import imgui_bundle  # optional extra, absent on stripped builds

        found = self._made.get(key)
        if found is not None:
            return found
        dialect, fenced, sizes = key
        options = imgui_bundle.rich_md.MarkdownOptions()
        self._options.apply(options, dialect, sizes, lambda _dir: None)
        context = imgui_bundle.rich_md.create_context(options)
        # A new context is not current while another exists, and renderers
        # register on the current one.
        imgui_bundle.rich_md.set_current_context(context)
        for kind in fenced:
            imgui_bundle.rich_md.register_fenced_block_renderer(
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
    def bold_face() -> imgui_bundle.rich_md.SizedFont:
        """Return the face rich_md draws bold text in."""
        import imgui_bundle  # optional extra, absent on stripped builds

        return imgui_bundle.rich_md.get_font(
            imgui_bundle.rich_md.MarkdownFontSpec(bold_=True)
        )
