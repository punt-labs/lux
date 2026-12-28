"""Where a click in rendered markdown goes: the desktop browser, or the agent.

rich_md reports a click with the URL alone, from inside its paint call, so this
class remembers which markdown block is being painted. A web link opens
in the browser; every other target (``mailto:``, a relative path, an anchor,
``file:``) is the agent's to answer and travels to the Hub as a
``LinkClicked`` interaction. A ``[[wikilink]]`` and a clicked heading travel
the same way as ``WikilinkClicked`` and ``HeadingClicked``.
Nothing here may raise: the call arrives from rich_md's C++ callback.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import TYPE_CHECKING, Self

from punt_lux.display.agent_link_delivery import AgentLinkDelivery
from punt_lux.display.browser_opener import BrowserOpener
from punt_lux.display.heading_hit import HeadingHit
from punt_lux.display.link_target import LinkTarget
from punt_lux.display.markdown_clicks import HeadingClick, LinkClick, WikilinkClick
from punt_lux.display.markdown_reports import MarkdownReports
from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownLinks"]

logger = logging.getLogger(__name__)


class MarkdownLinks:
    """Route link clicks from the markdown block currently being painted."""

    _browser: BrowserOpener
    _agent: AgentLinkDelivery
    # genuinely optional: no block is being painted between frames.
    _active: MarkdownElement | None
    _scene: HubScopedKey
    _reports: MarkdownReports
    __slots__ = ("_active", "_agent", "_browser", "_reports", "_scene")

    def __new__(
        cls,
        browser: BrowserOpener,
        agent: AgentLinkDelivery,
        reports: MarkdownReports,
    ) -> Self:
        self = super().__new__(cls)
        self._reports = reports
        self._browser = browser
        self._agent = agent
        self._active = None
        self._scene = HubScopedKey(HubId.stub(), "")
        return self

    @classmethod
    def over_desktop(
        cls, record_error: ErrorRecorder, reports: MarkdownReports
    ) -> Self:
        """Return links that open web links in the desktop browser."""
        return cls(
            BrowserOpener.desktop(record_error),
            AgentLinkDelivery(record_error),
            reports,
        )

    @classmethod
    def detached(cls) -> Self:
        """Return links that open nothing and record nothing, for a bare renderer."""

        def discard(_severity: str, _message: str, _context: str) -> None:
            """Drop the report."""

        return cls(
            BrowserOpener(lambda _url: False, discard, lambda _work: None),
            AgentLinkDelivery(discard),
            MarkdownReports.detached(),
        )

    @contextmanager
    def painting(self, elem: MarkdownElement, scene: HubScopedKey) -> Generator[None]:
        """Attribute any link click raised while ``elem`` paints to ``elem``.

        The click is addressed to ``scene``, the one ``elem`` is painted in.

        The previous block is restored on exit, so a block painted inside another
        hands the click back to the outer one afterwards.
        """
        outer, outer_scene = self._active, self._scene
        self._active, self._scene = elem, scene
        try:
            yield
        finally:
            self._active, self._scene = outer, outer_scene

    def open_link(self, href: str) -> None:
        """Handle one click: open a web link, send any other to the agent.

        The agent side reports a target no handler of the element hears.
        """
        elem = self._active
        if elem is None:
            logger.warning("link clicked outside any markdown block")
            return
        with self._reports.guarding(elem.id, "delivering a link click"):
            self._route(elem, href)

    def _route(self, elem: MarkdownElement, href: str) -> None:
        target = LinkTarget(href)
        try:
            url = target.browser_url()
        except ValueError:
            self._agent.deliver(elem, LinkClick(href), self._scene)
            return
        # A block's id may be a file path, so the shared log does not get it.
        logger.info("opening a markdown web link")
        self._browser.open(url, f"markdown:{elem.id}")

    @property
    def active(self) -> MarkdownElement | None:
        """Return the block being painted; absence means none is, between frames."""
        return self._active

    def open_wikilink(self, target: str) -> None:
        """Send a clicked ``[[wikilink]]`` target to the agent."""
        elem = self._active
        if elem is not None:
            with self._reports.guarding(elem.id, "delivering a wikilink click"):
                self._agent.deliver(elem, WikilinkClick(target), self._scene)

    def heading_painted(self, level: int, text: str) -> None:
        """Send the heading just painted to the agent if the user clicked it.

        rich_md calls this after each heading, so the last item is the heading.
        """
        elem = self._active
        if elem is None:
            return
        with self._reports.guarding(elem.id, "delivering a heading click"):
            known = HeadingClicked.level_of(level)
            if HeadingHit(known, elem.features.sizes).clicked():
                self._agent.deliver(elem, HeadingClick(known, text), self._scene)
