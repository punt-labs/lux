"""One click in a browser's frame, and what it does to the browser."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self, cast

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

    def apply(self, browser: RepositoryBrowser) -> bool:
        """Act on ``browser``; report whether its frame must be shown again."""
        match self.topic:
            case Topic.TOGGLED:
                folder, is_open = str(self.event["node_id"]), bool(self.event["open"])
                browser.toggle(folder, is_open=is_open)
                return False  # the Hub already shows the folder as it now is
            case Topic.CHOSE:
                browser.choose(str(self.event["node_id"]))
            case Topic.LINK:
                return self._follow(browser)
            case Topic.BACK:
                browser.back()
            case Topic.FORWARD:
                browser.forward()
        return True

    def _follow(self, browser: RepositoryBrowser) -> bool:
        href = str(self.event["href"])
        if href.startswith("#"):
            return False  # a heading the Display scrolls to itself
        document = str(self.event["element_id"]).removeprefix("page:")
        browser.follow(document, href)
        return True
