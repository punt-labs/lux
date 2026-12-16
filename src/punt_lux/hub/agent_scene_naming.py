"""How a connection's published events name its scenes to the agent.

The Hub stores a scene under a key that joins the owning connection to the id
the agent chose (``ConnectionScopedId``), and an event fired inside the Hub
carries that key. The agent never saw the key, so a payload bound for it names
the scene by the id it chose.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["AgentSceneNaming"]

logger = logging.getLogger(__name__)


class AgentSceneNaming:
    """Rewrite a published payload's ``scene_id`` into the agent's own spelling."""

    _connection_id: ConnectionId
    __slots__ = ("_connection_id",)

    def __new__(cls, connection_id: ConnectionId) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        return self

    def agent_facing(self, payload: Mapping[str, object]) -> Mapping[str, object]:
        """Return ``payload`` with a store-key ``scene_id`` replaced by its local id.

        The result is a copy; ``payload`` is never changed. A ``scene_id`` that is
        not a store key is left as it is, and so is one belonging to another
        connection, which should not happen and is logged.
        """
        scene_id = payload.get("scene_id")
        if not isinstance(scene_id, str):
            return payload
        try:
            key = ConnectionScopedId.from_composed(scene_id)
        except ValueError:
            return payload
        if key.connection_id != self._connection_id:
            logger.info(
                "publish on connection %s names a scene of another connection; "
                "left as the store key",
                self._connection_id,
            )
            return payload
        return {**payload, "scene_id": key.local_id}
