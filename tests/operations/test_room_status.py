"""Exercise Room status from the actual MCP callable without contacting a Display."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.tools import room_status, tools
from punt_lux.wire.operations.room_status import RoomStatus
from tests.rest._fakes import ForbiddenPort, make_facade

if TYPE_CHECKING:
    import pytest


def test_room_status_without_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    facade = make_facade(display_port=ForbiddenPort())
    monkeypatch.setattr(tools, "OPERATIONS", facade)
    assert room_status().model_dump(mode="json") == {
        "room_id": None,
        "local": [],
        "remote": [],
    }
    assert (
        room_status()
        == facade.room_status(scope=tools.scope())
        == RoomStatus(room_id=None, local=())
    )
