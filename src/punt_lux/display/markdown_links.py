"""Where a clicked markdown link goes: the desktop browser, or the agent.

imgui_md reports a click with the URL alone, from inside its paint call, so this
class remembers which markdown block is being painted. A web or mail link opens
in the browser; every other target (a relative path, an anchor, ``file:``) is
the agent's to answer and travels to the Hub as a ``LinkClicked`` interaction.
Nothing here may raise: the call arrives from imgui_md's C++ callback.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING, Final, Self
from urllib.parse import urlsplit

from punt_lux.display.agent_link_delivery import AgentLinkDelivery
from punt_lux.display.browser_opener import BrowserOpener

if TYPE_CHECKING:
    from collections.abc import Generator

    from imgui_bundle import imgui_md

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownLinks"]

logger = logging.getLogger(__name__)

# Schemes the Display hands to the desktop; anything else is the agent's.
_BROWSER_SCHEMES: Final = frozenset({"http", "https", "mailto"})


class MarkdownLinks:
    """Route link clicks from the markdown block currently being painted."""

    _browser: BrowserOpener
    _agent: AgentLinkDelivery
    # genuinely optional: no block is being painted between frames.
    _active: MarkdownElement | None
    __slots__ = ("_active", "_agent", "_browser")

    def __new__(cls, browser: BrowserOpener, agent: AgentLinkDelivery) -> Self:
        self = super().__new__(cls)
        self._browser = browser
        self._agent = agent
        self._active = None
        return self

    @classmethod
    def over_desktop(cls, record_error: ErrorRecorder) -> Self:
        """Return links that open web links in the desktop browser."""
        return cls(BrowserOpener.desktop(record_error), AgentLinkDelivery(record_error))

    @classmethod
    def detached(cls) -> Self:
        """Return links that open nothing and record nothing, for a bare renderer."""

        def discard(_severity: str, _message: str, _context: str) -> None:
            """Drop the report."""

        return cls(
            BrowserOpener(lambda _url: False, discard, lambda _work: None),
            AgentLinkDelivery(discard),
        )

    @contextmanager
    def painting(self, elem: MarkdownElement) -> Generator[None]:
        """Attribute any link click raised while ``elem`` paints to ``elem``.

        The previous block is restored on exit, so a block painted inside another
        hands the click back to the outer one afterwards.
        """
        outer = self._active
        self._active = elem
        try:
            yield
        finally:
            self._active = outer

    def open_link(self, href: str) -> None:
        """Handle one click: open a web link, send any other to the agent.

        The agent side reports a target no handler of the element hears.
        """
        elem = self._active
        if elem is None:
            logger.warning("link clicked outside any markdown block")
            return
        url = self._web_url(href)
        if url is not None:
            logger.info("markdown %s: opening a web link", elem.id)
            self._browser.open(url, f"markdown:{elem.id}")
            return
        self._agent.deliver(elem, href)

    def install(self, options: imgui_md.MarkdownOptions) -> None:
        """Point imgui_md's link callback at :meth:`open_link`."""
        options.callbacks.on_open_link = self.open_link

    @staticmethod
    def _web_url(href: str) -> str | None:
        """Return the normalized URL when ``href`` is for the browser, else ``None``.

        ``None`` is the documented answer for "not a browser link", which includes
        a string ``urlsplit`` cannot parse (an unclosed IPv6 host).
        """
        try:
            parts = urlsplit(href)
        except ValueError:
            return None
        if parts.scheme.lower() not in _BROWSER_SCHEMES:
            return None
        return parts.geturl()
