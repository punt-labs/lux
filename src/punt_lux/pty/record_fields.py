"""Typed reading of the objects in a hand-over record."""

from __future__ import annotations

import base64
from typing import Self, cast, final


@final
class RecordFields:
    """One object of a record; a key this build does not know is ignored."""

    _fields: dict[str, object]

    def __new__(cls, value: object) -> Self:
        if not isinstance(value, dict):
            raise ValueError("hand-over record holds no object where one belongs")
        self = super().__new__(cls)
        table = cast("dict[object, object]", value)
        self._fields = {str(key): item for key, item in table.items()}
        return self

    def text(self, key: str) -> str:
        if not isinstance(value := self._value(key), str):
            raise self._wrong(key, "text")
        return value

    def integer(self, key: str) -> int:
        value = self._value(key)
        if not isinstance(value, int) or isinstance(value, bool):
            raise self._wrong(key, "a whole number")
        return value

    def number(self, key: str) -> float:
        """Return a time or deadline; infinity is one that has not come."""
        value = self._value(key)
        if not isinstance(value, int | float) or isinstance(value, bool):
            raise self._wrong(key, "a number")
        return float(value)

    def flag(self, key: str) -> bool:
        if not isinstance(value := self._value(key), bool):
            raise self._wrong(key, "true or false")
        return value

    def blob(self, key: str) -> bytes:
        return base64.b64decode(self.text(key), validate=True)

    def child(self, key: str) -> RecordFields:
        return RecordFields(self._value(key))

    def children(self, key: str) -> tuple[RecordFields, ...]:
        return tuple(RecordFields(item) for item in self._items(key))

    def integers(self, key: str) -> tuple[int, ...]:
        items = self._items(key)
        numbers = tuple(item for item in items if isinstance(item, int))
        if len(numbers) != len(items):
            raise self._wrong(key, "a list of whole numbers")
        return numbers

    def plain(self) -> dict[str, object]:
        """Return the object itself, for a type that reads its own wire shape."""
        return dict(self._fields)

    @staticmethod
    def encoded(data: bytes) -> str:
        """Return ``data`` as ``blob`` reads it back."""
        return base64.b64encode(data).decode("ascii")

    def _items(self, key: str) -> list[object]:
        if not isinstance(value := self._value(key), list):
            raise self._wrong(key, "a list")
        return cast("list[object]", value)

    def _value(self, key: str) -> object:
        if key not in self._fields:
            raise ValueError(f"hand-over record lacks {key!r}")
        return self._fields[key]

    @staticmethod
    def _wrong(key: str, expected: str) -> ValueError:
        return ValueError(f"hand-over record's {key!r} is not {expected}")
