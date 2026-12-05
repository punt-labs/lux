"""DisplayAccessor.perf -- the library door for the Display's frame readout."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, cast

from punt_lux.client._rest_display import _DisplayRestOps
from punt_lux.client.display import DisplayAccessor, _DisplayOps
from punt_lux.client.rest_transport import HttpResponse
from punt_lux.wire.operations import OpError, Scope
from punt_lux.wire.operations.display_perf import DisplayPerf

if TYPE_CHECKING:
    from punt_lux.client.rest_http_call import HttpCall
    from punt_lux.client.rest_transport import HttpTransport

_PERF = DisplayPerf(
    window_seconds=60.0,
    frames=10,
    p50_ms=16.0,
    p95_ms=17.0,
    p99_ms=18.0,
    max_ms=19.0,
    slow_frames=0,
    fluid_threshold_ms=20.0,
    has_active_time=True,
    fluid_active_pct=100.0,
    below_active_pct=0.0,
    idle_window_pct=0.0,
    fps_per_second=[],
)


class _Ops:
    def __init__(self, result: DisplayPerf | OpError) -> None:
        self._result = result

    def get_display_perf(self) -> DisplayPerf | OpError:
        return self._result


def _accessor(ops: _Ops) -> DisplayAccessor:
    return DisplayAccessor(
        cast("_DisplayOps", object()), cast("Scope", object()), perf=ops
    )


def test_perf_returns_the_readout_the_port_gave() -> None:
    assert asyncio.run(_accessor(_Ops(_PERF)).perf()) == _PERF


def test_perf_returns_a_fault_rather_than_an_empty_readout() -> None:
    fault = OpError(code="display_unavailable", reason="down")

    assert asyncio.run(_accessor(_Ops(fault)).perf()) == fault


def test_perf_sync_is_the_port_itself() -> None:
    ops = _Ops(_PERF)

    assert _accessor(ops).perf_sync is ops


def test_text_says_there_was_no_active_time_rather_than_zero_percent_fluid() -> None:
    idle = _PERF.model_copy(update={"has_active_time": False, "idle_window_pct": 100.0})

    assert "no active frames" in idle.to_text()
    assert "0.0% fluid" not in idle.to_text()


def _older_display_reply() -> dict[str, object]:
    reply = _PERF.model_dump(mode="json")
    del reply["has_active_time"]
    return reply


def test_a_reply_missing_only_has_active_time_names_the_older_display() -> None:
    result = DisplayPerf.from_payload(_older_display_reply())

    assert isinstance(result, OpError)
    assert result.code == "fault"
    assert "older version" in result.reason
    assert "lux display restart" in result.reason


def test_a_reply_missing_another_field_is_still_the_plain_fault() -> None:
    reply = _older_display_reply()
    del reply["frames"]

    result = DisplayPerf.from_payload(reply)

    assert isinstance(result, OpError)
    assert "older version" not in result.reason
    assert "frames" in result.reason


class _FixedTransport:
    def __init__(self, response: HttpResponse) -> None:
        self._response = response

    def request(self, call: HttpCall) -> HttpResponse:
        del call
        return self._response


def test_rest_client_reads_an_older_hub_perf_reply_with_version_guidance() -> None:
    body = json.dumps(_older_display_reply()).encode()
    transport = _FixedTransport(HttpResponse(status=200, body=body))

    result = _DisplayRestOps(cast("HttpTransport", transport), {}).get_display_perf()

    assert isinstance(result, OpError)
    assert result.code == "fault"
    assert "lux display restart" in result.reason


def test_a_reply_missing_has_active_time_and_another_field_is_the_plain_fault() -> None:
    reply = _older_display_reply()
    del reply["p50_ms"]

    result = DisplayPerf.from_payload(reply)

    assert isinstance(result, OpError)
    assert "older version" not in result.reason
