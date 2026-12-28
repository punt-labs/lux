"""The Hub refuses a drawing whose regions nothing would hear."""

from __future__ import annotations

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.operations import Scope, UpdateRequest
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("a")
_REGIONS: list[object] = [{"id": "left", "min": [0, 0], "max": [40, 40]}]
_HANDLERS: list[object] = [{"event": "click", "factory": "noop"}]


def _rig() -> Rig:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    return rig


def _update(rig: Rig, **fields: object) -> object:
    deps = SceneOperationsDeps(
        rig.factory.display, _NoMarks(), hub_element_factory, Hub()
    )
    request = UpdateRequest.parse([{"id": "board", "set": fields}])
    assert not isinstance(request, OpError)
    return SceneOperations(deps).update("s1", request, scope=Scope.in_process(_OWNER))


class _NoMarks:
    def mark_dirty(self, scene_id: object) -> None:
        """Ignore scene marks."""

    def mark_menus(self) -> None:
        """Ignore menu marks."""


@pytest.mark.parametrize("extra", [{}, {"handlers": []}, {"publish": ["board.pick"]}])
def test_show_refuses_regions_without_a_click_handler(
    extra: dict[str, object],
) -> None:
    drawing = {"kind": "draw", "id": "board", "regions": _REGIONS, **extra}

    shown = _rig().show(_OWNER, "s1", elements=[drawing])

    assert isinstance(shown, OpError)
    assert '"handlers": [{"event": "click"' in shown.reason


def test_update_refuses_regions_on_a_drawing_without_a_click_handler() -> None:
    rig = _rig()
    drawing: dict[str, object] = {"kind": "draw", "id": "board"}
    assert isinstance(rig.show(_OWNER, "s1", elements=[drawing]), SceneShown)

    refused = _update(rig, regions=_REGIONS)

    assert isinstance(refused, OpError)
    assert '"handlers": [{"event": "click"' in refused.reason


def test_regions_with_a_click_handler_are_shown_and_updated() -> None:
    rig = _rig()
    drawing: dict[str, object] = {
        "kind": "draw",
        "id": "board",
        "regions": _REGIONS,
        "handlers": _HANDLERS,
    }
    assert isinstance(rig.show(_OWNER, "s1", elements=[drawing]), SceneShown)

    assert not isinstance(_update(rig, regions=_REGIONS), OpError)
