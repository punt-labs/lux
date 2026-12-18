"""Per-attempt process queries and diagnostics share one hard deadline."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.service import DISPLAY_SPEC
from punt_lux.service._display_restart_attempt import ReadinessError, RestartAttempt
from punt_lux.service._display_restart_scope import (
    DisplayRestartScope,
    _ProbeConnected,
    _ProbePending,
)
from tests.service._pid_records import SERVICE_PID, display_process


@pytest.mark.parametrize("remaining,queries", [(1, 0), (2, 1)])
def test_query_starts_only_if_the_fixed_timeout_fits(
    remaining: int,
    queries: int,
) -> None:
    with (
        patch("punt_lux.service._readiness_http.time.monotonic") as clock,
        patch(SERVICE_PID, return_value=502) as lookup,
    ):
        clock.return_value = 0
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, display_process()), MagicMock()
        )
        assert scope.before == 501
        clock.return_value = 30 - remaining
        if queries:
            assert scope.pid((None, False)) == 502
        else:
            assert scope.pid((None, False)) is None
        assert lookup.call_count == queries


@pytest.mark.parametrize("elapsed", [28.5, 29.5, 30])
def test_known_candidate_skips_lookup_but_never_the_deadline(elapsed: float) -> None:
    with (
        patch("punt_lux.service._readiness_http.time.monotonic") as clock,
        patch(SERVICE_PID) as lookup,
    ):
        clock.return_value = 0
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, display_process()), MagicMock()
        )
        clock.return_value = elapsed
        if elapsed < 30:
            assert scope.pid((502, True)) == 502
        else:
            with pytest.raises(ReadinessError, match="within 30s"):
                scope.pid((502, True))
        lookup.assert_not_called()


@pytest.mark.parametrize("status", [503, 504, 500])
def test_http_status_errors_remain_pending_until_the_deadline(status: int) -> None:
    with (
        patch("punt_lux.service._readiness_http.time.monotonic") as clock,
        patch(
            "punt_lux.service._hub_display_probe.HubDisplayProbe.connected",
            side_effect=ConnectionError(f"Hub Display probe returned HTTP {status}"),
        ),
    ):
        clock.return_value = 0
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, display_process()), MagicMock()
        )
        assert scope.connected(502, stabilizing=False) == _ProbePending(
            f"last Hub transport error: Hub Display probe returned HTTP {status}"
        )
        clock.return_value = 30
        with pytest.raises(ReadinessError) as failure:
            scope.remaining(stabilizing=False)
        assert str(failure.value).split("\n")[0] == (
            "display did not come back within 30s: "
            "never connected to Hub with the new PID; "
            f"last Hub transport error: Hub Display probe returned HTTP {status}"
        )


def test_a_transport_error_the_hub_recovered_from_is_not_blamed_at_timeout() -> None:
    with (
        patch("punt_lux.service._readiness_http.time.monotonic") as clock,
        patch(
            "punt_lux.service._hub_display_probe.HubDisplayProbe.connected",
            side_effect=[TimeoutError("timed out"), "hub-dial"],
        ),
    ):
        clock.return_value = 0
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, display_process()), MagicMock()
        )
        scope.connected(502, stabilizing=False)
        assert scope.connected(502, stabilizing=False) == _ProbeConnected("hub-dial")
        clock.return_value = 30
        with pytest.raises(ReadinessError) as failure:
            scope.remaining(stabilizing=True)
    assert str(failure.value).split("\n")[0] == (
        "display did not come back within 30s: "
        "did not complete the Hub connection stability window"
    )


@pytest.mark.parametrize("identity", [None, "", "hub-dial"])
def test_connected_result_distinguishes_waiting_from_a_pinned_dial(
    identity: str | None,
) -> None:
    with patch(
        "punt_lux.service._hub_display_probe.HubDisplayProbe.connected",
        return_value=identity,
    ):
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, display_process()), MagicMock()
        )
        result = scope.connected(502, stabilizing=False)
    assert result == (
        _ProbeConnected(identity)
        if identity
        else _ProbePending("never connected to Hub with the new PID")
    )
    assert not hasattr(result, "__dict__")
    with pytest.raises(FrozenInstanceError):
        setattr(result, next(iter(result.__dataclass_fields__)), "replacement")


def test_each_hub_probe_outlasts_a_hidden_display_frame() -> None:
    """A hidden Display paints, and so answers the Hub, about once a second.

    A probe that gives up sooner fails every time while the window is hidden,
    and the restart reports a Display that came back as one that did not.
    """
    hidden_frame_seconds = 1.0
    with patch("punt_lux.service._display_restart_scope.HubDisplayProbe") as probe:
        probe.return_value.connected.return_value = "hub-dial"
        scope = DisplayRestartScope(
            RestartAttempt(DISPLAY_SPEC, 501, 0, 30, display_process()), MagicMock()
        )
        scope.connected(502, stabilizing=False)
    (_pid, budget), _ = probe.call_args
    assert budget >= 2 * hidden_frame_seconds
