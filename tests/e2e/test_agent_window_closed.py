"""A close press on an agent's window, from the Display replica to the agent.

The press is the invocation the replica's own frame builds, dispatched by the
production ``HubInteractionDispatch``; the agent reads it with the production
``topic_recv`` operation.
"""

from __future__ import annotations

import asyncio

import pytest

from punt_lux.hub import hub, hub_display, hub_lifecycle
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.inbox import drop_session, ensure_writer
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.tools.tools import OPERATIONS
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations import OpError, RenderRequest, Scope
from punt_lux.wire.operations.pubsub import Received
from punt_lux.wire.operations.recv_wait import RecvWait

from .conftest import LoopHarness
from .rig import SyncReplicator

pytestmark = pytest.mark.integration

_OWNER = ConnectionId("window-closed-agent")


def test_closing_an_agents_window_removes_it_and_tells_the_agent(
    loop_env: LoopHarness,
) -> None:
    rig = loop_env.rig
    frame = ConnectionScopedId.compose(_OWNER, "board")
    scope = Scope.in_process(_OWNER)
    loop_env.agent(str(_OWNER))  # registers the connection for teardown
    ensure_writer(_OWNER, UNOBSERVED)
    try:
        shown = SceneOperations(
            SceneOperationsDeps(
                hub_display, SyncReplicator(rig), hub_element_factory, hub
            )
        ).render(
            RenderRequest.parse(
                {
                    "scene_id": "game",
                    "elements": [{"kind": "text", "id": "t", "content": "your move"}],
                    "frame": {
                        "frame_id": "board",
                        "lifetime": "owned",
                        "end_action": "owner",
                    },
                }
            ),
            scope=scope,
        )
        assert not isinstance(shown, OpError), shown

        rig.press_close(frame)
        rig.cross()

        assert not rig.holds_frame(frame)
        received = asyncio.run(OPERATIONS.receive(scope=scope, wait=RecvWait()))
        assert isinstance(received, Received), received
        assert received.event is not None
        assert received.event.topic == "lux.frame"
        assert received.event.payload["frame_id"] == "board"
    finally:
        hub_lifecycle.depart(_OWNER)
        drop_session(_OWNER)
