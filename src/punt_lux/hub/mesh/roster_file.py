"""Atomic storage of private mesh state."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Self, final

__all__ = ["RosterFile"]


@final
class RosterFile:
    """Publish one complete, owner-only document."""

    __slots__ = ("_path",)
    _path: Path

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    def read(self) -> object:
        """Decode a complete document; missing is distinct from invalid."""
        try:
            with self._path.open("rb") as source:
                if os.fstat(source.fileno()).st_mode & 0o077:
                    raise ValueError("mesh state must be private")
                data = source.read(256 * 1024 + 1)
        except FileNotFoundError:
            return None
        if len(data) > 256 * 1024:
            raise ValueError("oversize mesh state")
        try:
            value: object = json.loads(data)
        except RecursionError as exc:
            raise ValueError("nested mesh state") from exc
        if value is None:
            raise ValueError("empty mesh state")
        return value

    def replace(
        self, value: object, *, active: Callable[[], bool] = lambda: True
    ) -> None:
        """Replace the previous state only after flushing the new document."""
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self._path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(value, stream)
                stream.flush()
                os.fsync(stream.fileno())
            if active():
                Path(name).replace(self._path)
        finally:
            Path(name).unlink(missing_ok=True)

    def clear(self) -> None:
        """Remove a superseded withdrawal marker."""
        self._path.unlink(missing_ok=True)
