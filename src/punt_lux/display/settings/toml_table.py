"""TomlTable -- a table ``tomllib`` read, written back as TOML."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import date, time
from typing import Self, cast, final

__all__ = ["TomlTable"]

_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


@final
class TomlTable:
    """The keys and values of one settings file.

    It writes anything ``tomllib`` can read, so a key this version does not know
    survives a rewrite. Nested tables are written inline; comments are not kept.
    """

    _entries: Mapping[str, object]
    __slots__ = ("_entries",)

    def __new__(cls, entries: Mapping[str, object]) -> Self:
        self = super().__new__(cls)
        self._entries = entries
        return self

    def text(self) -> str:
        """Return the file's content, one ``key = value`` line per entry."""
        return "".join(f"{self._pair(k, v)}\n" for k, v in self._entries.items())

    @classmethod
    def _pair(cls, key: str, value: object) -> str:
        name = key if _BARE_KEY.fullmatch(key) else cls._string(key)
        return f"{name} = {cls._value(value)}"

    @classmethod
    def _value(cls, value: object) -> str:
        match value:
            case list():
                items = cast("list[object]", value)
                return f"[{', '.join(map(cls._value, items))}]"
            case Mapping():
                table = cast("Mapping[str, object]", value)
                pairs = ", ".join(cls._pair(k, v) for k, v in table.items())
                return f"{{{pairs}}}"
            case _:
                return cls._scalar(value)

    @classmethod
    def _scalar(cls, value: object) -> str:
        match value:
            case bool():
                return "true" if value else "false"
            case int() | float():
                return repr(value)
            case str():
                return cls._string(value)
            case date() | time():
                return value.isoformat()
            case _:
                msg = f"no TOML form for {type(value).__name__}"
                raise TypeError(msg)

    @staticmethod
    def _string(value: str) -> str:
        # A JSON string is a TOML basic string, but for DEL, which TOML forbids.
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007F")
