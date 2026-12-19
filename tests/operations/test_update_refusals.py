"""An update refusal says whether the scene is gone or the frame is still shown."""

from __future__ import annotations

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.operations import Scope, UpdateRequest
from punt_lux.wire.operations.common import OpError
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("a")


def _ops(rig: Rig) -> SceneOperations:
    deps = SceneOperationsDeps(
        rig.factory.display, _NoMarks(), hub_element_factory, Hub()
    )
    return SceneOperations(deps)


class _NoMarks:
    def mark_dirty(self, scene_id: object) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


def _patch(element: str, **fields: object) -> UpdateRequest | OpError:
    return UpdateRequest.parse([{"id": element, "set": fields}])


def _shown_rig() -> Rig:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    shown = rig.show(_OWNER, "s1")
    assert not isinstance(shown, OpError), shown
    return rig


def test_absent_scene_is_not_found_and_refused_update_of_shown_frame_is_rejected() -> (
    None
):
    rig = _shown_rig()
    ops = _ops(rig)
    scope = Scope.in_process(_OWNER)

    absent = ops.update("nope", _patch("t", content="x"), scope=scope)
    refused = ops.update("s1", _patch("ghost", content="x"), scope=scope)

    assert isinstance(absent, OpError)
    assert (absent.code, absent.frame_gone()) == ("not_found", True)
    assert isinstance(refused, OpError)
    assert (refused.code, refused.frame_gone()) == ("rejected", False)
