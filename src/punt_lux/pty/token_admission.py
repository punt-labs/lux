"""How a launch reports to the retry-token memory as it proceeds."""

from __future__ import annotations

from typing import Protocol


class Admission(Protocol):
    """One launch's claim on the memory, driven by the launch as it proceeds."""

    def forked(self, pid: int) -> None:
        """Record that the process now exists."""

    def bind(self, identity: dict[str, object]) -> None:
        """Record the session the process became."""

    def rollback(self) -> None:
        """Undo the admission: the fork failed and no process exists."""


class NoAdmission:
    """The admission of a request without a token, which is not remembered."""

    def forked(self, pid: int) -> None:
        """Remember nothing."""

    def bind(self, identity: dict[str, object]) -> None:
        """Remember nothing."""

    def rollback(self) -> None:
        """Remember nothing."""
