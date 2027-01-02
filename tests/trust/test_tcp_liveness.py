"""TcpLiveness -- the options that make the kernel report a vanished TCP peer."""

from __future__ import annotations

import socket
import sys

import pytest

from punt_lux.trust.tcp_liveness import TcpLiveness

# The socket module names these only on the platform that has them, so they are
# read by name to keep the expectation independent of the table under test.
_NAMES = {
    "linux": ("TCP_KEEPIDLE", "TCP_KEEPINTVL", "TCP_KEEPCNT", "TCP_USER_TIMEOUT"),
    "darwin": ("TCP_KEEPALIVE", "TCP_KEEPINTVL", "TCP_KEEPCNT"),
}


def test_the_option_numbers_are_the_platforms_own() -> None:
    names = _NAMES[sys.platform]
    numbers = [name for name, _value in TcpLiveness().options]
    assert numbers[: len(names)] == [vars(socket)[name] for name in names]


@pytest.mark.parametrize(
    ("platform", "values"),
    [("linux", [10, 5, 4, 30_000]), ("darwin", [10, 5, 4, 30])],
)
def test_each_platform_gives_up_after_thirty_seconds(
    platform: str, values: list[int]
) -> None:
    assert [value for _name, value in TcpLiveness(platform).options] == values


def test_apply_sets_every_option_on_the_socket() -> None:
    liveness = TcpLiveness()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        liveness.apply(sock)
        assert sock.getsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE) != 0
        assert [
            (name, sock.getsockopt(socket.IPPROTO_TCP, name))
            for name, _value in liveness.options
        ] == list(liveness.options)
