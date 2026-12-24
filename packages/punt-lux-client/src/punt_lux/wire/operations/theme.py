"""The current-theme result: which theme the display wears and which it offers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from punt_lux.wire.model.messages.menu import ThemeName
from punt_lux.wire.operations.common import OpError

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["ThemeName", "ThemeState"]


class ThemeState(BaseModel):
    """The active theme and the themes available to switch to."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["ok"] = "ok"
    theme: ThemeName
    available: list[ThemeName]

    @classmethod
    def from_payload(cls, payload: Mapping[str, object]) -> ThemeState | OpError:
        """Build from the display's ``get_theme`` reply, or reject a malformed one.

        The reply names the current theme and enumerates the available ones, both
        as bare theme names; a name the type does not recognize fails validation
        loudly rather than being silently dropped.
        """
        try:
            return cls.model_validate(
                {
                    "theme": payload.get("current"),
                    "available": payload.get("available", []),
                }
            )
        except ValidationError as exc:
            return OpError.from_reply(exc)
