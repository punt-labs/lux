"""A close-button press, end to end: Display replica -> wire -> production Hub dispatch.

The Display's ``FrameEndButton.request`` and the Hub's frame-end handling are each
unit-tested; this connects them. The press is the invocation the replica's own
frame builds, shipped over ``InMemoryConnection`` and dispatched by the production
``HubInteractionDispatch``, so a mismatch in action, element id or scene id between
the two tiers fails here. The Hub's re-push lands back in the replica through the
same rig, so the final assertion reads the Display's own state.
"""

from __future__ import annotations

import logging

import pytest

from punt_lux.hub import hub, hub_display
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.operations import OpError, RenderRequest, Scope

from .conftest import LoopHarness
from .rig import SyncReplicator

pytestmark = pytest.mark.integration

_OWNER = ConnectionId("frame-close-agent")


def _scoped(local: str) -> str:
    return ConnectionScopedId.compose(_OWNER, local)


def _show(loop_env: LoopHarness, scene: str, frame: dict[str, object]) -> None:
    """Show ``scene`` through the production operations; the Hub pushes the replica."""
    loop_env.agent(str(_OWNER))  # registers the connection for teardown
    deps = SceneOperationsDeps(
        hub_display, SyncReplicator(loop_env.rig), hub_element_factory, hub
    )
    request = RenderRequest.parse(
        {
            "scene_id": scene,
            "elements": [{"kind": "text", "id": "t", "content": "hello"}],
            "frame": frame,
        }
    )
    result = SceneOperations(deps).render(request, scope=Scope.in_process(_OWNER))
    assert not isinstance(result, OpError), result


def test_pressing_close_removes_the_content_and_the_display_frame(
    loop_env: LoopHarness,
) -> None:
    rig = loop_env.rig
    frame, scene = _scoped("board"), SceneId(_scoped("s1"))
    _show(loop_env, "s1", {"frame_id": "board"})
    assert rig.holds_frame(frame)
    assert rig.close_offered(frame)

    rig.press_close(frame)
    crossed = rig.cross()

    assert [(c.action, c.element_id, c.scene_id) for c in crossed] == [
        ("frame_end", frame, str(scene))
    ]
    assert hub_display.scene_roots(scene) == []
    assert not rig.holds_frame(frame)


def test_a_none_frame_offers_no_close_button(loop_env: LoopHarness) -> None:
    rig = loop_env.rig
    frame = _scoped("board")
    _show(loop_env, "s1", {"frame_id": "board", "end_action": "none"})

    assert rig.holds_frame(frame)
    assert not rig.close_offered(frame)
    with pytest.raises(ValueError, match="offers no close button"):
        rig.press_close(frame)


def test_a_forged_frame_end_on_a_none_frame_is_refused_and_resyncs(
    loop_env: LoopHarness, caplog: pytest.LogCaptureFixture
) -> None:
    rig = loop_env.rig
    frame, scene = _scoped("board"), SceneId(_scoped("s1"))
    _show(loop_env, "s1", {"frame_id": "board", "end_action": "none"})
    # The Display drifts from the Hub: its window for the frame is gone.
    rig.push_framed(SceneMessage(id=str(scene), elements=[], frame_id=frame))
    assert not rig.holds_frame(frame)

    with caplog.at_level(logging.WARNING):
        rig.send_raw(
            RemoteEventHandlerInvocation(
                element_id=frame,
                action="frame_end",
                event_kind="frame_end",
                scene_id=str(scene),
                value=hub_display.frames.generation_of(frame).model_dump(),
            )
        )

    assert hub_display.scene_roots(scene) != []
    assert rig.holds_frame(frame)
    assert not rig.close_offered(frame)
    assert any("frame_end dropped" in r.getMessage() for r in caplog.records)
