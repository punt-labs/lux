"""Delivery of a clicked markdown link to the agent that owns the block."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.link_interaction import LinkClicked

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.link_target import LinkTarget
    from punt_lux.wire.model.elements.markdown import MarkdownElement
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["AgentLinkDelivery"]

logger = logging.getLogger(__name__)


class AgentLinkDelivery:
    """Fire ``LinkClicked`` on a block, and report a click no handler hears."""

    _record_error: ErrorRecorder
    __slots__ = ("_record_error",)

    def __new__(cls, record_error: ErrorRecorder) -> Self:
        self = super().__new__(cls)
        self._record_error = record_error
        return self

    def deliver(
        self, elem: MarkdownElement, target: LinkTarget, scene: HubScopedKey
    ) -> None:
        """Send the target's href to ``elem``'s handlers, or record that none exist.

        The click is addressed to the Hub and scene painting the block, since two
        Hubs can show scenes with the same id.

        An href over 2048 bytes is not delivered; the report names the element,
        never the href.
        """
        if not target.is_deliverable():
            self._record_error(
                "warning",
                f"link on markdown '{elem.id}' is too long to deliver",
                f"markdown:{elem.id}",
            )
            return
        if elem.handler_count(LinkClicked):
            elem.fire(
                LinkClicked(
                    scene_id=SceneId(scene.local),
                    element_id=ElementId(elem.id),
                    owner_id=ClientId("__display__"),
                    href=target.href,
                    hub_token=scene.hub.wire_token,
                )
            )
            return
        # A click nobody hears is reported, so it shows in ``error_ls``.
        logger.info("markdown %s: link clicked with no handler", elem.id)
        self._record_error(
            "warning",
            f"link clicked on markdown '{elem.id}' which declares no "
            "link_clicked handler",
            f"markdown:{elem.id}",
        )
