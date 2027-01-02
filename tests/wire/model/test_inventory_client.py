"""Pin the Display inventory format and reject malformed or duplicate rows."""

import pytest

from punt_lux.wire.model.inventory_client import InventoryClient


def test_round_trip_preserves_ownership_without_membership() -> None:
    client = InventoryClient("a", "Editor", "lux", "", ("s1", "s2"))
    row = client.to_dict()
    assert row == {
        "key": "a",
        "name": "Editor",
        "project": "lux",
        "room": "",
        "scenes": ["s1", "s2"],
    }
    assert InventoryClient.decode_all([row]) == (client,)
    with pytest.raises(ValueError, match="duplicate"):
        InventoryClient.decode_all([row, row])


@pytest.mark.parametrize("invalid", [{"key": ""}, {"room": None}, {"scenes": [1]}])
def test_invalid_rows_reject_the_whole_inventory(invalid: dict[str, object]) -> None:
    row = InventoryClient("a", "", "", "", ()).to_dict()
    with pytest.raises(ValueError, match="invalid inventory client"):
        InventoryClient.decode_all([row, {**row, "key": "b", **invalid}])
