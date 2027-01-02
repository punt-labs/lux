"""Everything rich_md calls into or is configured by on the Display, in one place."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.heading_folds import HeadingFolds
from punt_lux.display.image_downloads import ImageDownloads
from punt_lux.display.markdown_body import MarkdownBody
from punt_lux.display.markdown_contexts import MarkdownContexts
from punt_lux.display.markdown_font import MarkdownFont
from punt_lux.display.markdown_images import MarkdownImages
from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.display.markdown_source_view import MarkdownSourceView
from punt_lux.display.markdown_texts import MarkdownTexts

if TYPE_CHECKING:
    import imgui_bundle

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.replica.widget_state import WidgetState
    from punt_lux.wire.model.elements.markdown import MarkdownElement
    from punt_lux.wire.model.elements.markdown_option_groups import (
        MarkdownDialect,
        MarkdownSizes,
    )
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["MarkdownHost"]


@final
class MarkdownHost:
    """The Display's markdown services: click routing, image policy and contexts."""

    _links: MarkdownLinks
    _images: MarkdownImages
    _contexts: MarkdownContexts
    _texts: MarkdownTexts
    _folds: HeadingFolds
    _sources: MarkdownSourceView
    _reports: MarkdownReports
    __slots__ = (
        "_contexts",
        "_folds",
        "_images",
        "_links",
        "_reports",
        "_sources",
        "_texts",
    )

    def __new__(cls, links: MarkdownLinks, reports: MarkdownReports) -> Self:
        self = super().__new__(cls)
        self._links = links
        self._reports = reports
        self._images = MarkdownImages(links, ImageDownloads(), reports)
        self._contexts = MarkdownContexts(links, self._images, MarkdownFont(), reports)
        self._texts = MarkdownTexts(reports)
        self._folds = HeadingFolds()
        self._sources = MarkdownSourceView()
        return self

    @classmethod
    def over_desktop(cls, record_error: ErrorRecorder) -> Self:
        """Return a host that opens web links in the desktop browser."""
        reports = MarkdownReports(record_error)
        return cls(MarkdownLinks.over_desktop(record_error, reports), reports)

    @classmethod
    def detached(cls) -> Self:
        """Return a host that opens nothing and records nothing, for a bare renderer."""
        return cls(MarkdownLinks.detached(), MarkdownReports.detached())

    def paint(
        self, elem: MarkdownElement, scene: HubScopedKey, state: WidgetState
    ) -> None:
        """Paint ``elem`` in the rich_md context its features ask for.

        ``state`` is its scene's, where the Display keeps what the reader saw.
        """
        with (
            self._links.painting(elem, scene),
            self._contexts.using(elem.features, elem.id),
        ):
            body = MarkdownBody(elem, self._texts, self._folds, state)
            if not body.fill(self._sources, scene):
                body.paint()

    def forget(self, elem_ids: frozenset[str]) -> None:
        """Drop what was learned about ``elem_ids``: a scene for them just arrived."""
        self._texts.forget(elem_ids)
        self._images.forget(elem_ids)
        self._reports.forget(elem_ids)

    def options(
        self, dialect: MarkdownDialect, sizes: MarkdownSizes
    ) -> imgui_bundle.rich_md.MarkdownOptions:
        """Return the options rich_md's default context starts with."""
        return self._contexts.options(dialect, sizes)

    def install_downloader(self) -> None:
        """Replace rich_md's own image downloader with the policed one."""
        self._images.install_downloader()
