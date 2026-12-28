"""How many embeds resolving a markdown text would expand, counted before it is done."""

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


@final
class EmbedLimit:
    """Bound the expansions one markdown block may cause.

    The resolver expands an embed again every time it meets it, so a few small
    files can ask for millions of expansions. This walks the same embeds first,
    cutting a cycle as the resolver does, and gives up past the limit, so the
    walk itself is bounded. Each file is read, and each section cut, once.
    """

    MOST: ClassVar[int] = 256

    _read: _Read
    _resolve: _Resolve
    _root: str
    _texts: dict[str, str]
    _inside: dict[_Embed, tuple[_Embed, ...]]
    __slots__ = ("_inside", "_read", "_resolve", "_root", "_texts")

    def __new__(cls, read: _Read, resolve: _Resolve, root: str) -> Self:
        self = super().__new__(cls)
        self._read = read
        self._resolve = resolve
        self._root = root
        self._texts = {}
        self._inside = {}
        return self

    def is_exceeded_by(self, text: str, current_file: str) -> bool:
        """Report whether ``text``, found in ``current_file``, expands too often."""
        expansions = 0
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
            if embed not in walking:
                walking.add(embed)
                stack.append((embed, iter(self._embedded_by(embed))))
        return False

    def _embedded_by(self, embed: _Embed) -> tuple[_Embed, ...]:
        if embed not in self._inside:
            if embed.fragment:
                target = f"![[{embed.path}#{embed.fragment}]]"
                body = self._resolve(target, self._held, embed.path, self._root)
                found = _Embed.on_lines(body, _HELD, embed.path)
            else:
                found = _Embed.on_lines(self._text(embed.path), "![[", embed.path)
            # One past the limit already says "too many".
            self._inside[embed] = tuple(islice(found, self.MOST + 1))
        return self._inside[embed]

    def _held(self, path: str) -> str:
        return self._text(path).replace("![[", _HELD)

    def _text(self, path: str) -> str:
        """Return the text of ``path``, empty when it may not be read."""
        if path not in self._texts:
            self._texts[path] = self._read(path) or ""
        return self._texts[path]
