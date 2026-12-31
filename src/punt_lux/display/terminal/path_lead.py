"""What a program writes in front of a path within one run of text."""

from __future__ import annotations

import re
from typing import Final, Self, final

from punt_lux.display.terminal.sentence_end import SentenceEnd

__all__ = ["PathLead"]

_MARKS: Final = "\"'\u2018\u201c*"  # an opening quote, or Markdown emphasis
_CLOSERS: Final = {")": "(", "]": "[", "}": "{"}
_BRACKET: Final = re.compile(r"[()\[\]{}]")
_LABEL: Final = re.compile(r"[^\[\]()/]*\]\(")  # the end of a Markdown link's label
_CALL: Final = re.compile(r"[A-Za-z_]\w*\(")  # a tool's name before its argument
# Nothing writes more than a handful of things before a path, and the bound
# keeps a screenful of brackets from being walked one at a time.
_STEPS: Final = 32


@final
class PathLead:
    """The head of a run that is not part of its path."""

    _run: str
    _closes: dict[int, int]  # where each opening bracket in the run is closed
    __slots__ = ("_closes", "_run")

    def __new__(cls, run: str) -> Self:
        self = super().__new__(cls)
        self._run = run
        self._closes = cls._pairs(run)
        return self

    @property
    def length(self) -> int:
        """Return how many characters stand before the path.

        A run with too much before it holds no path: the length is the run's.
        """
        at = 0
        for _ in range(_STEPS):
            past = self._past(at)
            if past == at:
                return at
            at = past
        return len(self._run)

    @staticmethod
    def _pairs(run: str) -> dict[int, int]:
        """Return each closed bracket's closer by its opener, in one pass."""
        open_at: dict[str, list[int]] = {opener: [] for opener in _CLOSERS.values()}
        pairs: dict[int, int] = {}
        for found in _BRACKET.finditer(run):
            char, at = found[0], found.start()
            if char in open_at:
                open_at[char].append(at)
            elif openers := open_at[_CLOSERS[char]]:
                pairs[openers.pop()] = at
        return pairs

    def _past(self, at: int) -> int:
        """Return where the run goes on after what is not the path at ``at``."""
        head = self._run[at : at + 1]
        if head and head in _MARKS:
            return at + 1
        if head in _CLOSERS.values():
            return at if self._names_a_folder(at) else at + 1
        if label := _LABEL.match(self._run, at):
            return label.end()
        if call := _CALL.match(self._run, at):
            return call.end() if self._is_argument(call.end()) else at
        # An option is written before its value.
        colon = self._run.find(":", at)
        equals = self._run.rfind("=", at, colon if colon >= 0 else len(self._run))
        return equals + 1 if equals >= 0 else at

    def _names_a_folder(self, at: int) -> bool:
        """Return whether the bracket at ``at`` is a folder's name, as ``[id]/``."""
        close = self._closes.get(at, -1)
        return close > at and self._run[close + 1 : close + 2] == "/"

    def _is_argument(self, argument: int) -> bool:
        """Return whether ``Name(`` is a call, not part of ``report(1).pdf``."""
        close = self._closes.get(argument - 1, -1)
        return close < 0 or SentenceEnd.is_only_sentence(self._run, close + 1)
