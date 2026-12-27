"""Download ``http(s)`` images for markdown, off the render thread."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.pinned_fetch import PinnedFetch

if TYPE_CHECKING:
    import imgui_bundle

__all__ = ["ImageDownloads"]


@dataclass(slots=True)
class _Fetch:
    """One URL's download: its future, and when it was seen to fail."""

    future: Future[bytes]
    failed_at: float | None = None  # None while running or after success


@final
class _Fetches:
    """The URLs being fetched, failed or remembered, and the workers that fetch."""

    _pool: ThreadPoolExecutor
    _table: OrderedDict[str, _Fetch]
    _lock: threading.Lock
    _fetch: PinnedFetch
    __slots__ = ("_fetch", "_lock", "_pool", "_table")

    BACKOFF_SECONDS: ClassVar[float] = 30.0
    KEPT: ClassVar[int] = 256

    def __new__(cls, fetch: PinnedFetch) -> Self:
        self = super().__new__(cls)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="md-image")
        self._table = OrderedDict()
        self._lock = threading.Lock()
        self._fetch = fetch
        return self

    def poll(self, url: str) -> Future[bytes]:
        """Return the download of ``url``, noting when it was seen to fail.

        A delivered image is dropped from the table; a failure stays until its
        backoff has passed.
        """
        with self._lock:
            fetch = self._current(url)
            if fetch.future.done():
                if fetch.future.exception() is None:
                    del self._table[url]
                elif fetch.failed_at is None:
                    fetch.failed_at = time.monotonic()
            return fetch.future

    def close(self) -> None:
        """Stop accepting fetches; running ones finish on their own."""
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _current(self, url: str) -> _Fetch:
        """Return the fetch of ``url``, starting one if none ran or a failure aged."""
        fetch = self._table.get(url)
        if fetch is None or (
            fetch.failed_at is not None
            and time.monotonic() - fetch.failed_at > self.BACKOFF_SECONDS
        ):
            fetch = _Fetch(self._pool.submit(self._fetch.get, url))
            self._table[url] = fetch
            while len(self._table) > self.KEPT:
                self._table.popitem(last=False)
        return fetch


@final
class ImageDownloads:
    """Fetch images by URL for rich_md, which asks again every frame until it is told.

    The first ask starts a fetch in a worker thread and answers *downloading*; a
    later ask answers *ready* with the bytes, or *failed* with the reason. Only
    ``http`` and ``https`` URLs whose host resolves to public addresses are
    fetched, up to three redirects, each checked again. The bytes are handed over
    once and dropped, so the table holds no images; a failed URL may be tried
    again after ``BACKOFF_SECONDS``, and at most ``KEPT`` URLs are remembered.
    """

    _fetches: _Fetches
    __slots__ = ("_fetches",)

    MAX_BYTES: ClassVar[int] = 8_000_000
    TIMEOUT_SECONDS: ClassVar[float] = 10.0
    TOTAL_SECONDS: ClassVar[float] = 30.0
    BACKOFF_SECONDS: ClassVar[float] = _Fetches.BACKOFF_SECONDS
    KEPT: ClassVar[int] = _Fetches.KEPT

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._fetches = _Fetches(
            PinnedFetch(
                timeout=cls.TIMEOUT_SECONDS,
                total=cls.TOTAL_SECONDS,
                limit=cls.MAX_BYTES,
            )
        )
        return self

    def download(self, url: str) -> imgui_bundle.rich_md.MarkdownDownloadResult:
        """Return the state of the download of ``url``, starting it when due."""
        import imgui_bundle  # optional extra, absent on stripped builds

        result = imgui_bundle.rich_md.MarkdownDownloadResult()
        future = self._fetches.poll(url)
        if not future.done():
            result.status = imgui_bundle.rich_md.MarkdownDownloadStatus.downloading
        elif (failure := future.exception()) is not None:
            result.status = imgui_bundle.rich_md.MarkdownDownloadStatus.failed
            result.error_message = str(failure) or type(failure).__name__
        else:
            result.fill_from_bytes(future.result())
            result.status = imgui_bundle.rich_md.MarkdownDownloadStatus.ready
        return result

    @staticmethod
    def refuse() -> imgui_bundle.rich_md.MarkdownDownloadResult:
        """Return the answer for an element that did not turn image downloads on."""
        import imgui_bundle  # optional extra, absent on stripped builds

        result = imgui_bundle.rich_md.MarkdownDownloadResult()
        result.status = imgui_bundle.rich_md.MarkdownDownloadStatus.failed
        result.error_message = "image downloads are off for this element"
        return result

    def close(self) -> None:
        """Stop accepting fetches; running ones finish on their own."""
        self._fetches.close()
