"""Every shell the daemon starts learns its own session id from the environment."""

from __future__ import annotations

import time

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.session import TerminalSession
from punt_lux.terminal.output import OutputChunk
from punt_lux.wire.stream.new_request import NewRequest

pytestmark = pytest.mark.integration


def _read_each(core: SessionCore, markers: dict[str, bytes]) -> dict[str, bytes]:
    """Collect output per session until each holds its own marker."""
    deadline = time.monotonic() + 30
    output: dict[str, bytearray] = {name: bytearray() for name in markers}
    while time.monotonic() < deadline:
        for chunk in core.pump():
            assert isinstance(chunk, OutputChunk)
            output[chunk.session].extend(chunk.data)
        if all(markers[n] in output[n] for n in markers):
            return {n: bytes(b) for n, b in output.items()}
        time.sleep(0.01)
    pytest.fail(
        f"missing markers; tails {[bytes(b)[-200:] for b in output.values()]!r}"
    )


def _ask(session: TerminalSession) -> None:
    session.write(b'printf "SID=%s:END\\n" "$LUX_TERM_SESSION"\n')


def _marker(session: TerminalSession) -> bytes:
    return f"SID={session.name}:END".encode()


def test_a_login_shell_reads_its_session_id_from_lux_term_session() -> None:
    core = SessionCore()
    try:
        session = core.create(NewRequest(1, "env"))
        _ask(session)
        output = _read_each(core, {session.name: _marker(session)})
        assert _marker(session) in output[session.name]
    finally:
        core.close()


def test_two_sessions_each_see_their_own_id() -> None:
    core = SessionCore()
    try:
        first = core.create(NewRequest(1, "a"))
        second = core.create(NewRequest(2, "b"))
        for session in (first, second):
            _ask(session)
        output = _read_each(core, {s.name: _marker(s) for s in (first, second)})
        assert first.name != second.name
        assert _marker(first) in output[first.name]
        assert _marker(second) in output[second.name]
        assert _marker(second) not in output[first.name]
        assert _marker(first) not in output[second.name]
    finally:
        core.close()
