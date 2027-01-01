"""The folder the program running in a terminal is in, as the daemon answers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, Self

from punt_lux.wire.stream.control_fields import ControlError, ControlFields

__all__ = ["FolderProblem", "FolderReply"]

# Why there is no folder; empty when there is one.
type FolderProblem = Literal["", "tmux", "deleted", "unreadable", "ended"]


@dataclass(frozen=True, slots=True)
class FolderReply:
    """A full folder, or the reason there is none."""

    folder: str = ""
    problem: FolderProblem = ""

    def __post_init__(self) -> None:
        if self.problem == "" and not self.folder.startswith("/"):
            msg = "a folder is a full path"
            raise ControlError(msg)

    def to_result(self) -> dict[str, object]:
        """Return the reply's payload."""
        return {"folder": self.folder, "problem": self.problem}

    @classmethod
    def from_result(cls, raw: Mapping[str, object]) -> Self:
        """Read a reply payload.

        Raises:
            ControlError: The payload is not a folder or a known problem.
        """
        fields = ControlFields(raw)
        fields.exact("folder", frozenset({"folder", "problem"}))
        problem = fields.text("problem", 16)
        folder = fields.text("folder")
        match problem:
            case "" | "tmux" | "deleted" | "unreadable" | "ended":
                return cls(folder, problem)
            case _:
                msg = "unknown folder problem"
                raise ControlError(msg)
