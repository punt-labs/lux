"""What a program named mcp-proxy says it is."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Self

from punt_lux.installation.program import Program

__all__ = ["ProxyVersion"]


@dataclass(frozen=True, slots=True)
class ProxyVersion:
    """The answer to ``mcp-proxy version``.

    Punt Labs' mcp-proxy has the subcommand. Another program of the same name
    need not, which is what tells the two apart.
    """

    said: str
    number: ClassVar[str] = "0.7.0"

    @classmethod
    def of(cls, program: Path, seconds: float) -> Self:
        """Ask *program*, waiting *seconds*; a failed command has said nothing.

        Raises:
            OSError: The program could not be run.
            subprocess.TimeoutExpired: It did not answer in time.
            ValueError: Its answer is not text.
        """
        result = Program(str(program)).run(("version",), seconds, {})
        return cls("" if result.returncode else result.stdout.strip())

    @property
    def release(self) -> str:
        """Return the release number answered, empty when it is not ours."""
        found = re.fullmatch(r"mcp-proxy v?(\d+\.\d+\.\d+|dev)", self.said)
        return found.group(1) if found else ""

    @property
    def usable(self) -> bool:
        """Return whether this is a development build or a new enough release."""
        if self.release in ("", "dev"):
            return self.release == "dev"
        oldest = tuple(map(int, self.number.split(".")))
        return tuple(map(int, self.release.split("."))) >= oldest
