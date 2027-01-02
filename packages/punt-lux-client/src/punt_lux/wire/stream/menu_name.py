"""The rules every name shown in a terminal menu or window title must satisfy."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePath
from typing import ClassVar

from punt_lux.kernel.visibility import Visibility
from punt_lux.wire.stream.control_fields import ControlError


@dataclass(frozen=True, slots=True)
class MenuName:
    """A bounded, printable name; ``field`` names it in every refusal.

    Names reach menu entries and window titles, so every control character is
    refused, C1 included (U+009B is a terminal CSI), and so is any unpaired
    surrogate, which cannot be encoded as UTF-8. Format characters (bidi
    overrides, zero-width marks) and line or paragraph separators are refused
    too: they reorder or break the line a name is shown on. Empty is allowed here; a
    holder that needs a name refuses it where it reads one.
    """

    text: str
    field: str
    MAX_LENGTH: ClassVar[int] = 64

    @classmethod
    def project(cls, path: str) -> str:
        """Require a full, printable checkout path in a menu declaration."""
        if (
            not PurePath(path).is_absolute()
            or not path.isprintable()
            or ".." in PurePath(path).parts
        ):
            raise ControlError("project must be an absolute path without '..'")
        return str(PurePath(path))

    @classmethod
    def folder(cls, text: str) -> str:
        """Validate one menu component; an absent override uses the service name."""
        cls(text, "folder")
        if not text or text != text.strip() or "/" in text or "\\" in text:
            raise ControlError("folder must be one name without surrounding spaces")
        return text

    def __post_init__(self) -> None:
        if len(self.text) > self.MAX_LENGTH:
            raise ControlError(f"{self.field} is longer than {self.MAX_LENGTH}")
        if Visibility.has_hidden_category(self.text):
            raise ControlError(
                f"{self.field} must not contain control, format or separator characters"
            )
        if Visibility.shows_as_blank(self.text):
            raise ControlError(f"{self.field} must have a visible character")
