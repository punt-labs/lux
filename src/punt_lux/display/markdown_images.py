"""Which images a markdown block may show: files below one root, URLs if asked."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.markdown_files import MarkdownFiles

if TYPE_CHECKING:
    from imgui_bundle import rich_md

    from punt_lux.display.image_downloads import ImageDownloads
    from punt_lux.display.markdown_links import MarkdownLinks

__all__ = ["MarkdownImages"]


@final
class MarkdownImages:
    """Answer rich_md's image requests for the block being painted.

    An image path is read only from below the block's ``files_root``; an
    ``http(s)`` URL is downloaded only when the block set ``image_urls``. A block
    that names neither shows no image: the rest of its text still paints.
    """

    _links: MarkdownLinks
    _downloads: ImageDownloads
    __slots__ = ("_downloads", "_links")

    def __new__(cls, links: MarkdownLinks, downloads: ImageDownloads) -> Self:
        self = super().__new__(cls)
        self._links = links
        self._downloads = downloads
        return self

    def load(self, path: str) -> rich_md.MarkdownImage | None:
        """Return the image ``path`` names for the block being painted, or None."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        elem = self._links.active
        if elem is None:
            return None
        sources = elem.features.sources
        if rich_md.is_web_url(path):
            return rich_md.on_image_default(path) if sources.image_urls else None
        if not sources.files_root:
            return None
        found = MarkdownFiles(sources.files_root).image(path)
        return None if found is None else rich_md.on_image_default(str(found))

    def download(self, url: str) -> rich_md.MarkdownDownloadResult:
        """Return the state of a URL image, refusing a block that did not ask."""
        elem = self._links.active
        if elem is not None and elem.features.sources.image_urls:
            return self._downloads.download(url)
        return self._downloads.refuse()

    def install(self, options: rich_md.MarkdownOptions) -> None:
        """Route rich_md's image callback here."""
        options.callbacks.on_image = self.load

    def install_downloader(self) -> None:
        """Replace rich_md's own downloader, which fetches any URL for any block."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        rich_md.set_download_function(self.download)
