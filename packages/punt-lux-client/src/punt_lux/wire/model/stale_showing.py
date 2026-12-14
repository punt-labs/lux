"""``StaleShowingError`` — a close that names a showing the Hub has replaced."""

from __future__ import annotations

from typing import final

from punt_lux.wire.model.interaction_errors import InteractionError

__all__ = ["StaleShowingError"]


@final
class StaleShowingError(InteractionError):
    """A popup's close names an earlier showing than the one the Hub holds."""

    @classmethod
    def require_current(cls, closed: int, current: int) -> None:
        """Raise unless the close names the showing ``current``."""
        if closed != current:
            msg = f"close of showing {closed} dropped; current showing {current}"
            raise cls(msg)

    def __str__(self) -> str:
        return str(self.args[0])
