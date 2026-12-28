"""Ask git which files of a checkout it would show."""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Self

__all__ = ["GitListing"]

logger = logging.getLogger(__name__)

_NO_GIT: Final = "Cannot list files: not a git repository."
_SLOW: Final = "Cannot list files: git took too long."
_NOT_INSTALLED: Final = "Cannot list files: git is not installed."
_OWNER: Final = "Cannot list files: git does not trust this folder's owner."
_FAILED: Final = "Cannot list files: git failed. Run git status there to see why."
_UNREADABLE: Final = "Cannot list files: the folder cannot be read."
_COMMAND_NOT_FOUND: Final = 127  # what env exits with when there is no git
_PARTIAL: Final = "Some folders could not be listed."
_LIMIT_SECONDS: Final = 10.0
# Each would point git at some other repository than the one asked about.
_REDIRECTS: Final = frozenset(
    {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_NAMESPACE",
    }
)


@dataclass(frozen=True, slots=True)
class GitListing:
    """The paths git would show, and the line to show when some are missing."""

    paths: tuple[str, ...] = ()
    problem: str = ""  # empty: the listing is complete
    cause: str = ""  # for the log, naming nothing; empty when git answered

    @classmethod
    def of(cls, root: Path) -> Self:
        """List tracked and unignored files below ``root``.

        ``core.fsmonitor`` is off and lazy fetching is refused, because the
        repository's own settings could otherwise start a program.
        """
        # Not Path.exists(): from Python 3.14 it reads "permission denied" as "no".
        try:
            (root / ".git").stat()  # without it git would list an enclosing checkout
        except OSError as error:
            return cls._not_looked_at(root, error)
        environment = {k: v for k, v in os.environ.items() if k not in _REDIRECTS}
        environment |= {"LC_ALL": "C", "GIT_NO_LAZY_FETCH": "1"}
        environment["GIT_OPTIONAL_LOCKS"] = "0"
        try:
            result = subprocess.run(
                (
                    "/usr/bin/env",
                    "git",
                    "-c",
                    "core.fsmonitor=false",
                    # core.worktree would list some other folder's names.
                    "--work-tree=.",
                    "ls-files",
                    "-z",
                    "--cached",
                    "--others",
                    "--exclude-standard",
                ),
                cwd=root,
                env=environment,
                capture_output=True,
                check=False,
                timeout=_LIMIT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            logger.debug("git ls-files timed out in %s", root)
            return cls(problem=_SLOW, cause="git took too long")
        except OSError as error:
            logger.debug("Cannot run git in %s", root, exc_info=True)
            cause = f"git could not be run: {type(error).__name__}"
            return cls(problem=_FAILED, cause=cause)
        if result.returncode != 0:
            logger.debug("git ls-files in %s: %r", root, result.stderr[:200])
            return cls._refused(result.returncode, result.stderr)
        partial = b"could not open directory" in result.stderr
        return cls(
            tuple(os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw),
            _PARTIAL if partial else "",
        )

    @classmethod
    def _not_looked_at(cls, root: Path, error: OSError) -> Self:
        """Word a ``.git`` that is missing, or could not be looked for."""
        if isinstance(error, FileNotFoundError | NotADirectoryError):
            return cls(problem=_NO_GIT, cause="no .git")
        logger.debug("Cannot read %s", root, exc_info=error)
        cause = f"the folder cannot be read: {type(error).__name__}"
        return cls(problem=_UNREADABLE, cause=cause)

    @classmethod
    def _refused(cls, status: int, said: bytes) -> Self:
        """Word a git that ran and failed."""
        if status == _COMMAND_NOT_FOUND:
            return cls(problem=_NOT_INSTALLED, cause="git is not installed")
        if b"dubious ownership" in said:
            return cls(problem=_OWNER, cause="git does not trust the owner")
        return cls(problem=_FAILED, cause=f"git exited {status}")
