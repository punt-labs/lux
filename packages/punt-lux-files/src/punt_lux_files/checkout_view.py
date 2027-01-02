"""What is remembered about browsing one checkout."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Final, Literal, Self, cast

from .history import History

__all__ = ["CheckoutView"]

_NAMED_KEPT: Final = 100  # bounds the saved file


@dataclass(frozen=True, slots=True)
class CheckoutView:
    """The history, the open folders, and how the person left the frame.

    ``unseen`` is a checkout nothing is saved for, which is not a closed one.
    """

    history: History = field(default_factory=History)
    open_folders: frozenset[str] = frozenset()
    frame: Literal["unseen", "open", "closed"] = "unseen"
    is_opened: bool = False  # someone opened it by path, so its menu entry stays
    named: tuple[str, ...] = ()  # files opened by name, shown even when unlisted

    @property
    def is_open(self) -> bool:
        """Report whether the person left the frame open."""
        return self.frame == "open"

    def naming(self, path: str) -> Self:
        """Return this view with ``path`` among the files opened by name."""
        if path in self.named:
            return self
        return replace(self, named=(*self.named, path)[-_NAMED_KEPT:])

    def to_json(self) -> dict[str, object]:
        """Return the saved form."""
        saved: dict[str, object] = {
            "history": list(self.history.paths),
            "at": self.history.at,
            "folders": sorted(self.open_folders),
            "open": self.is_open,
        }
        if self.is_opened:
            saved["opened"] = True
        if self.named:
            saved["named"] = list(self.named)
        return saved

    @classmethod
    def from_json(cls, raw: object) -> Self:
        """Rebuild a saved view.

        Raises:
            ValueError: ``raw`` is not a saved view.
        """
        if not isinstance(raw, dict):
            msg = "a saved checkout is not an object"
            raise ValueError(msg)
        entry = cast("dict[str, object]", raw)
        folders, is_open = entry.get("folders"), entry.get("open")
        if not isinstance(folders, list) or not isinstance(is_open, bool):
            msg = "a saved checkout lacks its folders or its open state"
            raise ValueError(msg)
        items = cast("list[object]", folders)
        names = frozenset(item for item in items if isinstance(item, str))
        if len(names) != len(set(map(repr, items))):
            msg = "the open folders are not all paths"
            raise ValueError(msg)
        history = History.restored(entry.get("history"), entry.get("at"))
        marks = cls._opened_from(entry)
        return cls(history, names, "open" if is_open else "closed", *marks)

    @staticmethod
    def _opened_from(entry: dict[str, object]) -> tuple[bool, tuple[str, ...]]:
        """Return the opened mark and named files, which an older file lacks."""
        is_opened, named = entry.get("opened", False), entry.get("named", [])
        if not isinstance(is_opened, bool) or not isinstance(named, list):
            msg = "a saved checkout has a bad opened mark or named files"
            raise ValueError(msg)
        files = tuple(n for n in cast("list[object]", named) if isinstance(n, str))
        return is_opened, files
