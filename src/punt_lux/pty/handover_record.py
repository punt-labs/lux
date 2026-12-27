"""The private, unlinked file that carries a daemon's state to its new code."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import ClassVar, Self, final

from punt_lux.pty.record_fields import RecordFields
from punt_lux.terminal.snapshot import snapshot_version


@final
class HandoverRecord:
    """Hold one record file open; nothing on disk names it."""

    FORMAT: ClassVar[int] = 1

    _fd: int  # -1 once closed

    def __new__(cls, state: dict[str, object]) -> Self:
        self = super().__new__(cls)
        self._fd, name = tempfile.mkstemp()
        try:
            Path(name).unlink()
            document = {"format": cls.FORMAT, "ghostty": snapshot_version(), **state}
            with open(self._fd, "wb", closefd=False) as stream:
                stream.write(json.dumps(document).encode("utf-8"))
        except BaseException:
            os.close(self._fd)
            raise
        return self

    @property
    def descriptor(self) -> int:
        return self._fd

    def close(self) -> None:
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    @classmethod
    def read(cls, fd: int) -> RecordFields:
        """Read the record on ``fd``, leaving its offset alone.

        Raises:
            ValueError: This build cannot read it: a newer format, another
                terminal engine, or a damaged file.
        """
        data = bytearray()
        while chunk := os.pread(fd, 1 << 20, len(data)):
            data.extend(chunk)
        fields = RecordFields(json.loads(data))
        if (form := fields.integer("format")) > cls.FORMAT:
            raise ValueError(f"it cannot read hand-over format {form}")
        if (engine := fields.text("ghostty")) != snapshot_version():
            raise ValueError(
                f"it has another terminal engine ({snapshot_version()}, "
                f"not {engine}); run 'lux terminal restart --end-programs'"
            )
        return fields
