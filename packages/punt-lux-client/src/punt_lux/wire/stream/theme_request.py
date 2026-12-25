"""Tell the daemon which theme a Display wears."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar, Literal, Self

from punt_lux.wire.model.messages.menu import ThemeName
from punt_lux.wire.stream.control_fields import ControlError, ControlFields


@dataclass(frozen=True, slots=True)
class ThemeRequest:
    """The theme of the Display on this connection.

    The first on a connection declares what the Display already wears; a later
    one is a person's choice. The reply is an empty success.
    """

    request_id: int
    theme: ThemeName
    OP: ClassVar[Literal["theme"]] = "theme"

    def __post_init__(self) -> None:
        self._parse(self.to_dict())

    def to_dict(self) -> dict[str, object]:
        return {"id": self.request_id, "op": self.OP, "theme": self.theme}

    @classmethod
    def from_dict(cls, raw: Mapping[str, object]) -> Self:
        return cls(*cls._parse(raw))

    @classmethod
    def _parse(cls, raw: Mapping[str, object]) -> tuple[int, ThemeName]:
        fields = ControlFields(raw)
        fields.shape(cls.OP, frozenset({"id", "op", "theme"}))
        request_id = fields.request_id()
        match fields.text("theme", 16):
            case "dark":
                return request_id, "dark"
            case "light":
                return request_id, "light"
            case _:
                raise ControlError("theme must be dark or light")
