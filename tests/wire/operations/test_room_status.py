"""The local roster does not imply global presence."""

from __future__ import annotations

from punt_lux.wire.operations.room_status import RoomStatus


def test_room_status_wire() -> None:
    status = RoomStatus(room_id="a" * 32, local=("alpha", "beta"))
    assert RoomStatus.model_validate_json(status.model_dump_json()) == status
    assert status.model_dump(mode="json")["local"] == ["alpha", "beta"]
