"""One rich_md context per dialect: the parser options a markdown block asked for."""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.fenced_tables import FencedTable
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownDialect

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from imgui_bundle import rich_md

    from punt_lux.display.markdown_font import MarkdownFont
    from punt_lux.display.markdown_images import MarkdownImages
    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.wire.model.elements.markdown_features import FencedKind

__all__ = ["MarkdownContexts"]

type ContextKey = tuple[MarkdownDialect, tuple[FencedKind, ...]]

_DEFAULT: ContextKey = (MarkdownDialect(), ())


@final
class MarkdownContexts:
    """Make rich_md current with the options of the block about to paint.

    rich_md keeps LaTeX, autolinks, sub/superscripts and the rest per context,
    so a block that differs from the default gets a context of its own, made on
    first use and kept. The context the application started with serves every
    block that asks for nothing special.
    """

    _links: MarkdownLinks
    _images: MarkdownImages
    _font: MarkdownFont
    _default: rich_md.Context | None  # unknown until the first block paints
    _made: dict[ContextKey, rich_md.Context]
    __slots__ = ("_default", "_font", "_images", "_links", "_made")

    def __new__(
        cls, links: MarkdownLinks, images: MarkdownImages, font: MarkdownFont
    ) -> Self:
        self = super().__new__(cls)
        self._links = links
        self._images = images
        self._font = font
        self._default = None
        self._made = {}
        return self

    def options(
        self, dialect: MarkdownDialect, register: Callable[[str], None]
    ) -> rich_md.MarkdownOptions:
        """Return rich_md's options for ``dialect``, wired to this Display."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        options = rich_md.MarkdownOptions()
        options.with_latex = dialect.latex
        options.autolinks = dialect.autolinks
        options.hard_soft_breaks = dialect.hard_breaks
        options.subscripts = dialect.subscripts
        options.superscripts = dialect.superscripts
        options.highlight = dialect.highlight
        options.foldable_headings = dialect.foldable_headings
        options.foldable_headings_min_level = dialect.foldable_min_level
        self._font.apply_to(options, register)
        self._links.install(options, wikilinks=dialect.wikilinks)
        self._images.install(options)
        return options

    @contextmanager
    def using(
        self, dialect: MarkdownDialect, fenced: tuple[FencedKind, ...]
    ) -> Generator[None]:
        """Make the context for ``dialect`` current while a block paints."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        if self._default is None:
            self._default = rich_md.get_current_context()
        key: ContextKey = (dialect, fenced)
        if key == _DEFAULT:
            rich_md.set_current_context(self._default)
        else:
            rich_md.set_current_context(self._context(key))
        try:
            yield
        finally:
            rich_md.set_current_context(self._default)

    def close(self) -> None:
        """Destroy every context this made; call while the GPU backend is alive."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        for context in self._made.values():
            rich_md.destroy_context(context)
        self._made.clear()

    def _context(self, key: ContextKey) -> rich_md.Context:
        """Return the context for ``key``, making it on first use."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        found = self._made.get(key)
        if found is not None:
            return found
        dialect, fenced = key
        context = rich_md.create_context(self.options(dialect, lambda _dir: None))
        # A new context is not current while another exists, and renderers
        # register on the current one.
        rich_md.set_current_context(context)
        for kind in fenced:
            rich_md.register_fenced_block_renderer(kind, FencedTable.drawing(kind))
        self._made[key] = context
        return context
