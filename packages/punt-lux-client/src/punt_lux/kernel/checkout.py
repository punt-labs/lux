"""Resolve the checkout and its effective Lux integration state."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, Self

from punt_lux.kernel.repo_root import RepoRoot

type Scope = Literal["project", "local"]

SHARED = Path(".punt-labs/lux")
PERSONAL = Path(".punt-labs/local/lux")


@dataclass(frozen=True, slots=True)
class ActivationState:
    enabled: bool
    deciding_file: Path
    notice: str | None = None  # absent: the change left nothing to report
    unreadable: bool = False  # the markers could not be looked for

    def with_note(self, line: str) -> Self:
        """Return this state also reporting ``line``; an empty line adds nothing."""
        notice = "\n".join(filter(None, (self.notice, line)))
        return replace(self, notice=notice or None)

    def describe(self) -> str:
        if self.unreadable:
            return (
                "Lux repo integration: off — the repository's Lux folder "
                f"cannot be read: {self.deciding_file}"
            )
        state = "enabled" if self.enabled else "off"
        suffix = " (marker absent)" if not self.deciding_file.exists() else ""
        if self.deciding_file.name == "disabled":
            suffix = " (a shared guide still loads if imported)"
        line = f"Lux repo integration: {state} — {self.deciding_file}{suffix}"
        return "\n".join(filter(None, (line, self.notice)))

    def refusal(self) -> str:
        """Return why nothing is done for this checkout, and what would change it."""
        remedy = (
            "Restore read permission on that folder."
            if self.unreadable
            else "Run /lux enable or lux enable in that checkout."
        )
        return f"{self.describe()}. {remedy}"


@dataclass(frozen=True, slots=True)
class Checkout:
    root: Path

    @classmethod
    def find(cls, start: Path) -> Self | None:
        if not start.is_absolute():
            return None
        path = RepoRoot.of("headless", start).declared_path
        return cls(Path(path).resolve()) if path is not None else None

    @classmethod
    def resolve(cls, start: Path, *, main: bool = False) -> Self:
        try:
            result = cls._root_at(start, main=main)
        except (OSError, subprocess.TimeoutExpired) as exc:
            msg = f"Cannot resolve git checkout from {start}: {exc}"
            raise ValueError(msg) from exc
        if result.returncode == 0:
            value = os.fsdecode(result.stdout)
            if not main:
                return cls(Path(value.removesuffix("\n")).resolve())
            record, _, attributes = value.partition("\0")
            if not attributes.startswith("bare\0"):
                return cls(Path(record.removeprefix("worktree ")).resolve())
        msg = f"No git checkout at {start}"
        raise ValueError(msg)

    @staticmethod
    def _root_at(start: Path, *, main: bool) -> subprocess.CompletedProcess[bytes]:
        if main:
            return subprocess.run(
                ("/usr/bin/env", "git", "worktree", "list", "--porcelain", "-z"),
                cwd=start,
                capture_output=True,
                check=False,
                timeout=5,
            )
        return subprocess.run(
            ("/usr/bin/env", "git", "rev-parse", "--show-toplevel"),
            cwd=start,
            capture_output=True,
            check=False,
            timeout=5,
        )

    def reported_state(self) -> ActivationState:
        """Return what to tell the user; an unreadable folder counts as off."""
        try:
            return self.state()
        except OSError:
            return ActivationState(
                enabled=False,
                deciding_file=self.root / SHARED.parent,
                unreadable=True,
            )

    def state(self) -> ActivationState:
        """Return what the markers say.

        Raises:
            OSError: a marker cannot be looked for, so nothing can be said.
        """
        for zone, file, enabled in (
            (SHARED, "opt-out", False),
            (PERSONAL, "disabled", False),
            (SHARED, "enabled", True),
            (PERSONAL, "enabled", True),
        ):
            candidate = self.root / zone / file
            if self._is_present(candidate):
                return ActivationState(enabled, candidate)
        return ActivationState(
            enabled=False, deciding_file=self.root / SHARED / "enabled"
        )

    @staticmethod
    def _is_present(marker: Path) -> bool:
        # Path.exists() reads "permission denied" as "no" from Python 3.14.
        try:
            marker.stat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        return True

    @property
    def is_linked_worktree(self) -> bool:
        """Report whether this is an extra worktree of a repository.

        Read from the files git keeps, so a poll over many checkouts starts no
        process. A submodule also has a ``.git`` file but no ``commondir``.

        Raises:
            OSError: The ``.git`` file cannot be read.
        """
        pointer = self.root / ".git"
        if not pointer.is_file():
            return False
        line = os.fsdecode(pointer.read_bytes()).removesuffix("\n")
        return (self.root / line.removeprefix("gitdir: ") / "commondir").is_file()

    @property
    def belongs_on_list(self) -> bool:
        """Report whether this folder is one of the enabled checkouts.

        A linked worktree inherits a committed marker just by being created, so
        it counts only once Lux was turned on there by hand.

        Raises:
            OSError: A marker or the ``.git`` file cannot be read.
        """
        if not self.state().enabled:
            return False
        return (
            not self.is_linked_worktree or (self.root / PERSONAL / "enabled").exists()
        )

    def require_private(self, *paths: Path) -> None:
        candidates = {
            self._relative(candidate): candidate
            for path in paths
            for candidate in (path, path.resolve())
        }
        try:
            ignored = self._ignored(tuple(candidates))
        except (OSError, subprocess.TimeoutExpired) as exc:
            msg = f"Cannot check personal paths in {self.root}: {exc}"
            raise ValueError(msg) from exc
        for relative, candidate in candidates.items():
            if relative not in ignored:
                msg = f"Personal path must be ignored and untracked: {candidate}"
                raise ValueError(msg)

    def _relative(self, path: Path) -> bytes:
        return os.fsencode(path.relative_to(self.root))

    def _ignored(self, candidates: tuple[bytes, ...]) -> set[bytes]:
        # check-ignore excludes tracked paths; ./ disambiguates pathspec magic.
        result = subprocess.run(
            ("/usr/bin/env", "git", "check-ignore", "-z", "--stdin"),
            cwd=self.root,
            input=b"".join(b"./" + candidate + b"\0" for candidate in candidates),
            capture_output=True,
            check=False,
            timeout=5,
        )
        if result.returncode != 0:
            return set()
        return {path.removeprefix(b"./") for path in result.stdout.split(b"\0")}
