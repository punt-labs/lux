"""A dial's connect timeout is the connection's own unless the caller names one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast

import pytest

from punt_lux.hub.display_connection import DisplayConnection
from punt_lux.hub.display_not_connected import DisplayNotConnectedError

if TYPE_CHECKING:
    from punt_lux.hub.display_dialer import DisplayDialer


class _RecordingDialer:
    """Refuses every dial, remembering the connect timeout it was asked with."""

    timeouts: list[float]
    __slots__ = ("timeouts",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.timeouts = []
        return self

    def dial(self, connect_timeout: float) -> object:
        self.timeouts.append(connect_timeout)
        msg = "no display"
        raise DisplayNotConnectedError(msg)


def _connection(dialer: _RecordingDialer) -> DisplayConnection:
    return DisplayConnection(
        cast("DisplayDialer", dialer), 5.0, ask_settle=lambda _g, _c: None
    )


def test_a_named_connect_timeout_reaches_the_dialer() -> None:
    dialer = _RecordingDialer()
    with pytest.raises(DisplayNotConnectedError):
        _connection(dialer).open_listening(1.0)
    assert dialer.timeouts == [1.0]


def test_without_one_the_connections_own_timeout_is_used() -> None:
    dialer = _RecordingDialer()
    with pytest.raises(DisplayNotConnectedError):
        _connection(dialer).open_listening()
    assert dialer.timeouts == [5.0]
