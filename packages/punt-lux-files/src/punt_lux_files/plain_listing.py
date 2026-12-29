"""List the files of a folder that is no git checkout."""

from __future__ import annotations

import logging
import os
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Self

__all__ = ["PlainListing"]

logger = logging.getLogger(__name__)

_MOST_FILES: Final = 5000
_LIMIT_SECONDS: Final = 10.0
_CUT: Final = "Only the first 5,000 files are listed."
_SLOW: Final = "Listing stopped after 10 seconds; some files are missing."
_PARTIAL: Final = "Some folders could not be listed."
_MISSING: Final = "Cannot list files: the folder does not exist."
_UNREADABLE: Final = "Cannot list files: the folder cannot be read."


@dataclass(frozen=True, slots=True)
class PlainListing:
    """The files below a folder, and the line to show when some are missing.

    Hidden names are left out and a link to a folder is never followed. Folders
    are read level by level, so a cut list keeps what is nearest the top.
    """

    paths: tuple[str, ...] = ()
    problem: str = ""  # empty: the listing is complete
    cause: str = ""  # for the log, naming nothing; empty when the root was read

    @classmethod
    def of(cls, root: Path) -> Self:
        """Walk ``root``; nothing is written."""
        deadline = time.monotonic() + _LIMIT_SECONDS
        found: list[str] = []
        pending: deque[str] = deque([""])
        problem = ""
        while pending and len(found) <= _MOST_FILES:
            folder = pending.popleft()
            try:
                files, folders = cls._entries(root, folder, deadline)
            except TimeoutError:
                return cls(tuple(found[:_MOST_FILES]), _SLOW, "the walk took too long")
            except OSError as error:
                if not folder:
                    return cls._not_read(error)
                logger.debug("A folder was not listed", exc_info=True)
                problem = _PARTIAL
                continue
            found += files
            pending += folders
        if len(found) > _MOST_FILES:
            return cls(tuple(found[:_MOST_FILES]), _CUT)
        return cls(tuple(found), problem)

    @classmethod
    def _not_read(cls, error: OSError) -> Self:
        words = _MISSING if isinstance(error, FileNotFoundError) else _UNREADABLE
        return cls(problem=words, cause=f"not read: {type(error).__name__}")

    @staticmethod
    def _entries(
        root: Path, folder: str, deadline: float
    ) -> tuple[list[str], list[str]]:
        """Return the files and the folders directly in ``folder``, by name."""
        files: list[str] = []
        folders: list[str] = []
        with os.scandir(root / folder) as scan:
            for entry in scan:
                if time.monotonic() > deadline:
                    raise TimeoutError
                if entry.name.startswith("."):
                    continue
                path = f"{folder}/{entry.name}" if folder else entry.name
                nested = entry.is_dir(follow_symlinks=False)
                (folders if nested else files).append(path)
        return sorted(files, key=str.casefold), sorted(folders, key=str.casefold)
