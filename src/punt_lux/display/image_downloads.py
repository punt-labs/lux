"""Download ``http(s)`` images for markdown, off the render thread."""

from __future__ import annotations

import ipaddress
import socket
import threading
import urllib.request
from concurrent.futures import Future, ThreadPoolExecutor
from typing import TYPE_CHECKING, ClassVar, Self, final
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from imgui_bundle import rich_md

__all__ = ["ImageDownloads"]


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: the address checked is the address fetched."""

    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        return None


@final
class ImageDownloads:
    """Fetch images by URL for rich_md, which asks again every frame until it is told.

    The first ask starts a fetch in a worker thread and answers *downloading*; a
    later ask answers *ready* with the bytes, or *failed* with the reason. Only
    ``http`` and ``https`` URLs whose host resolves to a public address are
    fetched, so an agent's markdown cannot make the Display host reach its own
    or its neighbours' private services. A fetch takes at most ``MAX_BYTES`` and
    ``TIMEOUT_SECONDS``.
    """

    _pool: ThreadPoolExecutor
    _fetches: dict[str, Future[bytes]]
    _lock: threading.Lock
    __slots__ = ("_fetches", "_lock", "_pool")

    MAX_BYTES: ClassVar[int] = 8_000_000
    TIMEOUT_SECONDS: ClassVar[float] = 10.0

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="md-image")
        self._fetches = {}
        self._lock = threading.Lock()
        return self

    def download(self, url: str) -> rich_md.MarkdownDownloadResult:
        """Return the state of the download of ``url``, starting it on first ask."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        result = rich_md.MarkdownDownloadResult()
        with self._lock:
            fetch = self._fetches.get(url)
            if fetch is None:
                fetch = self._pool.submit(self.fetch, url)
                self._fetches[url] = fetch
        if not fetch.done():
            result.status = rich_md.MarkdownDownloadStatus.downloading
            return result
        failure = fetch.exception()
        if failure is not None:
            result.status = rich_md.MarkdownDownloadStatus.failed
            result.error_message = str(failure)
            return result
        result.fill_from_bytes(fetch.result())
        result.status = rich_md.MarkdownDownloadStatus.ready
        return result

    def refuse(self) -> rich_md.MarkdownDownloadResult:
        """Return the answer for an element that did not turn image downloads on."""
        from imgui_bundle import rich_md  # optional extra, absent on stripped builds

        result = rich_md.MarkdownDownloadResult()
        result.status = rich_md.MarkdownDownloadStatus.failed
        result.error_message = "image downloads are off for this element"
        return result

    def close(self) -> None:
        """Stop accepting fetches; running ones finish on their own."""
        self._pool.shutdown(wait=False, cancel_futures=True)

    @classmethod
    def fetch(cls, url: str) -> bytes:
        """Fetch ``url`` or raise ``ValueError`` saying why it may not be."""
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            msg = "only http and https image URLs are fetched"
            raise ValueError(msg)
        cls._require_public(parts.hostname)
        request = urllib.request.Request(url, headers={"User-Agent": "lux-display"})
        opener = urllib.request.build_opener(_NoRedirects)
        with opener.open(request, timeout=cls.TIMEOUT_SECONDS) as reply:
            data: bytes = reply.read(cls.MAX_BYTES + 1)
        if len(data) > cls.MAX_BYTES:
            msg = "image is too large"
            raise ValueError(msg)
        return data

    @staticmethod
    def _require_public(host: str) -> None:
        """Raise ``ValueError`` unless every address ``host`` resolves to is public."""
        for info in socket.getaddrinfo(host, None):
            if not ipaddress.ip_address(info[4][0]).is_global:
                msg = "image host is not a public address"
                raise ValueError(msg)
