"""FaceMetrics -- how tall a font file's lines and capitals are, for its em."""

from __future__ import annotations

import os
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.font_atlas import FontRejectedError

if TYPE_CHECKING:
    from typing import BinaryIO

    from punt_lux.display.typeface import FontFile

__all__ = ["FaceMetrics"]


@final
@dataclass(frozen=True, slots=True)
class FaceMetrics:
    """Two heights of one face, in ems, read from its file.

    ``line`` is the height FreeType, and so ImGui, sizes the face by. ``capital``
    is 0.0 when the file does not say.
    """

    line: float
    capital: float

    _USE_TYPO: ClassVar[int] = 1 << 7  # OS/2 fsSelection: its typo heights hold
    _CAPITAL_SINCE: ClassVar[int] = 2  # the OS/2 version that added cap height

    @classmethod
    def of(cls, file: FontFile) -> Self:
        """Read the face of ``file``.

        Raises:
            FontRejectedError: the file cannot be opened, is cut short or is not
                a font.
        """
        try:
            with file.path.open("rb") as data:
                return cls._read(data, file.index & 0xFFFF)
        except OSError as error:
            msg = f"cannot load font file {file.path}"
            raise FontRejectedError(msg) from error
        except (struct.error, KeyError, ValueError, ZeroDivisionError) as error:
            msg = f"not a font file: {file.path}"
            raise FontRejectedError(msg) from error

    @classmethod
    def _read(cls, data: BinaryIO, index: int) -> Self:
        tables = cls._tables(data, index)
        [em] = cls._fields(data, tables[b"head"] + 18, ">H")
        ascent, descent = cls._fields(data, tables[b"hhea"] + 4, ">hh")
        capital = 0
        if (os2 := tables.get(b"OS/2")) is not None:
            [version] = cls._fields(data, os2, ">H")
            flags, _first, _last, *typo = cls._fields(data, os2 + 62, ">HHHhh")
            if flags & cls._USE_TYPO or ascent == descent == 0:
                ascent, descent = typo
            if version >= cls._CAPITAL_SINCE:
                [capital] = cls._fields(data, os2 + 88, ">h")
        if ascent <= descent:
            msg = "a line with no height"
            raise ValueError(msg)
        return cls((ascent - descent) / em, capital / em)

    @classmethod
    def _tables(cls, data: BinaryIO, index: int) -> dict[bytes, int]:
        """Return where each table of face ``index`` starts.

        Raises:
            ValueError: a table ends beyond the end of the file.
        """
        start = 0
        if data.read(4) == b"ttcf":
            [start] = cls._fields(data, 12 + 4 * index, ">I")
        size = data.seek(0, os.SEEK_END)
        [count] = cls._fields(data, start + 4, ">H")
        found: dict[bytes, int] = {}
        for number in range(count):
            record = start + 12 + 16 * number
            offset, length = cls._fields(data, record + 8, ">II")
            if offset + length > size:
                msg = "cut short"
                raise ValueError(msg)
            data.seek(record)
            found[data.read(4)] = offset
        return found

    @staticmethod
    def _fields(data: BinaryIO, at: int, form: str) -> tuple[int, ...]:
        data.seek(at)
        return struct.unpack(form, data.read(struct.calcsize(form)))
