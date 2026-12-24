"""Exercise the retry schedule independently of transport timing."""

from __future__ import annotations

from punt_lux.client.retry_delay import RetryDelay


def test_delay_caps_indefinitely_and_resets_after_recovery() -> None:
    schedule = RetryDelay(2, 30)
    assert [schedule.advance() for _ in range(5)] == [2, 4, 8, 16, 30]
    for _ in range(4096):
        assert schedule.advance() == 30
    schedule.reset()
    assert schedule.advance() == 2


def test_independent_listeners_do_not_share_retry_state() -> None:
    first = RetryDelay(0.1, 5)
    second = RetryDelay(0.1, 5)
    assert first.advance() == 0.1
    assert first.advance() == 0.2
    assert second.advance() == 0.1
    second.reset()
    assert first.advance() == 0.4
