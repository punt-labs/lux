"""The mcp-proxy this machine has, judged without changing anything.

``lux install`` and ``lux doctor`` both read it, so they say the same thing.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Self, final

from punt_lux.installation.proxy_version import ProxyVersion
from punt_lux.installation.wake_off import WakeOffError

__all__ = ["ProxyState"]


@final
class ProxyState:
    """Where mcp-proxy is, and what stops a click from using it."""

    _path: Path
    _complaint: str
    _absent: bool
    __slots__ = ("_absent", "_complaint", "_path")

    def __new__(cls, path: Path, complaint: str, *, absent: bool = False) -> Self:
        """Record one judgement; an empty *complaint* means it is usable."""
        self = super().__new__(cls)
        self._path = path
        self._complaint = complaint
        self._absent = absent
        return self

    @property
    def path(self) -> Path:
        """Return the program judged, or where one would be downloaded."""
        return self._path

    @property
    def complaint(self) -> str:
        """Return the line to show a user, empty when mcp-proxy is usable."""
        return self._complaint

    @property
    def absent(self) -> bool:
        """Return whether there is nothing there, so installing can help."""
        return self._absent

    @classmethod
    def target(cls) -> Path:
        """Return where the download is published."""
        return Path.home() / ".local/bin/mcp-proxy"

    @classmethod
    def read(cls, seconds: float = 5) -> Self:
        """Judge the program on PATH, else the one where the download goes.

        *seconds* bounds the version check; a program just installed needs
        longer for its first run.
        """
        if found := shutil.which("mcp-proxy"):
            return cls._judged(Path(found), seconds, "take it off PATH")
        return cls._off_path(cls.target(), seconds)

    @classmethod
    def _off_path(cls, target: Path, seconds: float) -> Self:
        if not os.path.lexists(target):
            why = "mcp-proxy is not installed"
            line = WakeOffError(why, "Run `lux install` to add it.")
            return cls(target, str(line), absent=True)
        aside = "Move it aside, then run `lux install`."
        if not os.access(target, os.X_OK):
            line = WakeOffError(f"{target} exists and cannot be run", aside)
            return cls(target, str(line))
        state = cls._judged(target, seconds, "move it aside")
        if state.complaint:
            return state
        folder = target.parent
        line = WakeOffError(
            f"{folder} is not on your PATH", f"To fix it, add {folder} to PATH."
        )
        return cls(target, str(line))

    @classmethod
    def _judged(cls, program: Path, seconds: float, remedy: str) -> Self:
        """Run *program*; *remedy* is how to get it out of the way where it is."""
        replace = f"or {remedy}, then run `lux install`."
        try:
            usable = ProxyVersion.of(program, seconds).usable
        except TimeoutExpired:
            why = f"{program} did not answer a version check within {seconds} seconds"
            line = WakeOffError(why, f"Run `{program} version` to see why, {replace}")
        except OSError as error:
            why = f"{program} could not be run{WakeOffError.system_words(error)}"
            line = WakeOffError(why, f"Repair it, {replace}")
        except ValueError:
            line = cls._not_ours(program, replace)
        else:
            if usable:
                return cls(program, "")
            line = cls._not_ours(program, replace)
        return cls(program, str(line))

    @staticmethod
    def _not_ours(program: Path, replace: str) -> WakeOffError:
        return WakeOffError(
            f"the program at {program} is not Punt Labs' mcp-proxy, or is too old",
            f"Update it to {ProxyVersion.number} or later, {replace}",
        )
