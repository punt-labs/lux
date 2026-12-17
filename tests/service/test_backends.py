"""Process lookups have a fixed bounded subprocess timeout."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest

from punt_service._backends import PGREP_TIMEOUT, pgrep_pids


@pytest.mark.parametrize(
    "output,expected",
    [
        (b"502\n", {502}),
        (b"7\n502\n", {7, 502}),
        (b"", set()),
        (b"bad\n", set()),
        (b"-5\n", set()),
    ],
)
def test_pgrep_is_bounded_and_preserves_absence(
    output: bytes, expected: set[int]
) -> None:
    with patch("punt_service._backends.subprocess.run") as run:
        run.return_value.stdout = output
        assert pgrep_pids("luxd-display") == expected
    assert run.call_args.kwargs["timeout"] == PGREP_TIMEOUT


def test_pgrep_timeout_cannot_claim_process_ownership() -> None:
    with (
        patch(
            "punt_service._backends.subprocess.run",
            side_effect=subprocess.TimeoutExpired("pgrep", PGREP_TIMEOUT),
        ),
        pytest.raises(subprocess.TimeoutExpired),
    ):
        pgrep_pids("luxd-display")
