"""Contract between a test harness and the shared results applet."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from punt_lux_test.results import TestRecord


@runtime_checkable
class TestHarness(Protocol):
    """Describe how to run tests and interpret their output."""

    @property
    def name(self) -> str:
        """Return the harness label used in diagnostics."""
        ...

    def command_for(self, node_ids: tuple[str, ...]) -> tuple[str, ...]:
        """Return the command for the given test IDs, or the full run if empty."""
        ...

    def parse_line(self, line: str) -> TestRecord | None:
        """Return the outcome on this line, if there is one."""
        ...
