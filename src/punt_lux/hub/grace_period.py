"""GracePeriod — how long an owned frame outlives its owner's last leg (DES-109)."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["GracePeriod"]


@final
class GracePeriod:
    """How long an owned frame outlives its owner's last listen leg."""

    ENVIRONMENT: ClassVar[str] = "LUX_OWNED_FRAME_GRACE_SECONDS"
    # Owners cannot change the default: only the Hub's own environment does.
    _DEFAULT_SECONDS: ClassVar[float] = 300.0

    _seconds: float
    __slots__ = ("_seconds",)

    def __new__(cls, seconds: float) -> Self:
        """Hold ``seconds``, which must be a positive, finite number.

        Raises:
            ValueError: ``seconds`` is zero, negative, infinite or not a number.
        """
        if not math.isfinite(seconds) or seconds <= 0:
            msg = f"owned frame grace must be a positive number of seconds: {seconds!r}"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._seconds = seconds
        return self

    @classmethod
    def default(cls) -> Self:
        """Return the period a Hub runs with unless its operator sets one."""
        return cls(cls._DEFAULT_SECONDS)

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> Self:
        """Read the period the Hub's operator set, or the default when none is set.

        Raises:
            ValueError: The setting is not a positive, finite number of seconds.
        """
        raw = environ.get(cls.ENVIRONMENT)
        if raw is None:
            return cls.default()
        try:
            return cls(float(raw))
        except ValueError as error:
            msg = f"{cls.ENVIRONMENT} must be a positive number of seconds: {raw!r}"
            raise ValueError(msg) from error

    @property
    def seconds(self) -> float:
        """Return the period in seconds."""
        return self._seconds
