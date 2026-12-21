"""The files markdown may read on the Display host: one directory, nothing outside."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar, Self, final

__all__ = ["MarkdownFiles"]


@final
class MarkdownFiles:
    """Read text and images from below a root the agent's element named.

    A path that leaves the root (``..``, an absolute path, a symlink out) is
    refused, as is a file over the size cap. Nothing here logs: the reads run on
    the render path, once per frame.
    """

    _root: Path
    __slots__ = ("_root",)

    IMAGE_SUFFIXES: ClassVar[frozenset[str]] = frozenset(
        {".png", ".jpg", ".jpeg", ".gif", ".bmp"}
    )
    TEXT_SUFFIXES: ClassVar[frozenset[str]] = frozenset({".md", ".markdown", ".txt"})
    MAX_BYTES: ClassVar[int] = 2_000_000

    def __new__(cls, root: str) -> Self:
        self = super().__new__(cls)
        self._root = Path(root).resolve()
        return self

    @property
    def root(self) -> Path:
        """Return the resolved directory every read stays inside."""
        return self._root

    def image(self, name: str) -> Path | None:
        """Return the file an image name refers to, or None when it may not be read."""
        return self._inside(self._root / name, self.IMAGE_SUFFIXES)

    def text(self, path: str) -> str | None:
        """Return the text of ``path`` (an embed target), or None when unreadable."""
        found = self._inside(Path(path), self.TEXT_SUFFIXES)
        if found is None:
            return None
        return found.read_text(encoding="utf-8", errors="replace")

    def _inside(self, candidate: Path, suffixes: frozenset[str]) -> Path | None:
        """Return ``candidate`` resolved, only if it is a small file below the root."""
        resolved = candidate.resolve()
        if not resolved.is_relative_to(self._root):
            return None
        if resolved.suffix.lower() not in suffixes or not resolved.is_file():
            return None
        return resolved if resolved.stat().st_size <= self.MAX_BYTES else None
