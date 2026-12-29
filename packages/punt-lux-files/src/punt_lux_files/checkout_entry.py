"""A checkout as the menu lists it."""

from __future__ import annotations

import os
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from punt_lux.kernel.checkout import Checkout

from .screen_text import ScreenText

__all__ = ["CheckoutEntry"]


@dataclass(frozen=True, slots=True)
class CheckoutEntry:
    """One checkout and its label: a worktree is named after its repository."""

    root: Path
    label: str

    @classmethod
    def naming(cls, checkouts: Iterable[Checkout]) -> tuple[Self, ...]:
        """Label each checkout so no two entries read the same."""
        named = [(found.root, cls._name(found)) for found in checkouts]
        count = Counter(name for _, name in named)
        return tuple(
            cls(root, name if count[name] == 1 else cls._placed(root))
            for root, name in named
        )

    @staticmethod
    def _placed(root: Path) -> str:
        """Name a folder with the one that holds it."""
        return str(ScreenText(f"{root.parent.name}/{root.name}"))

    @staticmethod
    def _name(checkout: Checkout) -> str:
        own = str(ScreenText(checkout.root.name))
        try:
            if not checkout.is_linked_worktree:
                return own
            pointer = os.fsdecode((checkout.root / ".git").read_bytes())
        except OSError:
            return own
        # The pointer names <repository>/.git/worktrees/<name>, after "gitdir: ".
        gitdir = checkout.root / pointer.removesuffix("\n").removeprefix("gitdir: ")
        repository = str(ScreenText(gitdir.resolve().parents[2].name))
        return f"{repository} · {own}"
