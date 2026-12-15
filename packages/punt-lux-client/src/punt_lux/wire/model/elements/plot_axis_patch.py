"""AxisPatch — decodes the keys of a wire axis mapping onto a ``PlotAxis``."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, cast, final

if TYPE_CHECKING:
    from punt_lux.wire.model.elements.plot_axis import PlotAxis

__all__ = ["AxisPatch"]


@final
@dataclass(frozen=True, slots=True)
class AxisPatch:
    """One axis mapping read from the wire, named by ``where`` in error messages.

    The mapping is closed: it must be a mapping, every key must be one the axis
    has, and each value must decode. Keys it omits keep the axis's own values.
    """

    where: str

    def apply(self, axis: PlotAxis, raw: object) -> PlotAxis:
        """Return ``axis`` with the keys of ``raw`` replaced and the rest kept."""
        keys = self._checked_keys(raw)
        decoders = self._decoders()
        # Any: dataclasses.replace takes each field's own type; the decoders
        # return exactly the type of the field their key names.
        changes: dict[str, Any] = {
            k: decoders[k](keys[k], f"{self.where}.{k}") for k in keys
        }
        return replace(axis, **changes)

    def _checked_keys(self, raw: object) -> Mapping[str, object]:
        """Return ``raw`` as a mapping of known keys or raise ``ValueError``."""
        if not isinstance(raw, Mapping):
            msg = f"{self.where} must be a mapping; got {type(raw).__name__}"
            raise ValueError(msg)
        keys = cast("Mapping[str, object]", raw)
        allowed = self._decoders()
        unknown = sorted(set(keys) - allowed.keys())
        if unknown:
            msg = (
                f"{self.where} has unknown key(s) {unknown}; allowed: {sorted(allowed)}"
            )
            raise ValueError(msg)
        return keys

    def _decoders(self) -> dict[str, Callable[[object, str], object]]:
        """Return the decoder for each key an axis mapping may carry."""
        return {
            "categories": self._categories,
            "integer_ticks": self._flag,
            "padding": self._padding,
        }

    @staticmethod
    def _categories(value: object, where: str) -> tuple[str, ...]:
        """Return ``value`` as a tuple of category names or raise."""
        if not isinstance(value, list):
            msg = f"{where} must be a list of strings; got {type(value).__name__}"
            raise ValueError(msg)
        names = cast("list[object]", value)
        for i, name in enumerate(names):
            if not isinstance(name, str):
                msg = f"{where}[{i}] must be a string; got {type(name).__name__}"
                raise ValueError(msg)
        return tuple(cast("list[str]", names))

    @staticmethod
    def _flag(value: object, where: str) -> bool:
        """Return ``value`` as a bool or raise."""
        if not isinstance(value, bool):
            msg = f"{where} must be a bool; got {type(value).__name__}"
            raise ValueError(msg)
        return value

    @staticmethod
    def _padding(value: object, where: str) -> float:
        """Return ``value`` as a finite, non-negative number or raise."""
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
            or value < 0
        ):
            msg = f"{where} must be a non-negative number; got {value!r}"
            raise ValueError(msg)
        return float(value)
