"""Where a link written inside a sentence stops."""

from __future__ import annotations

import re
from collections import Counter
from typing import Final, final

__all__ = ["SentenceEnd"]

_PUNCTUATION: Final = ".,;:!?'*\u2019\u2026\u3002"
_OPENERS: Final = {")": "(", "]": "[", "}": "{"}
# Punctuation, then either the text's end or a bracket the text did not open.
_NOTHING_LEFT: Final = re.compile(rf"[{re.escape(_PUNCTUATION)}]*(?:[)\]}}]|\Z)")


@final
class SentenceEnd:
    """Tell what the sentence around a link owns at its end."""

    __slots__ = ()

    @staticmethod
    def is_only_sentence(text: str, start: int) -> bool:
        """Return whether ``cut`` would leave nothing of ``text[start:]``."""
        return _NOTHING_LEFT.match(text, start) is not None

    @staticmethod
    def cut(text: str) -> str:
        """Return ``text`` without what the sentence owns.

        It ends at the first closing bracket it did not open, and any punctuation
        left at its end belongs to the sentence too.
        """
        opened: Counter[str] = Counter()
        for end, char in enumerate(text):
            if char in _OPENERS.values():
                opened[char] += 1
            elif opener := _OPENERS.get(char):
                if not opened[opener]:
                    return text[:end].rstrip(_PUNCTUATION)
                opened[opener] -= 1
        return text.rstrip(_PUNCTUATION)
