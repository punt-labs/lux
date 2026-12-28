"""What resolving a markdown text's embeds would expand to, judged before it is done."""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import islice
from typing import ClassVar, Self, final

__all__ = ["EmbedLimit"]

_Read = Callable[[str], str | None]  # None is the resolver's "no such file"
_Resolve = Callable[[str, _Read, str, str], str]

# Stands for "![[" while the resolver cuts a section out of a file, so it
# returns the section with its own embeds still unexpanded.
_HELD = "![\x01["


@dataclass(frozen=True, slots=True)
class _Embed:
    """A file, or a named part of it, that a line embeds."""

    path: str
    fragment: str

    @classmethod
    def written(cls, target: str, current_file: str) -> Self:
        """Return what ``target``, as written in ``current_file``, embeds."""
        path, _, fragment = target.partition("#")
        if not path:
            return cls(current_file, fragment)
        folder = posixpath.dirname(current_file)
        return cls(posixpath.normpath(posixpath.join(folder, path)), fragment)

    @classmethod
    def on_lines(cls, text: str, opening: str, current_file: str) -> Iterator[Self]:
        """Yield what the lines of ``text`` embed: an embed stands alone on a line."""
        for line in text.split("\n"):
            bare = line.strip()
            if bare.startswith(opening) and bare.endswith("]]"):
                yield cls.written(bare[len(opening) : -2], current_file)


@dataclass(frozen=True, slots=True)
class _Embedded:
    """What one embed brings in: how much text, and what that text embeds."""

    length: int
    inside: tuple[_Embed, ...]


@final
class EmbedLimit:
    """Bound the expansions, and the text, one markdown block may embed.

    The resolver expands an embed again every time it meets it, so a few small
    files can ask for millions of expansions. This walks the same embeds first,
    cutting a cycle as the resolver does, and gives up past either limit, so
    the walk itself is bounded. Each file is read, and each section cut, once.
    """

    MOST: ClassVar[int] = 256

    _read: _Read
    _resolve: _Resolve
    _root: str
    _texts: dict[str, str]
    _most_text: int
    _found: dict[_Embed, _Embedded]
    __slots__ = ("_found", "_most_text", "_read", "_resolve", "_root", "_texts")

    def __new__(
        cls, read: _Read, resolve: _Resolve, root: str, *, most_text: int
    ) -> Self:
        self = super().__new__(cls)
        self._read = read
        self._resolve = resolve
        self._root = root
        self._most_text = most_text
        self._texts = {}
        self._found = {}
        return self

    def is_exceeded_by(self, text: str, current_file: str) -> bool:
        """Report whether ``text``, found in ``current_file``, embeds too much."""
        expansions = length = 0
        walking: set[_Embed] = set()
        # The document itself is the bottom entry, which no embed can match.
        stack = [(_Embed("", ""), _Embed.on_lines(text, "![[", current_file))]
        while stack:
            holder, pending = stack[-1]
            embed = next(pending, None)
            if embed is None:
                stack.pop()
                walking.discard(holder)
                continue
            expansions += 1
            if expansions > self.MOST:
                return True
            if embed not in walking:  # a cycle brings in nothing
                found = self._embedded(embed)
                length += found.length
                if length > self._most_text:
                    return True
                walking.add(embed)
                stack.append((embed, iter(found.inside)))
        return False

    def _embedded(self, embed: _Embed) -> _Embedded:
        if embed not in self._found:
            if embed.fragment:
                target = f"![[{embed.path}#{embed.fragment}]]"
                body = self._resolve(target, self._held, embed.path, self._root)
                inside = _Embed.on_lines(body, _HELD, embed.path)
            else:
                body = self._text(embed.path)
                inside = _Embed.on_lines(body, "![[", embed.path)
            # One past the limit already says "too many".
            kept = tuple(islice(inside, self.MOST + 1))
            self._found[embed] = _Embedded(len(body), kept)
        return self._found[embed]

    def _held(self, path: str) -> str:
        return self._text(path).replace("![[", _HELD)

    def _text(self, path: str) -> str:
        """Return the text of ``path``, empty when it may not be read."""
        if path not in self._texts:
            self._texts[path] = self._read(path) or ""
        return self._texts[path]
