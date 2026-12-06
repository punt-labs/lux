"""Every shell the daemon starts learns its own session id from the environment."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.terminal.output import OutputChunk
from punt_lux.wire.stream.new_request import NewRequest

pytestmark = pytest.mark.integration


def _read_until(core: SessionCore, marker: bytes) -> bytes:
    deadline = time.monotonic() + 30
    output = bytearray()
    while time.monotonic() < deadline:
        for chunk in core.pump():
            assert isinstance(chunk, OutputChunk)
            output.extend(chunk.data)
        if marker in output:
            return bytes(output)
        time.sleep(0.01)
    pytest.fail(f"expected {marker!r}, got {bytes(output)[-400:]!r}")


def test_a_login_shell_reads_its_session_id_from_lux_term_session() -> None:
    core = SessionCore()
    try:
        session = core.create(NewRequest(1, "env"))
        # The typed line shows "$LUX_TERM_SESSION" unexpanded; only the shell's
        # own expansion yields "SID=<id>:END".
        session.write(b'printf "SID=%s:END\\n" "$LUX_TERM_SESSION"\n')
        output = _read_until(core, f"SID={session.name}:END".encode())
        assert f"SID={session.name}:END".encode() in output
    finally:
        core.close()


def test_two_sessions_each_see_their_own_id() -> None:
    core = SessionCore()
    try:
        first = core.create(NewRequest(1, "a"))
        second = core.create(NewRequest(2, "b"))
        for session in (first, second):
            session.write(b'printf "SID=%s:END\\n" "$LUX_TERM_SESSION"\n')
        for session in (first, second):
            _read_until(core, f"SID={session.name}:END".encode())
        assert first.name != second.name
    finally:
        core.close()
