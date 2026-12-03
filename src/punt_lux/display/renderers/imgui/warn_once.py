"""WarnOnce -- report each distinct problem the first time it is seen."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Hashable

__all__ = ["WarnOnce"]


@final
class WarnOnce:
    """Remember which keys have been seen, so a repeated problem logs once.

    The render path sees the same bad input on every frame; keying the warning on
    what is wrong keeps one line in the log instead of sixty a second. Memory is
    bounded: past ``MAX_KEYS`` the memory is cleared, so a flood of distinct keys
    costs at most a repeated line, never unbounded growth.
    """

    MAX_KEYS: ClassVar[int] = 256

    _seen: set[Hashable]
    __slots__ = ("_seen",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._seen = set()
        return self

    def __len__(self) -> int:
        """Return how many keys are remembered."""
        return len(self._seen)

    def __contains__(self, key: Hashable) -> bool:
        """Return whether ``key`` has already been reported."""
        return key in self._seen

    def first(self, key: Hashable) -> bool:
        """Return whether ``key`` is new, remembering it either way."""
        if key in self._seen:
            return False
        if len(self._seen) >= self.MAX_KEYS:
            self._seen.clear()
        self._seen.add(key)
        return True
