"""ProjectBase: a project's machine, its listed base and every base sent for it."""

from __future__ import annotations

from typing import Self, final

__all__ = ["ProjectBase"]


@final
class ProjectBase:
    """A project's machine, the base it is listed under, and every base sent for it."""

    _host: str
    _base: str
    _sent: set[str]
    __slots__ = ("_base", "_host", "_sent")

    def __new__(cls, host: str, base: str) -> Self:
        self = super().__new__(cls)
        self._host = host
        self._base = base
        self._sent = set()
        return self

    @property
    def host(self) -> str:
        """Return the machine the project is on."""
        return self._host

    @property
    def base(self) -> str:
        """Return the base the oldest Hub that sent the project gave it."""
        return self._base

    def sent(self, base: str) -> None:
        """Note that a Hub sent *base* for this project."""
        self._sent.add(base)

    def is_sent(self, base: str) -> bool:
        """Say whether any Hub still sends *base* for this project."""
        return base in self._sent
