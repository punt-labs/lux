"""``GroupWire`` — decode one nested option group of a markdown element."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields
from typing import TYPE_CHECKING, Self, cast, final

from punt_lux.wire.model.elements.element_wire import ElementWireContext

if TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = ["GroupWire"]


@final
class GroupWire:
    """The fields of one option group (``dialect``, ``document``, ...) on the wire.

    Each field is read by name and type; ``done`` then refuses any key the group
    does not define, so a misspelt option is an error the agent sees, not a
    silent default.
    """

    _group: str
    _raw: Mapping[str, object]
    _read: set[str]
    __slots__ = ("_group", "_raw", "_read")

    def __new__(cls, group: str, raw: object) -> Self:
        if not isinstance(raw, Mapping):
            msg = (
                f"markdown element '{group}' must be an object, "
                f"got {type(raw).__name__}"
            )
            raise ElementWireContext.refusal(msg)
        self = super().__new__(cls)
        self._group = group
        self._raw = cast("Mapping[str, object]", raw)
        self._read = set()
        return self

    @staticmethod
    def changed(value: DataclassInstance) -> dict[str, object]:
        """Return the fields of an option group that differ from their defaults."""
        out: dict[str, object] = {}
        for spec in fields(value):
            current = getattr(value, spec.name)
            if current != spec.default:
                out[spec.name] = current
        return out

    def flag(self, name: str, *, default: bool) -> bool:
        """Return the boolean ``name``, or ``default`` when absent."""
        raw = self._pop(name, default)
        if not isinstance(raw, bool):
            raise self._wrong(name, "a boolean", raw)
        return raw

    def count(self, name: str, *, default: int, low: int, high: int) -> int:
        """Return the integer ``name`` within ``low..high``, or ``default``."""
        raw = self._pop(name, default)
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise self._wrong(name, "an integer", raw)
        if not low <= raw <= high:
            raise self._wrong(name, f"an integer from {low} to {high}", raw)
        return raw

    def text(self, name: str, *, default: str) -> str:
        """Return the string ``name``, or ``default`` when absent."""
        raw = self._pop(name, default)
        if not isinstance(raw, str):
            raise self._wrong(name, "a string", raw)
        return raw

    def done(self) -> None:
        """Refuse any key of the group that no field read."""
        unknown = sorted(set(self._raw) - self._read)
        if unknown:
            msg = f"markdown element '{self._group}' has no option {unknown[0]!r}"
            raise ElementWireContext.refusal(msg)

    def _pop(self, name: str, default: object) -> object:
        self._read.add(name)
        return self._raw.get(name, default)

    def _wrong(self, name: str, expected: str, raw: object) -> ValueError:
        msg = (
            f"markdown element '{self._group}.{name}' must be {expected}, "
            f"got {type(raw).__name__}"
        )
        return ElementWireContext.refusal(msg)
