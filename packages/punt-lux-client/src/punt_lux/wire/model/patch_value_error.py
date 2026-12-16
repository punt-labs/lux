"""PatchValueError — a patched or decoded value the element refuses."""

from __future__ import annotations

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
    def float_of(value: int | float, where: str) -> float:
        """Return ``value`` as a ``float``; an integer beyond float range is refused."""
        try:
            return float(value)
        except OverflowError as exc:
            msg = f"{where} must be a number in float range, got a huge integer"
            raise PatchValueError(msg) from exc
