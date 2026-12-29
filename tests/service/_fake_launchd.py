"""A launchd test double that remembers one job and every command it was given."""

from __future__ import annotations

import plistlib
import subprocess
from contextlib import ExitStack
from pathlib import Path
from typing import Self, final
from unittest.mock import patch

__all__ = ["FakeLaunchd"]


@final
class FakeLaunchd:
    """Answer ``launchctl`` for one job; refuse any other program."""

    __slots__ = ("_events", "_loaded", "_starts", "_watched")
    _events: list[tuple[str, tuple[bool, ...]]]
    _loaded: bool
    _starts: int
    _watched: tuple[Path, ...]

    def __new__(cls, *watched: Path, loaded: bool = False) -> Self:
        """Note, at each command, which of the ``watched`` paths exist."""
        self = super().__new__(cls)
        self._events = []
        self._loaded = loaded
        self._starts = 0
        self._watched = watched
        return self

    @property
    def verbs(self) -> list[str]:
        """The commands that changed something, in order."""
        return [verb for verb, _ in self._events if verb not in {"list", "print"}]

    @property
    def starts(self) -> int:
        return self._starts

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def existed_at(self, verb: str) -> tuple[bool, ...]:
        """Which watched paths existed when ``verb`` first ran."""
        return next(paths for seen, paths in self._events if seen == verb)

    def patched(self, home: Path) -> ExitStack:
        """Put this launchd, macOS and ``home`` in place of the real ones."""
        with ExitStack() as stack:
            stack.enter_context(patch("pathlib.Path.home", return_value=home))
            stack.enter_context(
                patch("punt_service.detect_platform", return_value="macos")
            )
            stack.enter_context(patch("subprocess.run", side_effect=self._run))
            return stack.pop_all()

    def _run(self, args: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        assert args[0] == "launchctl", args
        verb = args[1]
        self._events.append((verb, tuple(p.exists() for p in self._watched)))
        code = 0
        if verb == "bootstrap":
            plistlib.loads(Path(args[-1]).read_bytes())
            code = 5 if self._loaded else 0
            self._loaded = True
            self._starts += code == 0
        elif not self._loaded:
            code = 113
        elif verb == "bootout":
            self._loaded = False
        elif verb == "kickstart":
            self._starts += 1
        return subprocess.CompletedProcess(args, code, "", "")
