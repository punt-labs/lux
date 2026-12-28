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

    @classmethod
    def of(cls, root: Path) -> Self:
        """List tracked and unignored files below ``root``.

        ``core.fsmonitor`` is off and lazy fetching is refused, because the
        repository's own settings could otherwise start a program.
        """
        if not (root / ".git").exists():  # git would list an enclosing checkout
            return cls(problem=_NO_GIT)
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
            logger.warning("git ls-files timed out")
            logger.debug("git ls-files timed out in %s", root)
            return cls(problem=_SLOW)
        except OSError:
            logger.warning("Cannot run git")
            logger.debug("Cannot run git in %s", root, exc_info=True)
            return cls(problem=_NO_GIT)
        if result.returncode != 0:
            logger.warning("git ls-files failed: exit %d", result.returncode)
            logger.debug("git ls-files in %s: %r", root, result.stderr[:200])
            return cls(problem=_NO_GIT)
        partial = b"could not open directory" in result.stderr
        return cls(
            tuple(os.fsdecode(raw) for raw in result.stdout.split(b"\0") if raw),
            _PARTIAL if partial else "",
        )
