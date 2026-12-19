"""``show_outcome`` is one read from four doors, and every door gives one answer.

The ops facade, the library accessor, the ``show_outcome`` MCP tool and the REST
route each read what became of a show the caller sent. Every door starts from a
fresh store, because reading an outcome settles it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING, Self, final
from unittest.mock import patch

import pytest

import punt_lux.tools as tools_pkg
from punt_lux.client.frame import FrameAccessor
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.tools import tools as core
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.owner_counts import ShowRequestId
from punt_lux.wire.operations import OpError, Scope
from punt_lux.wire.operations.show_outcome_reply import ShowOutcomeReply
from tests.hub.owned_frame_rig import Rig
from tests.rest._fakes import (
    DEFAULT_CONNECTION,
    ForbiddenPort,
    make_client,
    make_facade,
)

if TYPE_CHECKING:
    from punt_lux.operations import Operations
    from punt_lux.wire.operations.show_outcome import ShowOutcome

_OWNER = DEFAULT_CONNECTION
_REQUEST = ShowRequestId(nonce="proc-a", number=1)
_IDENTITY = ClientIdentity(kind="cli", name="outcome-door")

Reading = dict[str, object]
Door = Callable[["Scenario"], Reading]


@final
class Scenario:
    """One owner that showed with a request id, and a real ``Operations`` over it."""

    rig: Rig
    ops: Operations

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.rig = Rig(GracePeriod.default())
        self.rig.connect(_OWNER)
        self.rig.show(_OWNER, "s1", lifetime="detached", request_id=_REQUEST)
        self.ops = make_facade(display_port=ForbiddenPort(), factory=self.rig.factory)
        return self


def _reading(result: ShowOutcome | OpError) -> Reading:
    assert not isinstance(result, OpError)
    return {"outcome": result.outcome, "serial": result.frame_generation.serial}


def _body_reading(body: dict[str, object] | OpError) -> Reading:
    return _reading(ShowOutcomeReply(body).read())


def _ops_door(scn: Scenario) -> Reading:
    return _body_reading(
        scn.ops.show_outcome(
            _REQUEST.nonce, _REQUEST.number, scope=Scope.in_process(_OWNER)
        )
    )


def _library_door(scn: Scenario) -> Reading:
    accessor = FrameAccessor(scn.ops, _IDENTITY, Scope.in_process(_OWNER))
    return _reading(asyncio.run(accessor.show_outcome(_REQUEST)))


def _mcp_door(scn: Scenario) -> Reading:
    with (
        patch.object(core, "OPERATIONS", scn.ops),
        patch.object(core, "scope", lambda: Scope.in_process(_OWNER)),
        patch.object(core, "_identity", lambda: _IDENTITY),
    ):
        return _body_reading(tools_pkg.show_outcome(_REQUEST.nonce, _REQUEST.number))


def _rest_door(scn: Scenario) -> Reading:
    client = make_client(factory=scn.rig.factory)
    response = client.post(f"/display/shows/{_REQUEST.nonce}/{_REQUEST.number}/outcome")
    return _body_reading(response.json())


_DOORS: dict[str, Door] = {
    "ops": _ops_door,
    "library": _library_door,
    "mcp": _mcp_door,
    "rest": _rest_door,
}
door = pytest.mark.parametrize("read", _DOORS.values(), ids=_DOORS.keys())


@door
def test_every_door_reads_the_show_applied_with_its_generation(read: Door) -> None:
    assert read(Scenario()) == {"outcome": "applied", "serial": 1}


@door
def test_the_answer_is_given_once(read: Door) -> None:
    scn = Scenario()
    read(scn)

    assert (
        scn.ops.show_outcome(
            _REQUEST.nonce, _REQUEST.number, scope=Scope.in_process(_OWNER)
        )["outcome"]
        == "unknown"
    )


def test_one_caller_never_reads_another_callers_outcome() -> None:
    scn = Scenario()

    stranger = scn.ops.show_outcome(
        _REQUEST.nonce, _REQUEST.number, scope=Scope.in_process(ConnectionId("x"))
    )

    assert stranger["outcome"] == "unknown"
