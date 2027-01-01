"""Renew keepalives retain their wire shape with or without a checkpoint."""

import json

import pytest
from pydantic import TypeAdapter

from punt_lux.wire.model.messages.listen import ClientFrame, RenewFrame


@pytest.mark.parametrize(
    ("frame", "expected"),
    [
        (RenewFrame(), {"kind": "renew"}),
        (RenewFrame(checkpoint=None), {"kind": "renew"}),
        (RenewFrame(checkpoint=7), {"kind": "renew", "checkpoint": 7}),
    ],
)
def test_renew_wire_shape(frame: RenewFrame, expected: dict[str, object]) -> None:
    adapter = TypeAdapter(ClientFrame)
    assert frame.model_dump() == expected
    assert json.loads(frame.model_dump_json()) == expected
    encoded = adapter.dump_json(frame)
    assert json.loads(encoded) == expected
    assert adapter.validate_json(encoded) == frame


def test_renew_respects_field_selection() -> None:
    frame = RenewFrame(checkpoint=7)
    assert frame.model_dump(include={"checkpoint"}) == {"checkpoint": 7}
    assert frame.model_dump(exclude={"checkpoint"}) == {"kind": "renew"}
    assert RenewFrame().model_dump(include={"checkpoint"}) == {}
    adapter = TypeAdapter(ClientFrame)
    assert json.loads(adapter.dump_json(frame, exclude={"kind"})) == {"checkpoint": 7}
    assert json.loads(adapter.dump_json(frame, include={"kind"})) == {"kind": "renew"}


def test_renew_serialization_schema_names_both_fields() -> None:
    schema = TypeAdapter(ClientFrame).json_schema(mode="serialization")
    renew = schema["$defs"]["RenewFrame"]
    assert set(renew["properties"]) == {"kind", "checkpoint"}
