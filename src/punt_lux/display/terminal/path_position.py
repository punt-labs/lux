"""The line and column written after a path, in the ways tools write them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Self, final

from punt_lux.display.terminal.path_name import PathName

__all__ = ["PathPosition"]

# A line, or a range of them: Files opens at the first.
_AFTER_COLON: Final = re.compile(r"([0-9]+(?::[0-9]+)?)(?:-[0-9]+)?(?=:|$)")
_CONTEXT: Final = re.compile(r"-([0-9]+)-")  # a line of grep -C or rg -C
_ENDING: Final = re.compile(r"\.[A-Za-z][A-Za-z0-9]*\Z")  # as a file name ends
_IN_PARENS: Final = re.compile(r"\(([0-9]+)(?:,([0-9]+))?\)")  # tsc, MSVC
_POSSESSIVE: Final = re.compile(r"['\u2019]s$")
_NAME_REACH: Final = 1024  # no name is longer, so no search goes further


@final
@dataclass(frozen=True, slots=True)
class PathPosition:
    """A name, the line written after it, and how much text the two take up."""

    name: str
    line: str  # "", ":12" or ":12:5", the one form Files reads
    written: int

    @classmethod
    def read(cls, rest: str, tail: str) -> Self:
        """Split ``rest``, the run from where the path starts.

        ``tail`` is what the sentence took off its end.
        """
        if found := cls._in_context(rest) or cls._in_parens(rest, tail):
            return found
        if possessive := _POSSESSIVE.search(rest):
            return cls(rest[: possessive.start()], "", possessive.start())
        name, colon, after = rest.partition(":")
        if colon and (number := _AFTER_COLON.match(after)):
            return cls(name, f":{number[1]}", len(name) + 1 + number.end())
        return cls(name, "", len(name))

    @classmethod
    def _in_context(cls, rest: str) -> Self | None:  # None: not written so
        # A dated or numbered name reads the same way, and sent whole it can open
        # no other file. So a line's text that starts with a digit, or ends like
        # a file name, is taken as more of the name.
        ending = _ENDING.search(rest)
        dot = ending.start() if ending else -1
        for found in _CONTEXT.finditer(rest, 0, _NAME_REACH):
            end = found.end()
            if dot >= end or rest[end : end + 1].isdigit():
                continue
            if PathName(name := rest[: found.start()]).is_known_file():
                return cls(name, f":{found[1]}", end - 1)
        return None

    @classmethod
    def _in_parens(
        cls, rest: str, tail: str
    ) -> Self | None:  # None: not written so, or it may be a call
        found = _IN_PARENS.search(rest, 0, _NAME_REACH)
        if found is None:
            return None
        name, after = rest[: found.start()], rest[found.end() :]
        if (after and after[0] != ":") or not PathName(name).is_known_file():
            return None
        # ``console.log(12)`` is a call; a folder or a diagnostic's colon is not.
        if "/" not in name and not (after + tail).startswith(":"):
            return None
        column = f":{found[2]}" if found[2] else ""
        return cls(name, f":{found[1]}{column}", found.end())
