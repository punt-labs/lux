"""PeerAdmission admits matching hellos and logs both version pairs on a refusal."""

from __future__ import annotations

import logging
import os
import socket
from collections.abc import Generator
from contextlib import contextmanager

import pytest

from punt_lux.pty.operation_failure import OperationFailure
from punt_lux.pty.peer import Peer
from punt_lux.pty.peer_admission import PeerAdmission
from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.wire.stream.hello import HelloRequest

_RESTART_TERMINAL = (
    "Run `lux terminal restart` on the terminal daemon's host. "
    "This ends the programs in its open terminals. "
)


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


def _refuse(admission: PeerAdmission, hello: HelloRequest) -> ValueError:
    with _peer() as peer, pytest.raises(ValueError, match="mismatch") as caught:
        admission.admit(peer, hello)
    return caught.value


def _warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


def test_refusal_logs_one_warning_naming_the_peer_and_both_version_pairs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        _refuse(admission, HelloRequest(1, 5, "snap-client"))
    expected = (
        f"terminal client refused (advisory pid {os.getpid()}): "
        f"{_RESTART_TERMINAL}"
        "wire/model/snapshot mismatch: client speaks wire 5, snapshot 'snap-client', "
        "server speaks wire 4, snapshot 'snap-daemon'"
    )
    assert _warnings(caplog) == [expected]


def test_refusal_text_names_both_version_pairs() -> None:
    error = _refuse(
        PeerAdmission(HelloVersions(4, "snap-daemon")),
        HelloRequest(1, 5, "snap-client"),
    )
    assert str(error) == (
        f"{_RESTART_TERMINAL}"
        "wire/model/snapshot mismatch: client speaks wire 5, snapshot 'snap-client', "
        "server speaks wire 4, snapshot 'snap-daemon'"
    )


def test_repeated_refusals_of_one_pair_warn_once(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        for _ in range(5):
            _refuse(admission, HelloRequest(1, 5, "snap-client"))
    assert len(_warnings(caplog)) == 1
    repeats = [r for r in caplog.records if r.levelno == logging.DEBUG]
    assert len(repeats) == 4


def test_a_different_kind_of_refusal_warns_again(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        _refuse(admission, HelloRequest(1, 5, "snap-client"))
        _refuse(admission, HelloRequest(1, 4, "snap-client"))
    assert len(_warnings(caplog)) == 2


def test_a_hostile_snapshot_string_cannot_forge_a_log_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    hostile = "x\nWARNING forged entry\r" + "y" * 90
    with caplog.at_level(logging.DEBUG):
        error = _refuse(admission, HelloRequest(1, 4, hostile))
    for text in (*_warnings(caplog), str(error)):
        assert "\n" not in text
        assert "\r" not in text
        assert len(text) < 400


def test_ten_thousand_distinct_refused_snapshots_stay_bounded(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        for number in range(10_000):
            _refuse(admission, HelloRequest(1, 5, f"snap-{number}"))
    assert len(_warnings(caplog)) <= 65


def test_refusals_differing_only_past_the_cap_count_as_one_pair(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        for number in range(5):
            _refuse(admission, HelloRequest(1, 5, "s" * 64 + str(number)))
    assert len(_warnings(caplog)) == 1


def test_bogus_snapshots_do_not_use_up_the_budget_for_a_wire_skew(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        for number in range(200):
            _refuse(admission, HelloRequest(1, 4, f"bogus-{number}"))
        _refuse(admission, HelloRequest(1, 9, "snap-daemon"))
    assert len(_warnings(caplog)) == 2
    assert "wire 9" in _warnings(caplog)[-1]


def test_bogus_wire_numbers_do_not_use_up_the_budget_for_a_genuine_skew(
    caplog: pytest.LogCaptureFixture,
) -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    with caplog.at_level(logging.DEBUG):
        for wire in range(100, 300):
            _refuse(admission, HelloRequest(1, wire, "snap-daemon"))
        _refuse(admission, HelloRequest(1, 4, "other-snapshot"))
    assert len(_warnings(caplog)) == 2
    assert "other-snapshot" in _warnings(caplog)[-1]


def test_a_refused_hello_is_a_rejected_non_retryable_failure_reply() -> None:
    admission = PeerAdmission(HelloVersions(4, "snap-daemon"))
    error = _refuse(admission, HelloRequest(1, 5, "snap-client"))
    assert OperationFailure.categorize(error) == ("rejected", False)
