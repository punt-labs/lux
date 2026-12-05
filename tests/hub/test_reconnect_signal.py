"""ReconnectSignal.advanced_or_stopping — a reconnect or a stop, read as one instant."""

from __future__ import annotations

from punt_lux.hub.reconnect_signal import ReconnectSignal


def test_nothing_has_advanced_or_stopped_at_the_start() -> None:
    signal = ReconnectSignal()
    assert signal.advanced_or_stopping(signal.reconnect_generation) is False


def test_a_reconnect_past_the_snapshot_counts() -> None:
    signal = ReconnectSignal()
    since = signal.reconnect_generation
    signal.reconnected()
    assert signal.advanced_or_stopping(since) is True


def test_a_reconnect_before_the_snapshot_does_not() -> None:
    signal = ReconnectSignal()
    signal.reconnected()
    assert signal.advanced_or_stopping(signal.reconnect_generation) is False


def test_a_stop_counts_whatever_the_snapshot() -> None:
    signal = ReconnectSignal()
    since = signal.reconnect_generation
    signal.request_stop()
    assert signal.advanced_or_stopping(since) is True
