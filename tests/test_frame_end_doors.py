"""``lux frame end`` is one event from four doors, and every door agrees (DES-109 d8).

Each door -- the CLI, the ``frame_end`` MCP tool, the REST route and the library
accessor -- runs the frame's declared end action the way the Display's close
button does, and the same request returns the same result from all of them. Every
door starts from a fresh store (ending is destructive), so parity compares
independent runs of one scenario.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from typing import TYPE_CHECKING, Self, final
from unittest.mock import patch
from urllib.parse import quote

import pytest
from typer.testing import CliRunner

import punt_lux.tools as tools_pkg
from punt_lux.cli.__main__ import app
from punt_lux.client.frame import FrameAccessor
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools import tools as core
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations import Scope
from tests.hub.owned_frame_rig import Leg, Rig, identity
from tests.rest._fakes import (
    DEFAULT_CONNECTION,
    ForbiddenPort,
    make_client,
    make_facade,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.hub.client_calls import PendingCall
    from punt_lux.operations import Operations
    from punt_lux.wire.operations import OpError
    from punt_lux.wire.operations.frame_end import FrameEndResult

_OWNER = ConnectionId("agent-1")
_CALLER = ConnectionId("door-caller")
_CALLER_IDENTITY = ClientIdentity(kind="cli", name="door-caller")

Reading = dict[str, object]
Door = Callable[["Scenario", str], Reading]


def hub_id(local: str) -> str:
    """The Hub's id for one of the owner's frames."""
    return ConnectionScopedId.compose(_OWNER, local)


@final
class RecordingLeg(Leg):
    """An owner's listen leg that records the typed requests the Hub relays to it."""

    requests: list[tuple[str, str, dict[str, object]]]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.requests = []
        return self

    def relay(
        self, service: str, operation: str, payload: dict[str, object]
    ) -> PendingCall:
        self.requests.append((service, operation, payload))
        return super().relay(service, operation, payload)


@final
class Scenario:
    """One owner showing three frames, and a real ``Operations`` over its store."""

    rig: Rig
    leg: RecordingLeg
    ops: Operations

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.rig = Rig(GracePeriod.default())
        self.leg = RecordingLeg()
        self.rig.legs[_OWNER] = self.leg
        lifecycle = self.rig.factory.lifecycle
        lifecycle.attach(_OWNER, identity("owner"), self.leg, UNOBSERVED)
        self.rig.show(_OWNER, "s-plain", frame="plain", lifetime="detached")
        self.rig.show(
            _OWNER, "s-owned", frame="owned", lifetime="owned", end_action="owner"
        )
        self.rig.show(
            _OWNER, "s-pinned", frame="pinned", lifetime="detached", end_action="none"
        )
        self.ops = make_facade(display_port=ForbiddenPort(), factory=self.rig.factory)
        return self

    def holds(self, scene: str) -> bool:
        return self.rig.holds_content(_OWNER, scene)

    def close(self) -> None:
        self.leg.end_calls()


@pytest.fixture
def scenario() -> Iterator[Scenario]:
    scn = Scenario()
    yield scn
    scn.close()


def _reading(result: FrameEndResult | OpError) -> Reading:
    return _normalised(result.model_dump())


def _normalised(body: Reading) -> Reading:
    """Reduce a door's rendering of a failure to its code and reason."""
    if "code" in body:
        return {"code": body["code"], "reason": body.get("detail", body.get("reason"))}
    return body


def _ops_door(scn: Scenario, frame_id: str) -> Reading:
    return _reading(scn.ops.end_frame(frame_id, scope=Scope.in_process(_CALLER)))


def _library_door(scn: Scenario, frame_id: str) -> Reading:
    accessor = FrameAccessor(scn.ops, _CALLER_IDENTITY, Scope.in_process(_CALLER))
    return _reading(asyncio.run(accessor.end(frame_id)))


def _mcp_door(scn: Scenario, frame_id: str) -> Reading:
    with (
        patch.object(core, "OPERATIONS", scn.ops),
        patch.object(core, "scope", lambda: Scope.in_process(_CALLER)),
        patch.object(core, "_identity", lambda: _CALLER_IDENTITY),
    ):
        return _reading(tools_pkg.frame_end(frame_id))


class _CliClient:
    def __init__(self, ops: Operations) -> None:
        self.sync = ops


def _cli_door(scn: Scenario, frame_id: str) -> Reading:
    with patch(
        "punt_lux.client.facade.LuxClient.for_identity",
        return_value=_CliClient(scn.ops),
    ):
        result = CliRunner().invoke(app, ["frame", "end", frame_id, "--json"])
    return _normalised(json.loads(result.output))


def _rest_door(scn: Scenario, frame_id: str) -> Reading:
    client = make_client(factory=scn.rig.factory)
    response = client.post(f"/display/frames/{quote(frame_id, safe='')}/end")
    return _normalised(response.json())


_DOORS: dict[str, Door] = {
    "ops": _ops_door,
    "library": _library_door,
    "mcp": _mcp_door,
    "cli": _cli_door,
    "rest": _rest_door,
}
door = pytest.mark.parametrize("end", _DOORS.values(), ids=_DOORS.keys())


@door
def test_a_hub_remove_frame_is_ended(scenario: Scenario, end: Door) -> None:
    reading = end(scenario, hub_id("plain"))

    assert reading == {"kind": "ok", "frame_id": hub_id("plain"), "outcome": "removed"}
    assert not scenario.holds("s-plain")


@door
def test_an_owner_frame_is_relayed_to_its_owner(scenario: Scenario, end: Door) -> None:
    live = scenario.rig.factory.display.frames.generation_of(hub_id("owned"))

    reading = end(scenario, hub_id("owned"))

    assert reading == {
        "kind": "ok",
        "frame_id": hub_id("owned"),
        "outcome": "owner_asked",
    }
    assert scenario.leg.requests == [
        ("frame", "end", {"frame_id": "owned", "generation": live.model_dump()})
    ]
    assert scenario.holds("s-owned")


@door
def test_an_end_action_none_frame_is_refused_as_rejected(
    scenario: Scenario, end: Door
) -> None:
    reading = end(scenario, hub_id("pinned"))

    assert reading["code"] == "rejected"
    assert scenario.holds("s-pinned")


@door
def test_an_unknown_frame_is_refused_as_not_found(
    scenario: Scenario, end: Door
) -> None:
    reading = end(scenario, hub_id("ghost"))

    assert reading["code"] == "not_found"


@door
def test_a_blank_frame_name_is_an_invalid_request(
    scenario: Scenario, end: Door
) -> None:
    reading = end(scenario, " ")

    assert reading["code"] == "invalid_request"


@door
def test_an_owner_frame_whose_owner_left_is_removed(
    scenario: Scenario, end: Door
) -> None:
    scenario.rig.disconnect(_OWNER, scenario.leg)

    reading = end(scenario, hub_id("owned"))

    assert reading == {"kind": "ok", "frame_id": hub_id("owned"), "outcome": "removed"}
    assert not scenario.holds("s-owned")


def test_an_owner_that_drops_after_it_was_asked_has_its_content_removed_and_owed(
    scenario: Scenario,
) -> None:
    frames = scenario.rig.factory.display.frames
    reading = _ops_door(scenario, hub_id("owned"))
    assert reading["outcome"] == "owner_asked"

    scenario.leg.end_calls()  # the owner's session ends before it answers

    deadline = time.monotonic() + 5.0
    while scenario.holds("s-owned") and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not scenario.holds("s-owned")
    assert [end.frame_id for end in frames.owed_ends(_OWNER)] == ["owned"]


@door
def test_a_second_end_while_the_owner_is_asked_is_rejected(
    scenario: Scenario, end: Door
) -> None:
    end(scenario, hub_id("owned"))

    reading = end(scenario, hub_id("owned"))

    assert reading["code"] == "rejected"
    assert len(scenario.leg.requests) == 1


@pytest.mark.parametrize("frame", ["plain", "owned", "pinned", "ghost"])
def test_every_door_returns_the_same_result_for_the_same_request(frame: str) -> None:
    readings: dict[str, Reading] = {}
    for name, end in _DOORS.items():
        scn = Scenario()
        try:
            readings[name] = end(scn, hub_id(frame))
        finally:
            scn.close()

    assert {json.dumps(r, sort_keys=True) for r in readings.values()} == {
        json.dumps(readings["ops"], sort_keys=True)
    }, readings


def test_the_owner_can_end_its_own_frame_by_the_name_it_gave_it(
    scenario: Scenario,
) -> None:
    result = scenario.ops.end_frame("plain", scope=Scope.in_process(_OWNER))

    assert _reading(result) == {
        "kind": "ok",
        "frame_id": hub_id("plain"),
        "outcome": "removed",
    }


@door
def test_a_frame_named_with_a_slash_is_ended(scenario: Scenario, end: Door) -> None:
    scenario.rig.show(_OWNER, "s-slash", frame="logs/today", lifetime="detached")

    reading = end(scenario, hub_id("logs/today"))

    assert reading == {
        "kind": "ok",
        "frame_id": hub_id("logs/today"),
        "outcome": "removed",
    }
    assert not scenario.holds("s-slash")


def test_a_frame_named_with_a_slash_is_removed_over_rest(scenario: Scenario) -> None:
    rig = scenario.rig
    rig.show(DEFAULT_CONNECTION, "s-slash", frame="logs/today", lifetime="detached")
    client = make_client(factory=rig.factory)

    response = client.post(f"/display/frames/{quote('logs/today', safe='')}/remove")

    assert response.status_code == 200
    assert not rig.holds_content(DEFAULT_CONNECTION, "s-slash")


def test_the_rest_route_maps_the_refusals_to_their_statuses(
    scenario: Scenario,
) -> None:
    client = make_client(factory=scenario.rig.factory)

    def status(frame: str) -> int:
        path = f"/display/frames/{quote(hub_id(frame), safe='')}/end"
        return client.post(path).status_code

    assert (status("pinned"), status("ghost"), status("plain")) == (409, 404, 200)
