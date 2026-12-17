"""LogLine — one levelled line of a ``log`` element."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal, Self, cast, get_args

from punt_lux.wire.model.patch_value_error import PatchValueError

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["LogLevel", "LogLine"]

type LogLevel = Literal["debug", "info", "warning", "error"]

_ROW_BREAK = re.compile(r"\r\n|\n|\r")


@dataclass(frozen=True, slots=True)
class LogLine:
    """A line of log text and its severity.

    ``level`` orders ``debug < info < warning < error``; the Display colours a
    line by it and its minimum-level filter compares ``rank``.
    """

    LEVELS: ClassVar[tuple[LogLevel, ...]] = get_args(LogLevel.__value__)

    text: str
    level: LogLevel = "info"

    @property
    def rank(self) -> int:
        """Return the severity as an ordinal, ``debug`` lowest."""
        return self.LEVELS.index(self.level)

    @classmethod
    def from_wire(cls, raw: object, where: str) -> Self:
        """Decode a wire line: a bare string is an ``info`` line.

        Raises:
            PatchValueError: ``raw`` is neither a string nor a mapping with a string
                ``text`` and a known ``level``, or it has another key; the message
                names ``where``.
        """
        if isinstance(raw, str):
            return cls(text=raw)
        if not isinstance(raw, dict):
            msg = f"{where} must be a string or an object, got {raw!r}"
            raise PatchValueError(msg)
        entry = cast("Mapping[str, object]", raw)
        cls._refuse_other_keys(entry, where)
        return cls(text=cls._text_of(entry, where), level=cls._level_of(entry, where))

    @staticmethod
    def _refuse_other_keys(entry: Mapping[str, object], where: str) -> None:
        """Raise for a key a line does not take, so a typo is not dropped silently."""
        for key in entry:
            if key not in ("text", "level"):
                msg = (
                    f"{where} has unknown key {key!r}; "
                    "a line takes only 'text' and 'level'"
                )
                raise PatchValueError(msg)

    @staticmethod
    def _text_of(entry: Mapping[str, object], where: str) -> str:
        """Return the entry's ``text``, which must be a string."""
        text = entry.get("text")
        if not isinstance(text, str):
            msg = f"{where} needs a string 'text', got {text!r}"
            raise PatchValueError(msg)
        return text

    @classmethod
    def _level_of(cls, entry: Mapping[str, object], where: str) -> LogLevel:
        """Return the entry's ``level`` (``info`` when absent), which must be known."""
        level = entry.get("level", "info")
        for known in cls.LEVELS:
            if level == known:
                return known
        msg = f"{where} 'level' must be one of {list(cls.LEVELS)}, got {level!r}"
        raise PatchValueError(msg)

    def rows(self) -> tuple[LogLine, ...]:
        """Return one line per line of text, each keeping this level.

        The Display paints a line as one row and clips by row count, so a text with
        a line break must already be several lines when it is stored. Only a line
        feed, a carriage return and line feed pair, and a bare carriage return break
        a row (a bare carriage return rewrites the line in a terminal; breaking
        there keeps both halves); every other character stays. A final break adds
        no empty row.
        """
        parts = _ROW_BREAK.split(self.text)
        if len(parts) > 1 and not parts[-1]:
            parts.pop()
        if len(parts) == 1 and parts[0] == self.text:
            return (self,)
        return tuple(LogLine(text=part, level=self.level) for part in parts)

    def to_dict(self) -> dict[str, str]:
        """Return the JSON-compatible wire form."""
        return {"level": self.level, "text": self.text}
