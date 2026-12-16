"""Hub-bound :class:`JsonElementFactory` for in-Hub wire decode.

Elements decoded inside luxd live inside the Hub — their ``publish``
decorators must reach ``Hub.publish(connection_id, topic, payload)`` so
fan-out lands on the right session's subscribers. The agent-side
factory wires :class:`NoOpAgentSideSink`, which swallows every publish;
that's correct on the agent (no Hub), wrong in luxd (the Hub IS the
destination).

:func:`hub_element_factory` returns a fresh :class:`JsonElementFactory`
per call, bound to the supplied ``connection_id``. ``show()`` builds
one factory per tool invocation so the publish sink stays scoped to
the calling session: a click on a Button installed in HubDisplay by
session A publishes to session A's topics, never to session B's.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Self, cast

from punt_lux.hub.agent_scene_naming import AgentSceneNaming
from punt_lux.hub.hub import hub
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.ids import Topic
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["HubPublishSink", "hub_element_factory"]

logger = logging.getLogger(__name__)


class HubPublishSink:
    """Connection-scoped :class:`PublishSink` adapter onto :class:`Hub`.

    Captures the calling session's ``ConnectionId`` so every publish a
    decoded Element fires inside the Hub routes to ``Hub.publish``
    against that connection's scope. Satisfies the structural
    ``PublishSink`` Protocol without inheriting from it; the protocol
    lives in ``wire.model.handlers`` (inner layer) and this adapter lives
    beside the Hub in ``hub``.
    """

    __slots__ = ("_connection_id", "_naming")

    _connection_id: ConnectionId
    _naming: AgentSceneNaming

    def __new__(cls, connection_id: ConnectionId) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        self._naming = AgentSceneNaming(connection_id)
        return self

    def __call__(self, topic: str, payload: Mapping[str, object]) -> None:
        """Publish ``payload`` to ``topic`` in the bound connection's scope.

        Log when the publish reaches no subscriber: a handler firing on a scene
        whose owning session has departed (scenes outlive sessions) publishes into
        a scope with no writer, so the event would otherwise vanish without a trace.
        """
        delivered = hub.publish(
            self._connection_id, Topic(topic), self._naming.agent_facing(payload)
        )
        if delivered == 0:
            logger.info(
                "publish to topic %r reached no subscribers "
                "(connection %s — an orphaned scene, or a topic no one is on)",
                topic,
                self._connection_id,
            )

    def __reduce__(self) -> tuple[object, ...]:
        """Support ``copy.deepcopy`` of the Hub's elements (scene snapshot)."""
        return (HubPublishSink, (self._connection_id,))


def _no_op_emit(_msg: object) -> None:
    """Sentinel emit channel for Hub-side decode — Null Object."""


def hub_element_factory(connection_id: ConnectionId) -> JsonElementFactory:
    """Return a fresh Hub-bound :class:`JsonElementFactory` for ``connection_id``.

    The decoded elements' ``publish`` decorators fire through
    :class:`HubPublishSink` directly into ``hub.publish`` against the
    caller's session — the correct destination for elements that live
    inside the Hub mirror. Use this anywhere a luxd-side path decodes
    wire dicts that will land in :class:`HubDisplay`.
    """
    return JsonElementFactory(
        renderer_factory=RaisingRendererFactory(),
        emit=_no_op_emit,
        publish_sink=cast("Any", HubPublishSink(connection_id)),
    )
