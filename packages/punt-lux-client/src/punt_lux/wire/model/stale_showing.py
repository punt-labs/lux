"""``StaleShowingError`` — a close that names a showing the Hub has replaced."""

from __future__ import annotations

from typing import final

from punt_lux.wire.model.ids import ElementId, SceneId
from punt_lux.wire.model.interaction_errors import InteractionError, WrongKindError

__all__ = ["StaleShowingError"]


@final
class StaleShowingError(InteractionError):
    """A popup's close names an earlier showing than the one the Hub holds."""

    @classmethod
    def require_made(
        cls, scene_id: SceneId, element_id: ElementId, closed: int, current: int
    ) -> None:
        """Raise ``WrongKindError`` if ``closed`` names a showing never made."""
        if closed > current:
            raise WrongKindError.of(
                scene_id,
                element_id,
                f"a close of showing {current}",
                f"a close of showing {closed}",
            )

    @classmethod
    def require_current(cls, closed: int, current: int) -> None:
        """Raise this error if ``closed`` names a showing the Hub has replaced."""
        if closed < current:
            msg = f"close of showing {closed} dropped; current showing {current}"
            raise cls(msg)

    def __str__(self) -> str:
        return str(self.args[0])
