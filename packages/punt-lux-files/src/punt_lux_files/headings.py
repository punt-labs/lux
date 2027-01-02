"""The headings of a markdown text, by line, spelled as the Display spells them."""

from __future__ import annotations

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final, Self, final

from .heading_lines import HeadingLines

__all__ = ["Heading", "MarkdownHeadings"]

# A slug keeps letters, digits, spaces, hyphens, underscores and all but ASCII.
_DROPPED: Final = re.compile(r"[^\w \-\x80-\U0010ffff]")
# What the drawn heading leaves out of its source: link targets, images' marks,
# tags, formulas and the underscores of emphasis. A code span is kept as typed.
_INLINE: Final = re.compile(
    r"(?P<code>`+)(?P<span>.*?)(?P=code)"
    # A label may hold one more link or image, as a badge does.
    r"|!?\[(?!\[)(?P<label>(?:[^\[\]]|\[[^\[\]]*\](?:\([^)]*\))?+)*+)\]"
    r"(?:\([^)]*\)|\[[^\]]*\])"
    r"|<(?P<url>[a-z][a-z0-9+.-]*:[^>\s]*)>"
    r"|</?[A-Za-z][^>]*>"
    # A formula's dollars hug it, and no digit follows the closing one.
    r"|\$(?=[^\s$])[^$]*(?<=\S)\$(?!\d)"
    r"|\\(?P<escaped>[!-/:-@\[-`{-~])"
    # Underscores between two word characters are part of the word.
    r"|(?<!\w)_+|_+(?!\w)"
)


@dataclass(frozen=True, slots=True)
class Heading:
    """One heading: the line it starts on and the slug a link names it by."""

    line: int
    slug: str


@final
class MarkdownHeadings:
    """Every heading of one text, in order."""

    _found: tuple[Heading, ...]
    __slots__ = ("_found",)

    def __new__(cls, found: tuple[Heading, ...]) -> Self:
        """Keep ``found``, which is in line order."""
        self = super().__new__(cls)
        self._found = found
        return self

    def __iter__(self) -> Iterator[Heading]:
        return iter(self._found)

    @classmethod
    def of(cls, content: str) -> Self:
        """Read the headings of ``content``."""
        taken: dict[str, int] = {}
        return cls(
            tuple(
                Heading(title.line, cls._unique(cls._slug(title.words), taken))
                for title in HeadingLines(content)
            )
        )

    # None: a text need not have a heading above a line.
    def at_or_above(self, line: int) -> Heading | None:
        """Return the nearest heading not below ``line``; None: there is none."""
        above = (h for h in reversed(self._found) if h.line <= line and h.slug)
        return next(above, None)

    @classmethod
    def _slug(cls, words: str) -> str:
        """Return the slug of a heading's source words."""
        plain = html.unescape(_INLINE.sub(cls._drawn, words)).strip()
        return _DROPPED.sub("", plain.lower()).replace(" ", "-")

    @classmethod
    def _drawn(cls, found: re.Match[str]) -> str:
        """Return what the page draws of one piece of inline markup."""
        if label := found["label"]:
            return _INLINE.sub(cls._drawn, label)
        return found["span"] or found["url"] or found["escaped"] or ""

    @staticmethod
    def _unique(slug: str, taken: dict[str, int]) -> str:
        """Return ``slug``, numbered ``-1``, ``-2`` when another heading has it."""
        unique = slug
        while unique in taken:
            taken[slug] += 1
            unique = f"{slug}-{taken[slug]}"
        taken[unique] = 0
        return unique
