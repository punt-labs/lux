"""Which module or script a Python command line runs."""

from __future__ import annotations

import re
from pathlib import PurePath
from typing import ClassVar, Self, final

__all__ = ["PythonArguments"]


@final
class PythonArguments:
    """What follows ``python`` on a command line, read by Python's own rules."""

    # An option cluster such as ``-Bm``: its first letter that takes a value,
    # and whatever is attached to it.
    _VALUED_LETTER: ClassVar[re.Pattern[str]] = re.compile(
        r"-[^-cmWX]*([cmWX])(.*)", re.DOTALL
    )

    _arguments: tuple[str, ...]
    __slots__ = ("_arguments",)

    def __new__(cls, arguments: tuple[str, ...]) -> Self:
        self = super().__new__(cls)
        self._arguments = arguments
        return self

    @property
    def program(self) -> str:
        """The module, or the script's stem; empty for neither."""
        rest = iter(self._arguments)
        for argument in rest:
            if argument == "--":
                return PurePath(next(rest, "")).stem
            if argument == "-":
                return ""
            if argument == "--check-hash-based-pycs":
                next(rest, "")
            elif valued := self._VALUED_LETTER.fullmatch(argument):
                letter, attached = valued.groups()
                value = attached or next(rest, "")
                if letter in "cm":
                    return value if letter == "m" else ""
            elif not argument.startswith("-"):
                return PurePath(argument).stem
        return ""
