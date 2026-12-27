"""Which images a markdown block may show: files below one root, URLs if asked."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final
from urllib.parse import urlsplit

from punt_lux.display.element_cache import ElementCache
from punt_lux.display.markdown_files import MarkdownFiles

if TYPE_CHECKING:
    from pathlib import Path

    import imgui_bundle

    from punt_lux.display.image_downloads import ImageDownloads
    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.display.markdown_reports import MarkdownReports
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownImages"]


@final
class MarkdownImages:
    """Answer rich_md's image requests for the block being painted.

    An image path is read only from below the block's ``files_root``; an
    ``http(s)`` URL is downloaded only when the block set ``image_urls``. A block
    that names neither shows no image, the rest of its text still paints, and
    the reason is recorded once. Which file a path names is worked out once.
    """

    _links: MarkdownLinks
    _downloads: ImageDownloads
    _reports: MarkdownReports
    _found: ElementCache[Path | None]  # None: the path may not be read
    __slots__ = ("_downloads", "_found", "_links", "_reports")

    KEPT: ClassVar[int] = 256

    def __new__(
        cls,
        links: MarkdownLinks,
        downloads: ImageDownloads,
        reports: MarkdownReports,
    ) -> Self:
        self = super().__new__(cls)
        self._links = links
        self._downloads = downloads
        self._reports = reports
        self._found = ElementCache(self.KEPT)
        return self

    def load(self, path: str) -> imgui_bundle.rich_md.MarkdownImage | None:
        """Return the image ``path`` names for the block being painted, or None."""
        elem = self._links.active
        if elem is None:
            return None
        return self._reports.attempt(
            elem.id, "loading an image", lambda: self._image(elem, path), None
        )

    def _image(
        self, elem: MarkdownElement, path: str
    ) -> imgui_bundle.rich_md.MarkdownImage | None:
        import imgui_bundle  # optional extra, absent on stripped builds

        if imgui_bundle.rich_md.is_web_url(path):
            if elem.features.sources.image_urls:
                return imgui_bundle.rich_md.on_image_default(path)
            self._reports.warn_once(
                path, "image URL not shown: sources.image_urls is off", elem.id
            )
            return None
        found = self._file(elem, path)
        return (
            None if found is None else imgui_bundle.rich_md.on_image_default(str(found))
        )

    def download(self, url: str) -> imgui_bundle.rich_md.MarkdownDownloadResult:
        """Return the state of a URL image, refusing a block that did not ask."""
        import imgui_bundle  # optional extra, absent on stripped builds

        elem = self._links.active
        if elem is None or not elem.features.sources.image_urls:
            return self._downloads.refuse()
        result = self._downloads.download(url)
        if result.status == imgui_bundle.rich_md.MarkdownDownloadStatus.failed:
            self._reports.warn_once(
                url,
                f"image from {urlsplit(url).hostname} not shown: "
                f"{result.error_message}",
                elem.id,
            )
        return result

    def forget(self, elem_ids: frozenset[str]) -> None:
        """Drop the files found for ``elem_ids``, so a file written since is seen."""
        self._found.forget(elem_ids)

    def install_downloader(self) -> None:
        """Replace rich_md's own downloader, which fetches any URL for any block."""
        import imgui_bundle  # optional extra, absent on stripped builds

        imgui_bundle.rich_md.set_download_function(self.download)

    def _file(self, elem: MarkdownElement, path: str) -> Path | None:
        """Return the file ``path`` names below the block's root, or None."""
        root = elem.features.sources.files_root
        key = (elem.id, root, path)
        if key in self._found:
            return self._found[key]
        found = self._read_allowed(self._reports, elem, root, path)
        if self._is_settled(root, path, found):
            self._found.put(key, found)
        return found

    @staticmethod
    def _is_settled(root: str, path: str, found: Path | None) -> bool:
        """Return whether the answer holds until the scene returns.

        A file that is merely absent may be written later, so its answer does
        not; a file found, or one policy bars, stays so.
        """
        return bool(root) and (found is not None or MarkdownFiles.is_barred(root, path))

    @staticmethod
    def _read_allowed(
        reports: MarkdownReports, elem: MarkdownElement, root: str, path: str
    ) -> Path | None:
        if not root:
            reports.warn_once(
                path,
                f"image {path!r} not shown: the element has no sources.files_root",
                elem.id,
            )
            return None
        return MarkdownFiles(root, reports, elem.id).image(path)
