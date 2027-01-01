"""A labelled Screenshot keeps its Room pair through validation, dumps, and caption."""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError

from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.wire.operations.display_probe import Screenshot
from tests.picture_double import picture, picture_payload


def _labelled(**room: object) -> Screenshot:
    """A 4x2 red-screen picture validated with the given room fields."""
    return Screenshot.model_validate({**picture_payload(), **room})


def test_the_room_pair_survives_model_dump_and_both_round_trips() -> None:
    shot = _labelled(room_number=1, room_name="Blue")
    assert (shot.room_number, shot.room_name) == (1, "Blue")

    dumped = shot.model_dump()
    assert (dumped["room_number"], dumped["room_name"]) == (1, "Blue")

    from_dict = Screenshot.model_validate(dumped)
    assert (from_dict.room_number, from_dict.room_name) == (1, "Blue")

    from_json = Screenshot.model_validate_json(shot.model_dump_json())
    assert (from_json.room_number, from_json.room_name) == (1, "Blue")


def test_the_caption_names_the_room_on_one_line_with_the_size_text() -> None:
    shot = _labelled(room_number=1, room_name="Blue")
    assert shot.caption == "Lux, 4 x 2, Room 1 Blue"
    assert "\n" not in shot.caption


def test_an_unnamed_room_caption_carries_the_number_only() -> None:
    shot = _labelled(room_number=7, room_name="")
    assert shot.caption == "Lux, 4 x 2, Room 7"


def test_a_shrunk_caption_keeps_the_shrink_text_and_the_room() -> None:
    noise = RawFrame(400, 200, hashlib.shake_256(b"room-noise").digest(400 * 200 * 4))
    shot = Screenshot.model_validate(
        {
            **noise.screenshot(limit=40_000).model_dump(exclude={"kind"}),
            "room_number": 2,
            "room_name": "Blue",
        }
    )
    assert shot.caption == (
        f"Lux, {shot.width} x {shot.height}, shrunk from 400 x 200 to fit, Room 2 Blue"
    )


def test_a_room_number_without_a_name_is_refused() -> None:
    with pytest.raises(ValidationError, match="together"):
        _labelled(room_number=1)


def test_a_room_name_without_a_number_is_refused() -> None:
    with pytest.raises(ValidationError, match="together"):
        _labelled(room_name="Blue")


@pytest.mark.parametrize(
    "number",
    [0, -1, True, False, 1.0, "1"],
    ids=["zero", "negative", "true", "false", "float", "string"],
)
def test_a_room_number_that_is_not_a_positive_strict_int_is_refused(
    number: object,
) -> None:
    with pytest.raises(ValidationError):
        _labelled(room_number=number, room_name="Blue")


@pytest.mark.parametrize(
    "name",
    ["Blue\n", "Blue\nRoom", "Blue\r", "Blue\r\nRoom"],
    ids=["trailing-newline", "inner-newline", "carriage-return", "crlf"],
)
def test_a_room_name_carrying_a_line_break_is_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        _labelled(room_number=1, room_name=name)


def test_an_unlabelled_screenshot_dumps_exactly_as_before() -> None:
    shot = picture()
    assert (shot.room_number, shot.room_name) == (None, None)
    assert set(shot.model_dump(exclude={"kind"})) == {
        "png",
        "width",
        "height",
        "captured_width",
        "captured_height",
    }
    assert "room" not in shot.model_dump_json()
    assert shot.caption == "Lux, 4 x 2"


def test_the_serialization_schema_names_properties_and_required_originals() -> None:
    """OpenAPI reads the serialization schema; the room labels must appear
    as named optional properties beside the original required fields.
    """
    schema = Screenshot.model_json_schema(mode="serialization")
    assert set(schema["properties"]) == {
        "kind",
        "png",
        "width",
        "height",
        "captured_width",
        "captured_height",
        "room_number",
        "room_name",
    }
    assert schema["required"] == [
        "png",
        "width",
        "height",
        "captured_width",
        "captured_height",
    ]


def test_the_validation_and_serialization_schemas_agree_on_shape() -> None:
    validation = Screenshot.model_json_schema(mode="validation")
    serialization = Screenshot.model_json_schema(mode="serialization")
    assert set(validation["properties"]) == set(serialization["properties"])
    assert validation["required"] == serialization["required"]
