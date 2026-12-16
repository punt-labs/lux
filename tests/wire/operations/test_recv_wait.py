"""RecvWait -- the validated wait budget of one ``topic_recv``."""

from __future__ import annotations

import math

import pytest

from punt_lux.wire.operations.recv_wait import RecvWait


@pytest.mark.parametrize("seconds", [0, 0.0, 0.5, 60, 60.0])
def test_in_range_values_are_accepted(seconds: float) -> None:
    assert RecvWait(seconds).seconds == float(seconds)


def test_default_is_a_poll() -> None:
    assert RecvWait().seconds == 0.0


@pytest.mark.parametrize("seconds", [-1.0, -0.001, 60.001, 61, math.nan, math.inf])
def test_out_of_range_values_are_refused_naming_the_parameter(seconds: float) -> None:
    with pytest.raises(ValueError, match="timeout_seconds"):
        RecvWait(seconds)


def test_equal_budgets_are_equal_and_hash_alike() -> None:
    assert RecvWait(3) == RecvWait(3.0)
    assert hash(RecvWait(3)) == hash(RecvWait(3.0))
    assert RecvWait(3) != RecvWait(4)
