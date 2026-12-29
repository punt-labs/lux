"""A click on a marking drawing is handled on the Hub, with no agent listening.

The click is fired on the Display's replica, crosses the wire and runs the
production Hub dispatch; the Hub's re-push lands back in the replica, so both
tiers are read.
"""

from __future__ import annotations

import pytest

from punt_lux.hub import hub, hub_display
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.draw import DrawElement
from punt_lux.wire.model.ids import ClientId, ElementId, SceneId
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.operations import OpError, RenderRequest, Scope, UpdateRequest

from .conftest import LoopHarness
from .rig import SyncReplicator

pytestmark = pytest.mark.integration

_OWNER = ConnectionId("draw-pick-agent")

_BOARD: dict[str, object] = {
    "kind": "draw",
    "id": "board",
    "width": 200,
    "height": 100,
    "regions": [
        {"id": "left", "min": [0, 0], "max": [100, 100]},
        {"id": "right", "min": [100, 0], "max": [200, 100]},
    ],
    "marks": {"x": [{"cmd": "line", "p1": [10, 10], "p2": [90, 90]}]},
    "pick_mark": "x",
    "handlers": [
        {
            "event": "click",
            "factory": "noop",
            "wrap": [{"decorator": "publish", "topics": ["ttt.move"]}],
        }
    ],
}


def _operations(loop_env: LoopHarness) -> SceneOperations:
    loop_env.agent(str(_OWNER))  # registers the connection for teardown
    deps = SceneOperationsDeps(
        hub_display, SyncReplicator(loop_env.rig), hub_element_factory, hub
    )
    return SceneOperations(deps)


def _scene() -> SceneId:
    return SceneId(ConnectionScopedId.compose(_OWNER, "game"))


def _hub_board() -> DrawElement:
    board = hub_display.resolve(_scene(), ElementId("board"))
    assert isinstance(board, DrawElement)
    return board


def _click(loop_env: LoopHarness, board: DrawElement, region: str) -> None:
    """Fire on a replica board the call its click target makes."""
    board.fire(
        ValueChanged(
            scene_id=_scene(),
            element_id=ElementId("board"),
            owner_id=ClientId("__display__"),
            value=board.selection_value(region),
        )
    )
    loop_env.rig.cross()


def test_a_click_marks_the_region_with_no_subscriber_and_no_agent(
    loop_env: LoopHarness,
) -> None:
    request = RenderRequest.parse({"scene_id": "game", "elements": [_BOARD]})
    result = _operations(loop_env).render(request, scope=Scope.in_process(_OWNER))
    assert not isinstance(result, OpError), result
    replica = loop_env.rig.resolve_replica("board")
    assert isinstance(replica, DrawElement)

    _click(loop_env, replica, "left")

    assert _hub_board().to_dict()["picked"] == "left"
    resent = loop_env.rig.resolve_replica("board")
    assert isinstance(resent, DrawElement)
    assert resent.marks.picked == "left"


def _show(
    loop_env: LoopHarness, **fields: object
) -> tuple[SceneOperations, DrawElement]:
    """Show the board and return the operations and the Display's replica."""
    operations = _operations(loop_env)
    request = RenderRequest.parse({"scene_id": "game", "elements": [_BOARD | fields]})
    result = operations.render(request, scope=Scope.in_process(_OWNER))
    assert not isinstance(result, OpError), result
    replica = loop_env.rig.resolve_replica("board")
    assert isinstance(replica, DrawElement)
    return operations, replica


def _update(operations: SceneOperations, **fields: object) -> object:
    request = UpdateRequest.parse([{"id": "board", "set": fields}])
    return operations.update("game", request, scope=Scope.in_process(_OWNER))


def test_a_drawing_that_marks_needs_no_declared_handler(loop_env: LoopHarness) -> None:
    _, replica = _show(loop_env, handlers=[])
    _click(loop_env, replica, "left")
    assert _hub_board().marks.picked == "left"


def test_a_second_click_sent_before_the_resend_is_refused(
    loop_env: LoopHarness,
) -> None:
    _, first_copy = _show(loop_env)
    _click(loop_env, first_copy, "left")
    _click(loop_env, first_copy, "right")
    assert _hub_board().marks.picked == "left"


def test_an_update_marks_both_moves_and_reopens_the_board(
    loop_env: LoopHarness,
) -> None:
    operations, replica = _show(loop_env)
    _click(loop_env, replica, "left")
    result = _update(operations, marked={"left": "x", "right": "x"})
    assert not isinstance(result, OpError), result
    assert _hub_board().marks.picked is None
    resent = loop_env.rig.resolve_replica("board")
    assert isinstance(resent, DrawElement)
    assert resent.marks.marked == {"left": "x", "right": "x"}


@pytest.mark.parametrize(
    ("fields", "named"),
    [
        ({"marked": {"left": "nope"}}, "'nope'"),
        ({"marked": {"missing": "x"}}, "'missing'"),
        ({"pick_mark": "nope"}, "'nope'"),
        ({"picked": "right"}, "set by a click"),
        ({"marked": {"left": "x"}, "pick_mark": "nope"}, "'nope'"),
    ],
)
def test_a_refused_update_says_why_and_changes_nothing(
    loop_env: LoopHarness, fields: dict[str, object], named: str
) -> None:
    operations, replica = _show(loop_env)
    _click(loop_env, replica, "left")
    before = _hub_board().to_dict()
    result = _update(operations, **fields)
    assert isinstance(result, OpError), result
    assert named in result.reason
    assert _hub_board().to_dict() == before


@pytest.mark.parametrize(
    ("fields", "named"),
    [
        ({"pick_mark": "nope"}, "'nope'"),
        ({"marked": {"missing": "x"}}, "'missing'"),
        ({"picked": "left"}, "set by a click"),
    ],
)
def test_a_refused_show_says_why(
    loop_env: LoopHarness, fields: dict[str, object], named: str
) -> None:
    request = RenderRequest.parse({"scene_id": "game", "elements": [_BOARD | fields]})
    result = _operations(loop_env).render(request, scope=Scope.in_process(_OWNER))
    assert isinstance(result, OpError), result
    assert named in result.reason
