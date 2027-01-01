"""Room-only hello and framing boundaries."""

import pytest

from punt_lux.wire.mesh.framing import RoomFrame
from punt_lux.wire.mesh.hello import RoomHello


def test_hello() -> None:
    hello = RoomHello("layout", "host.example", "one", "two", 1)
    assert RoomHello.decode(hello.encode()) == hello
    assert hello != RoomHello("layout", "host.example", "one", "two", 1)
    for key, value in [
        ("version", 2),
        ("revision", True),
        ("test", True),
        ("nonce", "bad"),
        ("target", "one"),
        ("hostname", "*"),
    ]:
        with pytest.raises(ValueError):
            RoomHello.from_dict({**hello.to_dict(), key: value})
    with pytest.raises(ValueError):
        RoomHello.decode(b'{"version":1,' + hello.encode()[1:])


def test_lengths() -> None:
    frame = RoomFrame(b"x" * 262144)
    assert RoomFrame.length(frame.encode()[:4]) == 262144
    for size in (0, 262145, 2**32 - 1):
        with pytest.raises(ValueError):
            RoomFrame.length(size.to_bytes(4))
    with pytest.raises(ValueError):
        RoomFrame(frame.payload + b"x")
