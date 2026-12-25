"""What a session's program is told about the theme it wears."""

from __future__ import annotations

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.wire.stream.new_request import NewRequest
from tests.pty.fake_process import FakeFactory

ESC = b"\x1b"


def answers(query: bytes) -> bytes:
    """Return what a new session writes to a program that sends ``query``."""
    factory = FakeFactory()
    core = SessionCore(factory)
    try:
        core.create(NewRequest(1, "shell"))
        process = factory.created[0]
        process.output.append(query)
        core.pump()
        return b"".join(process.written)
    finally:
        core.close()


@pytest.mark.parametrize(
    ("query", "reply"),
    [
        (b"]10;?\x07", b"]10;rgb:ecec/ecec/ecec\x07"),
        (b"]11;?\x07", b"]11;rgb:1616/1616/1616\x07"),
        (b"]12;?\x07", b"]12;rgb:ecec/ecec/ecec\x07"),
        (b"]4;1;?\x07", b"]4;1;rgb:ffff/8a8a/8080\x07"),
        (b"[?996n", b"[?997;1n"),
    ],
)
def test_a_new_session_answers_in_dark(query: bytes, reply: bytes) -> None:
    assert answers(ESC + query) == ESC + reply
