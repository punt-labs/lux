"""What is remembered about browsing one checkout."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Self, cast

from .history import History

__all__ = ["CheckoutView"]


@dataclass(frozen=True, slots=True)
class CheckoutView:
    """The history, the open folders, and how the person left the frame.

    ``unseen`` is a checkout nothing is saved for, which is not a closed one.
    """

    history: History = field(default_factory=History)
    open_folders: frozenset[str] = frozenset()
    frame: Literal["unseen", "open", "closed"] = "unseen"

    @property
    def is_open(self) -> bool:
        """Report whether the person left the frame open."""
        return self.frame == "open"

    def to_json(self) -> dict[str, object]:
        """Return the saved form."""
        return {
            "history": list(self.history.paths),
            "at": self.history.at,
            "folders": sorted(self.open_folders),
            "open": self.is_open,
        }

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
        return cls(history, names, "open" if is_open else "closed")
