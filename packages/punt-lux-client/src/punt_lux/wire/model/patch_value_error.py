"""PatchValueError — a patched or decoded value the element refuses."""

from __future__ import annotations

import math

__all__ = ["PatchValueError"]


class PatchValueError(ValueError, TypeError):
    """The agent's value for a field is wrong: the wrong type or out of range.

    The one error a setter or an element codec raises for a bad value. It is both a
    ``ValueError`` and a ``TypeError`` because callers have always caught either
    for a refused value; the Hub catches this class alone, so a defect in a setter
    (an ``AttributeError``, a ``TypeError`` from our own arithmetic) is not told to
    the agent as a bad value.
    """

    @staticmethod
    def shown(value: object) -> str:
        """Return ``value`` for an error message, bounded in size.

        An oversized integer is shown by its bit length (``repr`` of one past the
        interpreter's digit limit raises); any other text is cut at 80 characters.
        """
        bits = PatchValueError._bits(value)
        return (
            f"an integer of {bits} bits" if bits > 64 else PatchValueError._cut(value)
        )

    @staticmethod
    def _bits(value: object) -> int:
        """Return the bit length of an integer ``value``; zero for anything else."""
        return value.bit_length() if type(value) is int else 0

    @staticmethod
    def _cut(value: object) -> str:
        """Return ``repr(value)`` cut at 80 characters."""
        text = PatchValueError._repr(value)
        return text if len(text) <= 80 else f"{text[:77]}..."

    @staticmethod
    def _repr(value: object) -> str:
        """Return ``repr(value)``; a container past the digit limit is not shown."""
        try:
            return repr(value)
        except ValueError:
            return "a value too large to show"

    @staticmethod
    def float_of(value: int | float, where: str) -> float:
        """Return ``value`` as a ``float``; an integer beyond float range is refused."""
        return PatchValueError._in_range(value, where)

    @staticmethod
    def finite_of(value: int | float, where: str) -> float:
        """Return ``value`` as a finite ``float``; overflow, NaN, infinity refused."""
        number = PatchValueError._in_range(value, where)
        if not math.isfinite(number):
            msg = f"{where} must be finite; got {value!r}"
            raise PatchValueError(msg)
        return number

    @staticmethod
    def _in_range(value: int | float, where: str) -> float:
        """Return ``float(value)``; an integer beyond float range is refused."""
        try:
            return float(value)
        except OverflowError as exc:
            msg = (
                f"{where} must be a number in float range, "
                f"got {PatchValueError.shown(value)}"
            )
            raise PatchValueError(msg) from exc
