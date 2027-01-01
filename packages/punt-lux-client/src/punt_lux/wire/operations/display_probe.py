"""Screenshot and ping results — display facts a probe reads back."""

from __future__ import annotations

import base64
from typing import TYPE_CHECKING, Annotated, ClassVar, Literal, Self, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    GetJsonSchemaHandler,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

if TYPE_CHECKING:
    from pydantic.json_schema import JsonSchemaValue
    from pydantic_core import core_schema

__all__ = ["Pong", "Screenshot"]

# A PNG header holds each side in four bytes.
type _Side = Annotated[int, Field(gt=0, lt=2**32)]


def _inline_refs(node: object, defs: dict[str, object]) -> object:
    """Replace every ``#/$defs/...`` reference with its definition inlined."""
    if isinstance(node, dict):
        mapping = cast("dict[str, object]", node)
        ref = mapping.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/$defs/"):
            return _inline_refs(defs[ref.rsplit("/", 1)[-1]], defs)
        return {key: _inline_refs(value, defs) for key, value in mapping.items()}
    if isinstance(node, list):
        return [_inline_refs(value, defs) for value in cast("list[object]", node)]
    return node


class Screenshot(BaseModel):
    """A picture of the display, carried to the caller as base64 PNG text.

    ``width`` and ``height`` are the picture's own; the ``captured_`` pair is the
    screen's, which is larger when the picture was shrunk to fit the limit.
    Neither the repr nor a validation error ever holds the picture.
    """

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    # What model providers accept for one picture, counted in base64 bytes.
    LIMIT: ClassVar[int] = 5 * 1024 * 1024

    kind: Literal["ok"] = "ok"
    png: str = Field(repr=False)
    width: _Side
    height: _Side
    captured_width: _Side
    captured_height: _Side

    # The Room a labelled picture came from.  Both keys are given together
    # or not at all; while unset they drop out of every dump, so an
    # unlabelled picture's payload is exactly what it has always been.
    room_number: int | None = Field(default=None, gt=0, strict=True)
    room_name: str | None = Field(default=None, strict=True, pattern=r"^[^\r\n]*$")

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len(self.png) > self.LIMIT:
            msg = f"picture is over the {self.LIMIT} byte limit: {len(self.png)}"
            raise ValueError(msg)
        head = base64.b64decode(self.png, validate=True)[:24]
        size = self.width.to_bytes(4) + self.height.to_bytes(4)
        if head[:8] != b"\x89PNG\r\n\x1a\n" or head[16:] != size:
            msg = f"picture is not a {self.width} x {self.height} PNG"
            raise ValueError(msg)
        if self.width > self.captured_width or self.height > self.captured_height:
            msg = "picture is larger than the screen it was captured from"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _check_room_pair(self) -> Self:
        """Refuse a room label that carries only half of the pair."""
        if (self.room_number is None) != (self.room_name is None):
            msg = "room_number and room_name must be given together"
            raise ValueError(msg)
        return self

    @model_serializer(mode="wrap")
    def _serialize_room_labels(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, object]:
        """Omit unset Room fields after applying the caller's field selection."""
        data: dict[str, object] = handler(self)
        if self.room_number is None:
            data.pop("room_number", None)
        if self.room_name is None:
            data.pop("room_name", None)
        return data

    @classmethod
    def __get_pydantic_json_schema__(
        cls,
        schema: core_schema.CoreSchema,
        handler: GetJsonSchemaHandler,
    ) -> JsonSchemaValue:
        """Name every property in the serialization schema too.

        The wrap serializer's dict return collapses it to a bare object;
        the field-based validation schema is the one OpenAPI should see,
        with its ``$defs`` references inlined into the properties.
        """
        json_schema = handler(schema)
        if handler.mode == "serialization" and "properties" not in json_schema:
            result = cls.model_json_schema(mode="validation")
            defs = result.pop("$defs", {})
            return cast("JsonSchemaValue", _inline_refs(result, defs))
        return json_schema

    @property
    def data(self) -> bytes:
        """The PNG's bytes."""
        return base64.b64decode(self.png)

    @property
    def caption(self) -> str:
        """Name the image size, original size if shrunk, and Room if supplied."""
        size = f"Lux, {self.width} x {self.height}"
        screen = (self.captured_width, self.captured_height)
        if (self.width, self.height) != screen:
            size = f"{size}, shrunk from {screen[0]} x {screen[1]} to fit"
        if self.room_number is None:
            return size
        room = f"Room {self.room_number}"
        if self.room_name:
            room = f"{room} {self.room_name}"
        return f"{size}, {room}"


class Pong(BaseModel):
    """Report the result of a completed ping round-trip."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    rtt_seconds: float
