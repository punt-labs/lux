"""Adapt pytest commands and verbose progress lines to the results applet."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux_test.pytest_command import PytestCommand
from punt_lux_test.results import TestRecord

if TYPE_CHECKING:
    from punt_lux_test.results import TestStatus


@final
class PytestHarness:
    """Read pytest progress and collection errors without reading tracebacks."""

    _outcomes: ClassVar[dict[str, TestStatus]] = {
        "PASSED": "passed",
        "FAILED": "failed",
        "ERROR": "error",
        "SKIPPED": "skipped",
        "XFAIL": "skipped",
        "XPASS": "passed",
    }
    _progress = re.compile(
        r"^(?P<node>.+?::.+) (?P<status>PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)"
        r"(?: (?P<detail>.*?))?(?:\s*\[\s*\d+%\])?$"
    )
    _summary = re.compile(
        r"^(?P<status>FAILED|ERROR) (?P<node>.+?)(?: - (?P<detail>.*))?$"
    )
    __slots__ = ("_command",)
    _command: PytestCommand

    def __new__(cls, args: tuple[str, ...]) -> Self:
        """Remember the arguments passed to pytest."""
        self = super().__new__(cls)
        self._command = PytestCommand(args)
        return self

    @property
    def name(self) -> str:
        """Return the harness label used in diagnostics."""
        return "pytest"

    def command_for(self, node_ids: tuple[str, ...]) -> tuple[str, ...]:
        """Return the pytest command for the selected nodes or the full run."""
        return self._command.argv(node_ids)

    def parse_line(self, line: str) -> TestRecord | None:
        """Read an outcome from a progress or summary line, if present."""
        text = line.strip()
        match = self._progress.fullmatch(text) or self._summary.fullmatch(text)
        if match is None:
            return None
        node = match["node"]
        if "::" not in node and not node.endswith(".py"):
            return None
        return TestRecord(node, self._outcomes[match["status"]], match["detail"] or "")
