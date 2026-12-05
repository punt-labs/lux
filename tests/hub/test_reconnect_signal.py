"""ReconnectSignal.interruption — a reconnect or a stop, read as one instant."""

from __future__ import annotations

from punt_lux.hub.reconnect_signal import ReconnectSignal


def test_nothing_has_interrupted_at_the_start() -> None:
    signal = ReconnectSignal()
    assert signal.interruption(signal.reconnect_generation) == "none"


def test_a_reconnect_past_the_snapshot_is_one() -> None:
    signal = ReconnectSignal()
    since = signal.reconnect_generation
    signal.reconnected()
    assert signal.interruption(since) == "reconnected"


def test_a_reconnect_before_the_snapshot_is_not() -> None:
    signal = ReconnectSignal()
    signal.reconnected()
    assert signal.interruption(signal.reconnect_generation) == "none"


def test_a_stop_is_one_whatever_the_snapshot() -> None:
    signal = ReconnectSignal()
    since = signal.reconnect_generation
    signal.request_stop()
    assert signal.interruption(since) == "stopping"


def test_a_stop_and_a_reconnect_together_are_reported_as_the_stop() -> None:
    """Both are read in one hold, and the stop wins: no second read can disagree."""
    signal = ReconnectSignal()
    since = signal.reconnect_generation
    signal.reconnected()
    signal.request_stop()
    assert signal.interruption(since) == "stopping"
