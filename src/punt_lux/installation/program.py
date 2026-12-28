"""Run another program the way the installer must: bounded and unattended."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Program"]


@dataclass(frozen=True, slots=True)
class Program:
    """One executable, run from HOME so no project configuration applies."""

    path: str

    def run(
        self, args: Sequence[str], seconds: float, env: Mapping[str, str]
    ) -> subprocess.CompletedProcess[str]:
        """Run with no input, *env* added, and give up after *seconds*."""
        return subprocess.run(  # noqa: S603
            [self.path, *args],
            cwd=Path.home(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=seconds,
            check=False,
            env={**os.environ, **env},
        )
