"""Why a file below a root may not be read, in the words shown on screen."""

from __future__ import annotations

from typing import Literal, Self, final

__all__ = ["ReadReason", "ReadRefusalError"]

type ReadReason = Literal[
    "outside",
    "link_out",
    "home",
    "hidden",
    "missing",
    "denied",
    "not_file",
    "not_folder",
    "too_large",
    "unreadable",
]


@final
class ReadRefusalError(Exception):
    """A refused read: ``str()`` is for the screen, ``reason`` is for code."""

    # Both constructor values stay in ``args``, so a copied refusal keeps them.
    def __str__(self) -> str:
        """Return the words to show."""
        return str(self.args[0])

    @property
    def reason(self) -> ReadReason:
        """Return which rule refused, for a caller that words it differently."""
        reason: ReadReason = self.args[1]
        return reason

    @classmethod
    def outside(cls, name: str) -> Self:
        """Refuse a name that leaves the root."""
        return cls(f"Not opened: {name} is outside this repository.", "outside")

    @classmethod
    def link_out(cls, name: str) -> Self:
        """Refuse a symlink that leads out of the root."""
        words = f"Not opened: {name} points outside this repository."
        return cls(words, "link_out")

    @classmethod
    def home(cls) -> Self:
        """Refuse every name under a root that holds the home directory."""
        return cls("Not opened: the folder holds the home directory.", "home")

    @classmethod
    def hidden(cls, name: str) -> Self:
        """Refuse a name with a hidden segment."""
        return cls(f"Not opened: {name} is hidden.", "hidden")

    @classmethod
    def missing(cls, name: str) -> Self:
        """Refuse a name that names nothing."""
        return cls(f"Not opened: {name} does not exist.", "missing")

    @classmethod
    def not_file(cls, name: str) -> Self:
        """Refuse something that has no bytes to read, such as a FIFO."""
        return cls(f"Not opened: {name} is not a file.", "not_file")

    @classmethod
    def not_folder(cls, name: str) -> Self:
        """Refuse a folder link that names something else."""
        return cls(f"Not opened: {name} is not a folder.", "not_folder")

    @classmethod
    def too_large(cls, size: int) -> Self:
        """Refuse a file over the caller's limit, saying how big it is."""
        return cls(f"{size / 1_000_000:.1f} MB: too large to show.", "too_large")

    @classmethod
    def unreadable(cls, why: str) -> Self:
        """Refuse a name the system would not read, for the reason it gave."""
        return cls(f"Not opened: {why}.", "unreadable")

    @classmethod
    def from_os(cls, error: OSError, name: str) -> Self:
        """Word a failed system call on ``name``."""
        if isinstance(error, PermissionError):
            return cls("Not opened: permission denied.", "denied")
        if isinstance(error, FileNotFoundError | NotADirectoryError):
            return cls.missing(name)
        return cls.unreadable((error.strerror or "cannot be read").lower())
