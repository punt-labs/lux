"""Carry a single menu action through asynchronous work without changing identity."""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Generator


@final
class WindowLaunch:
    """A private handle issued by the Hub to the receiving listener."""

    _keys: deque[str]
    __slots__ = ("_keys",)

    def __new__(cls, key: str = "") -> Self:
        self = super().__new__(cls)
        self._keys = deque([key] if key else [])
        return self

    @staticmethod
    def current() -> WindowLaunch:
        """Capture the current callback for work performed by another task."""
        return _CURRENT.get()

    @contextmanager
    def serving(self) -> Generator[None]:
        """Keep the handle local to this callback, including across awaits."""
        token = _CURRENT.set(self)
        try:
            yield
        finally:
            _CURRENT.reset(token)

    def headers(self, identity: dict[str, str]) -> dict[str, str]:
        """Claim the handle once, even across copies of the callback context."""
        try:
            key = self._keys.popleft()
        except IndexError:
            return identity
        return {**identity, "X-Lux-Launch": key}

    def __bool__(self) -> bool:
        return bool(self._keys)


_EMPTY = WindowLaunch()
_CURRENT = ContextVar("window_launch", default=_EMPTY)
