"""ClientGeneration -- the name a client keeps across the thread handoff."""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Self, final

__all__ = ["ClientGeneration", "GenerationMint"]

_ORPHAN_VALUE = -1


@final
@dataclass(frozen=True, slots=True, order=True)
class ClientGeneration:
    """One accepted connection, named by a number the process never reuses.

    A file descriptor is reused by the kernel the moment it is closed, so it
    cannot name a client across a handoff: a reply addressed to a client that
    left could reach a new client that took its descriptor. A generation is
    minted once per accept and never repeats.
    """

    value: int

    @classmethod
    def orphan(cls) -> Self:
        """Return the reserved generation of a scene whose owner left."""
        return cls(_ORPHAN_VALUE)

    @property
    def is_orphan(self) -> bool:
        """Whether this is the reserved generation no connection ever holds."""
        return self.value == _ORPHAN_VALUE

    def __str__(self) -> str:
        return str(self.value)


@final
class GenerationMint:
    """Hands out each generation once, in accept order."""

    _counter: itertools.count[int]
    __slots__ = ("_counter",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._counter = itertools.count(1)
        return self

    def next(self) -> ClientGeneration:
        """Mint the next generation."""
        return ClientGeneration(next(self._counter))
