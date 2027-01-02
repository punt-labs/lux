"""The callback operations' request model.

``RegisterCallbackRequest`` is the never-raising parse of a callback a session
asks to register.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from punt_lux.wire.model.session_callback import SessionCallback
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from punt_lux.wire.operations.callback_fields import CallbackFields

__all__ = ["RegisterCallbackRequest", "UnregisterCallbackRequest"]


class RegisterCallbackRequest(BaseModel):
    """One callback registration; ``parse`` builds it or returns an ``OpError``."""

    model_config = ConfigDict(frozen=True)

    callback: SessionCallback

    def rest_args(self) -> tuple[str, str, str | None, str]:
        """Return this callback's fields as the low-level transport's bare args."""
        callback = self.callback
        return callback.id, callback.label, callback.frame_id, callback.shortcut

    @classmethod
    def parse(cls, raw: CallbackFields) -> RegisterCallbackRequest | OpError:
        """Validate ``raw``, or return an ``OpError`` instead of raising."""
        try:
            callback = SessionCallback(
                id=raw.callback_id,
                label=raw.label,
                frame_id=raw.frame_id,
                shortcut=raw.shortcut,
                leading=raw.leading,
                folder=raw.folder,
                project=raw.project,
            )
        except ValidationError as exc:
            return OpError.from_validation(exc)
        return cls(callback=callback)


class UnregisterCallbackRequest(BaseModel):
    """One callback withdrawal; ``parse`` builds it or returns an ``OpError``."""

    model_config = ConfigDict(frozen=True)

    callback_id: str = Field(min_length=1)

    @classmethod
    def parse(cls, callback_id: str) -> UnregisterCallbackRequest | OpError:
        """Validate ``callback_id``, or return an ``OpError`` instead of raising."""
        try:
            return cls(callback_id=callback_id)
        except ValidationError as exc:
            return OpError.from_validation(exc)
