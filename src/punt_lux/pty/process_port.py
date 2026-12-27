"""The session parser depends on process IO, not a concrete PTY implementation."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux.pty.foreground_program import ForegroundProgram


@runtime_checkable
class ProcessPort(Protocol):
    """A held process; closing a viewer must never close this object."""

    @property
    def alive(self) -> bool: ...

    @property
    def pid(self) -> int: ...

    @property
    def exit_code(self) -> int | None: ...

    @property
    def never_started(self) -> bool: ...

    def wake_descriptors(self) -> tuple[int, ...]:
        """Descriptors whose readability means ``pump`` has output to read."""
        ...

    def pump(self) -> bytes: ...

    @property
    def inherited_descriptors(self) -> tuple[int, ...]:
        """What a hand-over to new daemon code must leave open."""
        ...

    def record(self) -> dict[str, object]:
        """Return the process for a hand-over."""
        ...

    def foreground(self) -> ForegroundProgram: ...

    def write(self, data: bytes) -> None: ...

    def resize(self, cols: int, rows: int) -> None: ...

    def close(self, *, until: float | None = None) -> bool: ...
