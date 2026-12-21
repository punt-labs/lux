"""``GroupWire`` — decode one nested option group of a markdown element."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Self, TypeGuard, cast, final

from punt_lux.wire.model.elements.element_wire import ElementWireContext

__all__ = ["GroupWire"]


@final
class GroupWire:
    """The fields of one option group (``dialect``, ``document``, ...) on the wire.

    Each field is read by name and type; ``done`` then refuses any key the group
    does not define, so a misspelt option is an error the agent sees, not a
    silent default.
    """

    _group: str
    _left: dict[str, object]
    __slots__ = ("_group", "_left")

    def __new__(cls, group: str, raw: object) -> Self:
        if not isinstance(raw, Mapping):
            msg = (
                f"markdown element '{group}' must be an object, "
                f"got {type(raw).__name__}"
            )
            raise ElementWireContext.refusal(msg)
        self = super().__new__(cls)
        self._group = group
        # The options not read yet: each reader takes its own out.
        self._left = dict(cast("Mapping[str, object]", raw))
        return self

    def flag(self, name: str, *, default: bool) -> bool:
        """Return the boolean ``name``, or ``default`` when absent."""
        raw = self._left.pop(name, default)
        if not isinstance(raw, bool):
            raise self._wrong(name, "a boolean", raw)
        return raw

    def count(self, name: str, *, default: int, low: int, high: int) -> int:
        """Return the integer ``name`` within ``low..high``, or ``default``."""
        raw = self._left.pop(name, default)
        if isinstance(raw, bool) or not isinstance(raw, int):
            raise self._wrong(name, "an integer", raw)
        if not low <= raw <= high:
            raise self._wrong(name, f"an integer from {low} to {high}", raw)
        return raw

    def number(self, name: str, *, default: float, low: float, high: float) -> float:
        """Return the number ``name`` within ``low..high``, or ``default``."""
        raw = self._left.pop(name, default)
        if not self._is_number(raw):
            raise self._wrong(name, "a number", raw)
        if not low <= raw <= high:
            raise self._wrong(name, f"a number from {low} to {high}", raw)
        return float(raw)

    def maybe_number(self, name: str, *, low: float, high: float) -> float | None:
        """Return the number ``name`` within ``low..high``, or ``None`` if absent."""
        if self._left.get(name) is None:
            self._left.pop(name, None)
            return None
        return self.number(name, default=low, low=low, high=high)

    def numbers(
        self,
        name: str,
        *,
        default: tuple[float, ...],
        low: float,
        high: float,
    ) -> tuple[float, ...]:
        """Return the list ``name`` of as many numbers as ``default`` has."""
        raw = self._left.pop(name, list(default))
        if not self._is_numbers(raw, len(default)):
            raise self._wrong(name, f"a list of {len(default)} numbers", raw)
        values = tuple(map(float, raw))
        if not self._within(values, low, high):
            raise self._wrong(name, f"numbers from {low} to {high}", raw)
        return values

    def choice[T: str](self, name: str, *, default: T, options: tuple[T, ...]) -> T:
        """Return the string ``name`` if it is one of ``options``, else ``default``."""
        raw = self._left.pop(name, default)
        for option in options:
            if option == raw:
                return option
        raise self._wrong(name, f"one of {list(options)}", raw)

    def text(self, name: str, *, default: str) -> str:
        """Return the string ``name``, or ``default`` when absent."""
        raw = self._left.pop(name, default)
        if not isinstance(raw, str):
            raise self._wrong(name, "a string", raw)
        return raw

    def done(self) -> None:
        """Refuse any key of the group that no field read."""
        if self._left:
            msg = (
                f"markdown element '{self._group}' has no option "
                f"{sorted(self._left)[0]!r}"
            )
            raise ElementWireContext.refusal(msg)

    @staticmethod
    def _within(values: tuple[float, ...], low: float, high: float) -> bool:
        return all(low <= value <= high for value in values)

    @staticmethod
    def _is_numbers(raw: object, size: int) -> TypeGuard[list[float]]:
        return (
            isinstance(raw, list)
            and len(cast("list[object]", raw)) == size
            and all(GroupWire._is_number(item) for item in cast("list[object]", raw))
        )

    @staticmethod
    def _is_number(raw: object) -> TypeGuard[float]:
        return isinstance(raw, int | float) and not isinstance(raw, bool)

    def _wrong(self, name: str, expected: str, raw: object) -> ValueError:
        msg = (
            f"markdown element '{self._group}.{name}' must be {expected}, "
            f"got {type(raw).__name__}"
        )
        return ElementWireContext.refusal(msg)
