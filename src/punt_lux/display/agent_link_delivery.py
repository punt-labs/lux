"""Delivery of a clicked markdown link, wikilink or heading to the agent."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.markdown_clicks import MarkdownClick
    from punt_lux.wire.model.elements.markdown import MarkdownElement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["AgentLinkDelivery"]


class AgentLinkDelivery:
    """Fire a markdown click on its block, and report one no handler hears."""

    _record_error: ErrorRecorder
    __slots__ = ("_record_error",)

    def __new__(cls, record_error: ErrorRecorder) -> Self:
        self = super().__new__(cls)
        self._record_error = record_error
        return self

    def deliver(
        self, elem: MarkdownElement, click: MarkdownClick, scene: HubScopedKey
    ) -> None:
        """Send ``click`` to ``elem``'s handlers, or report why it went nowhere.

        The click is addressed to the Hub and scene painting the block, since two
        Hubs can show scenes with the same id. A click too large to send is
        reported by element, never by its text. A click nobody hears is reported
        too, so it shows in ``error_ls``, unless the click says silence is normal.
        """
        if click.reaches(elem):
            elem.fire(click.event(elem.id, scene))
            return
        message = click.fault(elem)
        if message:
            self._record_error("warning", message, f"markdown:{elem.id}")
