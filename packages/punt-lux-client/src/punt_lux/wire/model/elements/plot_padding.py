"""Padding — the clear fraction of an axis range, decoded from one wire number."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Self, final

from punt_lux.wire.model.patch_value_error import PatchValueError

__all__ = ["Padding"]


@final
@dataclass(frozen=True, slots=True)
class Padding:
    """A finite, non-negative fraction of the data range left clear on each side."""

    value: float

    @classmethod
    def from_wire(cls, raw: object, where: str) -> Self:
        """Decode ``raw`` (named ``where`` in errors) or raise ``PatchValueError``."""
        msg = f"{where} must be a non-negative number; got {cls._shown(raw)}"
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            raise PatchValueError(msg)
        try:
            number = float(raw)
        except OverflowError as exc:  # an int too large for a float
            raise PatchValueError(msg) from exc
        if not 0 <= number < math.inf:  # false for NaN, negatives and infinity
            raise PatchValueError(msg)
        return cls(number + 0.0)  # -0.0 + 0.0 is 0.0: one zero on the wire

    @staticmethod
    def _shown(raw: object) -> str:
        """Return ``raw`` for an error message, an oversized integer by its size."""
        if isinstance(raw, int) and not isinstance(raw, bool) and raw.bit_length() > 64:
            return f"an integer of {raw.bit_length()} bits"
        return repr(raw)
