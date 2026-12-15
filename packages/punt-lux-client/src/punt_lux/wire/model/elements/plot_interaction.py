"""PlotInteraction — whether a plot answers drag and scroll or stays fixed."""

from __future__ import annotations

from typing import Final, Literal, final, get_args

__all__ = ["InteractionMode", "PlotInteraction"]

type InteractionMode = Literal["interactive", "static"]
_MODES: Final[tuple[InteractionMode, ...]] = get_args(InteractionMode.__value__)


@final
class PlotInteraction:
    """Validate the wire ``interaction`` value of a plot at the boundary."""

    __slots__ = ()

    @staticmethod
    def require(value: object) -> InteractionMode:
        """Return ``value`` as a known interaction mode or raise ``ValueError``."""
        if value not in _MODES:
            msg = f"interaction must be one of {_MODES}; got {value!r}"
            raise ValueError(msg)
        return value
