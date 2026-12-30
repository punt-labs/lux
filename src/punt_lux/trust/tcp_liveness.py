"""Make the kernel notice a TCP peer that vanishes without closing its connection.

A sleeping laptop or a silently dropped network sends no FIN and no reset, so an
idle connection to it looks healthy for ever. Keepalive probes catch the idle
case. They are not sent while data is unacknowledged, so that case needs its own
limit on how long the kernel retransmits.
"""

from __future__ import annotations

import errno
import socket
import sys
from typing import Self, final

__all__ = ["TcpLiveness"]

# What the kernel reports on an established connection when its retransmissions go
# unanswered: the timeout, or the last unreachable notice it had on the way there.
_GAVE_UP_ERRORS = frozenset(
    {
        errno.ETIMEDOUT,
        errno.EHOSTUNREACH,
        errno.EHOSTDOWN,
        errno.ENETUNREACH,
        errno.ENETDOWN,
    }
)

_IDLE_SECONDS = 10
_INTERVAL_SECONDS = 5
_PROBES = 4
_GIVE_UP_SECONDS = _IDLE_SECONDS + _INTERVAL_SECONDS * _PROBES

# The option numbers are written out because the socket module names each only
# on the platform that has it, which would leave the other platform's table
# unchecked by the type checker. Both are stable kernel interfaces.
_LINUX_OPTIONS = (
    (4, _IDLE_SECONDS),  # TCP_KEEPIDLE
    (5, _INTERVAL_SECONDS),  # TCP_KEEPINTVL
    (6, _PROBES),  # TCP_KEEPCNT
    (18, _GIVE_UP_SECONDS * 1000),  # TCP_USER_TIMEOUT, in milliseconds
)
_MACOS_OPTIONS = (
    (0x10, _IDLE_SECONDS),  # TCP_KEEPALIVE, the idle time
    (0x101, _INTERVAL_SECONDS),  # TCP_KEEPINTVL
    (0x102, _PROBES),  # TCP_KEEPCNT
    (0x80, _GIVE_UP_SECONDS),  # TCP_RXT_CONNDROPTIME
)


@final
class TcpLiveness:
    """The settings under which a lost TCP peer is reported within 30 seconds."""

    _options: tuple[tuple[int, int], ...]
    __slots__ = ("_options",)

    def __new__(cls, platform: str = sys.platform) -> Self:
        """Choose the options of ``platform``, a ``sys.platform`` value."""
        self = super().__new__(cls)
        self._options = _MACOS_OPTIONS if platform == "darwin" else _LINUX_OPTIONS
        return self

    @property
    def options(self) -> tuple[tuple[int, int], ...]:
        """The ``IPPROTO_TCP`` options set, each as ``(name, value)``."""
        return self._options

    @staticmethod
    def gave_up(exc: BaseException) -> bool:
        """Whether ``exc`` is the system ending a connection for want of an answer.

        A reset or a close by the peer is not: the peer did that.
        """
        return isinstance(exc, OSError) and exc.errno in _GAVE_UP_ERRORS

    def apply(self, sock: socket.socket) -> None:
        """Watch the peer of the TCP socket ``sock``.

        Raises:
            OSError: If ``sock`` refuses an option.
        """
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for name, value in self._options:
            sock.setsockopt(socket.IPPROTO_TCP, name, value)
