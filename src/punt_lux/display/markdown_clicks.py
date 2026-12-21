"""The clicks a markdown block can send its agent, and how each becomes an event."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Protocol

from punt_lux.display.link_target import LinkTarget
from punt_lux.wire.model.heading_interaction import HeadingClicked, HeadingLevel
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.markdown import MarkdownElement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey
    from punt_lux.wire.model.markdown_events import MarkdownEvent

__all__ = ["HeadingClick", "LinkClick", "MarkdownClick", "WikilinkClick"]

DISPLAY_OWNER = ClientId("__display__")


class MarkdownClick(Protocol):
    """One click on a markdown block that may go to its agent.

    ``warns_when_unheard`` says whether a click no handler hears is a fault worth
    recording: a link or wikilink the agent should have answered, but not a
    heading, which with no handler is just a heading.
    """

    warns_when_unheard: ClassVar[bool]

    def reaches(self, elem: MarkdownElement) -> bool:
        """Return whether ``elem`` declares a handler and the click can be sent."""
        ...

    def fault(self, elem: MarkdownElement) -> str:
        """Return why the click went nowhere."""
        ...

    def event(self, elem_id: str, scene: HubScopedKey) -> MarkdownEvent:
        """Return the event to fire, addressed to the Hub and scene painting it."""
        ...


@dataclass(frozen=True, slots=True)
class LinkClick:
    """A click on a link the browser does not take: a relative path or an anchor."""

    href: str
    warns_when_unheard: ClassVar[bool] = True

    def reaches(self, elem: MarkdownElement) -> bool:
        """Return whether ``elem`` declares ``link_clicked`` and the href fits."""
        return (
            LinkTarget(self.href).is_deliverable()
            and elem.handler_count(LinkClicked) > 0
        )

    def fault(self, elem: MarkdownElement) -> str:
        """Return why the link went nowhere; the text never quotes the href."""
        if not LinkTarget(self.href).is_deliverable():
            return f"link on markdown '{elem.id}' is too long to deliver"
        return (
            f"link clicked on markdown '{elem.id}' which declares no "
            "link_clicked handler"
        )

    def event(self, elem_id: str, scene: HubScopedKey) -> LinkClicked:
        """Return the ``link_clicked`` event, addressed to the scene's Hub."""
        return LinkClicked(
            scene_id=SceneId(scene.local),
            element_id=ElementId(elem_id),
            owner_id=DISPLAY_OWNER,
            href=self.href,
            hub_token=scene.hub.wire_token,
        )


@dataclass(frozen=True, slots=True)
class WikilinkClick:
    """A click on a ``[[wikilink]]``."""

    target: str
    warns_when_unheard: ClassVar[bool] = True

    def reaches(self, elem: MarkdownElement) -> bool:
        """Return whether ``elem`` declares ``wikilink_clicked``."""
        return elem.handler_count(WikilinkClicked) > 0

    def fault(self, elem: MarkdownElement) -> str:
        """Return the warning for a wikilink no handler hears."""
        return (
            f"wikilink clicked on markdown '{elem.id}' which declares no "
            "wikilink_clicked handler"
        )

    def event(self, elem_id: str, scene: HubScopedKey) -> WikilinkClicked:
        """Return the ``wikilink_clicked`` event for this target."""
        return WikilinkClicked(
            scene_id=SceneId(scene.local),
            element_id=ElementId(elem_id),
            owner_id=DISPLAY_OWNER,
            target=self.target,
            hub_token=scene.hub.wire_token,
        )


@dataclass(frozen=True, slots=True)
class HeadingClick:
    """A click on a heading of ``level`` (1 to 6) whose text is ``text``."""

    level: HeadingLevel
    text: str
    warns_when_unheard: ClassVar[bool] = False

    def reaches(self, elem: MarkdownElement) -> bool:
        """Return whether ``elem`` declares ``heading_clicked``."""
        return elem.handler_count(HeadingClicked) > 0

    def fault(self, elem: MarkdownElement) -> str:
        """Return the description of a heading click no handler hears."""
        return f"heading clicked on markdown '{elem.id}' which declares no handler"

    def event(self, elem_id: str, scene: HubScopedKey) -> HeadingClicked:
        """Return the ``heading_clicked`` event for this heading."""
        return HeadingClicked(
            scene_id=SceneId(scene.local),
            element_id=ElementId(elem_id),
            owner_id=DISPLAY_OWNER,
            level=self.level,
            text=self.text,
            hub_token=scene.hub.wire_token,
        )
