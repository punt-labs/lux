"""Open a link in the desktop browser without ever stalling the paint thread.

``webbrowser.open`` may wait for the browser to exit (a console ``BROWSER``
does), so the call runs on a daemon thread. A failure — no browser found, a
launch error — is recorded where ``error_ls`` shows it, naming the error type but
never the URL, which can carry a token or an address.
"""

from __future__ import annotations

import logging
import threading
import webbrowser
from typing import TYPE_CHECKING, Final, Self

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.display.display_log import ErrorRecorder

__all__ = ["BrowserOpener", "Starter"]

logger = logging.getLogger(__name__)

type Starter = Callable[[Callable[[], None]], None]

_REFUSED: Final = "could not open link in a browser"


class BrowserOpener:
    """Hand a URL to the desktop browser off the calling thread."""

    _browser: Callable[[str], bool]
    _record_error: ErrorRecorder
    _start: Starter
    __slots__ = ("_browser", "_record_error", "_start")

    def __new__(
        cls,
        browser: Callable[[str], bool],
        record_error: ErrorRecorder,
        start: Starter,
    ) -> Self:
        self = super().__new__(cls)
        self._browser = browser
        self._record_error = record_error
        self._start = start
        return self

    @classmethod
    def desktop(cls, record_error: ErrorRecorder) -> Self:
        """Return an opener over the desktop's default browser."""
        return cls(webbrowser.open, record_error, cls.on_daemon_thread)

    @classmethod
    def detached(cls) -> Self:
        """Return an opener that opens and records nothing."""
        return cls(
            lambda _url: False,
            lambda _level, _message, _context: None,
            lambda _work: None,
        )

    def open(self, url: str, context: str) -> None:
        """Open ``url`` in the background; ``context`` labels a recorded failure."""
        try:
            self._start(lambda: self._launch(url, context))
        except (RuntimeError, OSError) as exc:
            # The caller is an ImGui link callback: a thread that cannot start
            # must cost the click, never the frame being painted.
            logger.warning("browser launch not scheduled: %s", type(exc).__name__)
            self._record_error("error", f"{_REFUSED} ({type(exc).__name__})", context)

    def _launch(self, url: str, context: str) -> None:
        """Run the browser call, recording a refusal or a launch error."""
        try:
            opened = self._browser(url)
        except (webbrowser.Error, OSError, ValueError) as exc:
            logger.warning("browser launch failed: %s", type(exc).__name__)
            self._record_error("error", f"{_REFUSED} ({type(exc).__name__})", context)
            return
        if not opened:
            self._record_error("error", _REFUSED, context)

    @staticmethod
    def on_daemon_thread(work: Callable[[], None]) -> None:
        """Run ``work`` on a daemon thread."""
        threading.Thread(target=work, name="BrowserOpener", daemon=True).start()
