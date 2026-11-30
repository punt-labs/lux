"""PeerAdmission admits matching hellos and logs both version pairs on a refusal."""

from __future__ import annotations

import logging
import socket
from collections.abc import Generator
from contextlib import contextmanager

import pytest

from punt_lux.pty.peer import Peer
from punt_lux.pty.peer_admission import PeerAdmission
from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.wire.stream.hello import HelloRequest


@contextmanager
def _peer() -> Generator[Peer]:
    left, right = socket.socketpair()
    try:
        yield Peer(left)
    finally:
        left.close()
        right.close()


def test_admit_marks_a_matching_peer_ready() -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-a"))
    with _peer() as peer:
        admission.admit(peer, HelloRequest(1, 4, "snap-a"))
        assert peer.ready


def test_refusal_logs_a_warning_naming_both_version_pairs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with (
        _peer() as peer,
        caplog.at_level(logging.WARNING),
        pytest.raises(ValueError, match="mismatch"),
    ):
        admission.admit(peer, HelloRequest(1, 5, "snap-client"))
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].getMessage() == (
        "terminal client refused: client speaks wire 5, snapshot snap-client, "
        "this daemon speaks wire 4, snapshot snap-daemon"
    )
