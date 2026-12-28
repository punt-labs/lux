"""The Claude Code process both of one plugin's connections belong to."""

from __future__ import annotations

import re
from typing import ClassVar, Self, final

from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["ClaudeProcess"]


@final
class ClaudeProcess:
    """Name one plugin in one Claude Code process: ``claude-<plugin>.<pid>.<start>``.

    The plugin's tool connection and its notice connection both declare this
    value, so the Hub gives them one connection id without a pairing table. The
    start time keeps a reused pid from inheriting an old inbox, and the plugin
    name keeps two Lux plugins in one process apart.
    """

    HEADER: ClassVar[str] = "X-Lux-Claude-Process"
    PARAMETER: ClassVar[str] = "process"
    _SHAPE: ClassVar[re.Pattern[str]] = re.compile(
        r"claude-[a-z][a-z0-9-]{0,31}\.[1-9][0-9]{0,9}\.[A-Za-z0-9]{1,32}"
    )

    _value: str
    __slots__ = ("_value",)

    def __new__(cls, value: str) -> Self:
        """Accept a well-formed value.

        Raises:
            ValueError: ``value`` is not a process value. The text is left out
                of the message because it is caller text.
        """
        if cls._SHAPE.fullmatch(value) is None:
            msg = "not a Claude Code process value"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._value = value
        return self

    @property
    def connection_id(self) -> ConnectionId:
        """Return the Hub connection the process's tool session claims."""
        return ConnectionId(self._value)
