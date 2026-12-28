"""Back and Forward over the files a person opened."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final, Self, cast

__all__ = ["History"]

_KEPT: Final = 100  # bounds the saved file


@dataclass(frozen=True, slots=True)
class History:
    """The files opened, oldest first, and which one is open."""

    paths: tuple[str, ...] = ()
    at: int = 0

    @property
    def current(self) -> str:
        """Return the open file, empty before the first."""
        return self.paths[self.at] if self.paths else ""

    @property
    def can_back(self) -> bool:
        """Report whether there is an earlier file."""
        return self.at > 0

    @property
    def can_forward(self) -> bool:
        """Report whether there is a later file."""
        return self.at + 1 < len(self.paths)

    def visit(self, path: str) -> Self:
        """Return the history with ``path`` open; what was ahead is dropped."""
        if self.paths and path == self.current:
            return self
        paths = (*self.paths[: self.at + 1], path)[-_KEPT:]
        return replace(self, paths=paths, at=len(paths) - 1)

    def back(self) -> Self:
        """Return the history one file earlier, or unchanged at the start."""
        return replace(self, at=self.at - 1) if self.can_back else self

    def forward(self) -> Self:
        """Return the history one file later, or unchanged at the end."""
        return replace(self, at=self.at + 1) if self.can_forward else self

    @classmethod
    def restored(cls, paths: object, at: object) -> Self:
        """Rebuild a saved history.

        Raises:
            ValueError: the saved values are not a history.
        """
        if not isinstance(paths, list):
            msg = f"history is not a list: {type(paths).__name__}"
            raise ValueError(msg)
        items = cast("list[object]", paths)
        texts = tuple(item for item in items if isinstance(item, str))
        if len(texts) != len(items):
            msg = "history holds something other than paths"
            raise ValueError(msg)
        if not isinstance(at, int) or not 0 <= at < max(1, len(texts)):
            msg = f"history position {at!r} is outside it"
            raise ValueError(msg)
        return cls(texts, at)
