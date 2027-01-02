"""One click in a browser's frame, and what it does to the browser."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self, cast

from .open_target import STAY, Landing
from .repository_browser import RepositoryBrowser
from .topics import Topic

__all__ = ["Press"]


@dataclass(frozen=True, slots=True)
class Press:
    """A click as the Hub published it."""

    topic: Topic
    event: Mapping[str, object]

    @classmethod
    def published(cls, topic: str, payload: object) -> Self:
        """Read one published event."""
        return cls(Topic(topic), cast("Mapping[str, object]", payload))

    @property
    def scene_id(self) -> str:
        """Return the scene clicked in."""
        return str(self.event.get("scene_id"))

    # None: the frame stands as shown, so there is nowhere to open.
    def apply(self, browser: RepositoryBrowser) -> Landing | None:
        """Act on ``browser``.

        Return None when its frame needs no new show, else where the new page is
        to open.
        """
        match self.topic:
            case Topic.TOGGLED:
                folder, is_open = str(self.event["node_id"]), bool(self.event["open"])
                browser.toggle(folder, is_open=is_open)
                return None  # the Hub already shows the folder as it now is
            case Topic.CHOSE:
                browser.choose(str(self.event["node_id"]))
            case Topic.LINK:
                return self._follow(browser)
            case Topic.BACK:
                browser.back()
            case Topic.FORWARD:
                browser.forward()
            case Topic.REMOVE:
                return None  # the daemon takes the whole frame down
        return STAY

    def _follow(self, browser: RepositoryBrowser) -> Landing | None:
        href = str(self.event["href"])
        if href.startswith("#"):
            return None  # a heading the Display scrolls to itself
        document = str(self.event["element_id"]).removeprefix("page:")
        return browser.follow(document, href)
