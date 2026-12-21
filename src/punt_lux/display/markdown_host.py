"""Everything rich_md calls into or is configured by on the Display, in one place."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.image_downloads import ImageDownloads
from punt_lux.display.markdown_contexts import MarkdownContexts
from punt_lux.display.markdown_font import MarkdownFont
from punt_lux.display.markdown_images import MarkdownImages
from punt_lux.display.markdown_links import MarkdownLinks

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder

__all__ = ["MarkdownHost"]


@final
class MarkdownHost:
    """The Display's markdown services: click routing, image policy and contexts."""

    _links: MarkdownLinks
    _images: MarkdownImages
    _contexts: MarkdownContexts
    __slots__ = ("_contexts", "_images", "_links")

    def __new__(cls, links: MarkdownLinks) -> Self:
        self = super().__new__(cls)
        self._links = links
        self._images = MarkdownImages(links, ImageDownloads())
        self._contexts = MarkdownContexts(links, self._images, MarkdownFont())
        return self

    @classmethod
    def over_desktop(cls, record_error: ErrorRecorder) -> Self:
        """Return a host that opens web links in the desktop browser."""
        return cls(MarkdownLinks.over_desktop(record_error))

    @classmethod
    def detached(cls) -> Self:
        """Return a host that opens nothing and records nothing, for a bare renderer."""
        return cls(MarkdownLinks.detached())

    @property
    def links(self) -> MarkdownLinks:
        """Return the router for clicks in rendered markdown."""
        return self._links

    @property
    def images(self) -> MarkdownImages:
        """Return the image policy of the block being painted."""
        return self._images

    @property
    def contexts(self) -> MarkdownContexts:
        """Return the rich_md contexts, one per dialect."""
        return self._contexts
