"""The stop signals are held pending inside the block and delivered when it ends."""

from __future__ import annotations

import signal
from typing import TYPE_CHECKING

import pytest

from punt_lux.pty.stop_signals import StopSignals

if TYPE_CHECKING:
    from types import FrameType


def test_a_stop_signal_waits_for_the_block_to_end_then_runs_the_handler() -> None:
    seen: list[int] = []

    def handler(number: int, _frame: FrameType | None) -> None:
        seen.append(number)

    previous = signal.signal(signal.SIGTERM, handler)
    try:
        with StopSignals.held():
            signal.raise_signal(signal.SIGTERM)
            assert seen == []  # pending, not delivered
            assert signal.SIGTERM in signal.sigpending()
        assert seen == [signal.SIGTERM]
    finally:
        signal.signal(signal.SIGTERM, previous)


def test_the_signal_mask_is_restored_when_the_block_raises() -> None:
    before = signal.pthread_sigmask(signal.SIG_BLOCK, set())
    with pytest.raises(RuntimeError, match="boom"), StopSignals.held():
        raise RuntimeError("boom")
    assert signal.pthread_sigmask(signal.SIG_BLOCK, set()) == before
