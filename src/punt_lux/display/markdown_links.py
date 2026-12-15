"""Where a clicked markdown link goes: the desktop browser, or the agent.

imgui_md reports a click with the URL alone, from inside its paint call, so this
module remembers which markdown block is being painted. A web or mail link opens
in the browser; every other target (a relative path, an anchor, ``file:``) is
the agent's to answer and travels to the Hub as a ``LinkClicked`` interaction.
"""

from __future__ import annotations

import logging
import webbrowser
from contextlib import contextmanager
from typing import TYPE_CHECKING, Final, Self
from urllib.parse import urlsplit

from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.link_interaction import LinkClicked

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from imgui_bundle import imgui_md

    from punt_lux.wire.model.elements.markdown import MarkdownElement

__all__ = ["MarkdownLinks"]

logger = logging.getLogger(__name__)

# Schemes the Display hands to the desktop; anything else is the agent's.
_BROWSER_SCHEMES: Final = frozenset({"http", "https", "mailto"})


class MarkdownLinks:
    """Route link clicks from the markdown block currently being painted."""

    _browser: Callable[[str], bool]
    _active: MarkdownElement | None
    __slots__ = ("_active", "_browser")

    def __new__(cls, browser: Callable[[str], bool] = webbrowser.open) -> Self:
        self = super().__new__(cls)
        self._browser = browser
        # genuinely optional: no block is being painted between frames.
        self._active = None
        return self

    @contextmanager
    def painting(self, elem: MarkdownElement) -> Generator[None]:
        """Attribute any link click raised while ``elem`` paints to ``elem``."""
        self._active = elem
        try:
            yield
        finally:
            self._active = None

    def open_link(self, href: str) -> None:
        """Handle one click: open a web link, send any other to the agent."""
        if urlsplit(href).scheme.lower() in _BROWSER_SCHEMES:
            if not self._browser(href):
                logger.warning("no desktop browser opened for link %s", href)
            return
        elem = self._active
        if elem is None:
            logger.warning("link %s clicked outside any markdown block", href)
            return
        elem.fire(
            LinkClicked(
                scene_id=SceneId("__display__"),
                element_id=ElementId(elem.id),
                owner_id=ClientId("__display__"),
                href=href,
            )
        )

    def install(self, options: imgui_md.MarkdownOptions) -> None:
        """Point imgui_md's link callback at :meth:`open_link`."""
        options.callbacks.on_open_link = self.open_link


MARKDOWN_LINKS: Final = MarkdownLinks()
