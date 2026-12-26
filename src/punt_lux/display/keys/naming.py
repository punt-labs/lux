"""Naming -- what says a name is being typed."""

from __future__ import annotations

from typing import Protocol

__all__ = ["NameEntry", "Naming"]


class Naming(Protocol):
    """What says whether a name is being typed."""

    @property
    def is_naming(self) -> bool:
        """Return whether a name field is open."""
        ...


class NameEntry(Naming, Protocol):
    """A name field that can be given up."""

    def cancel_name(self) -> None:
        """Close the field, keeping the name as it was."""
        ...
