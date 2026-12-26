"""Untrusted text, from a program or a person, made fit to be a name."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import ClassVar

from punt_lux.kernel.visibility import Visibility
from punt_lux.wire.stream.menu_name import MenuName


@dataclass(frozen=True, slots=True)
class NameText:
    """Text someone else chose: bounded before it is read, safe once shown."""

    raw: str

    # More than a name can hold, so trimming still finds one.
    MAX_READ: ClassVar[int] = 1024
    # Joins emoji; kept until status glyphs have been told apart from words.
    _JOINER: ClassVar[str] = "\u200d"
    # A frame name's separator, which a name must not be able to imitate. Colons
    # parted only by characters that draw as blank still read as the separator.
    _SEPARATOR: ClassVar[re.Pattern[str]] = re.compile(
        rf"\s*:(?:[{''.join(sorted(Visibility.BLANK))}]*:)+\s*"
    )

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
    def cleaned(self) -> str:
        """The text as one part of a frame's name, whatever its length.

        Empty when nothing in it shows.
        """
        text = " ".join(self.words).replace(self._JOINER, "")
        text = self._SEPARATOR.sub(": ", text).strip()
        return "" if Visibility.shows_as_blank(text) else text

    @property
    def name(self) -> str:
        """The cleaned text, cut to the label limit.

        Empty when what the cut leaves does not show.
        """
        cut = self.cleaned[: MenuName.MAX_LENGTH].strip()
        return "" if Visibility.shows_as_blank(cut) else cut
