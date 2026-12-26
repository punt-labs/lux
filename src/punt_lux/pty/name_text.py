"""Untrusted text from a terminal's program, made fit to be a name."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from punt_lux.kernel.visibility import Visibility
from punt_lux.wire.stream.menu_name import MenuName


@dataclass(frozen=True, slots=True)
class NameText:
    """Text a program chose: bounded before it is read, safe once shown."""

    raw: str

    # More than a name can hold, so trimming still finds one.
    MAX_READ: ClassVar[int] = 1024
    # Joins emoji; kept until status glyphs have been told apart from words.
    _JOINER: ClassVar[str] = "\u200d"

    @property
    def words(self) -> tuple[str, ...]:
        """The text's words, without control or format characters."""
        kept = "".join(
            char
            for char in self.raw[: self.MAX_READ]
            if char.isspace()
            or char == self._JOINER
            or not Visibility.has_hidden_category(char)
        )
        return tuple(kept.split())

    @property
    def name(self) -> str:
        """The text as a name of at most the label limit; empty when none shows."""
        text = " ".join(self.words).replace(self._JOINER, "")
        text = text[: MenuName.MAX_LENGTH].strip()
        return "" if Visibility.shows_as_blank(text) else text
