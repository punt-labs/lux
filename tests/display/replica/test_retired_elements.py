"""RetiredElements — an interaction is lost with its own Hub's scene element."""

from __future__ import annotations

import pytest

from punt_lux.display.replica.retired_elements import RetiredElements
from punt_lux.wire.model import RemoteEventHandlerInvocation
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_A = HubId("hub-a.invalid", 1)
_B = HubId("hub-b.invalid", 2)
_RETIRED = RetiredElements(HubScopedKey(_A, "main"), frozenset({"files"}), "replaced")


def _event(
    element_id: str = "files",
    scene_id: str | None = "main",
    hub_token: str | None = _A.wire_token,
) -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id=element_id,
        action="click",
        scene_id=scene_id,
        hub_token=hub_token,
    )


def test_an_event_of_the_retired_element_is_covered() -> None:
    assert _RETIRED.covers(_event())


@pytest.mark.parametrize(
    "event",
    [
        _event(element_id="other"),
        _event(scene_id="side"),
        _event(hub_token=_B.wire_token),
        _event(scene_id=None),
        _event(hub_token=None),
    ],
    ids=["other element", "other scene", "other Hub", "no scene", "no Hub"],
)
def test_an_event_of_anything_else_is_not_covered(
    event: RemoteEventHandlerInvocation,
) -> None:
    assert not _RETIRED.covers(event)


def test_partition_splits_the_survivors_from_the_lost() -> None:
    lost, kept = _event(), _event(hub_token=_B.wire_token)

    assert _RETIRED.partition([lost, kept]) == ([kept], [lost])
