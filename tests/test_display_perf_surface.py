"""``display perf`` -- one Operations facade, three surfaces, one shape.

Drives the REST route, the CLI and a direct library call against the same
facade and the same display reply, and compares what each reports. The query the
Display is asked is checked too, so a rename on either side fails here.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from punt_lux.cli.__main__ import app as cli_app
from punt_lux.operations.display_reply import DisplayErrored, DisplayReplied
from punt_lux.rest import RestSurface
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.display_perf import DisplayPerf
from tests.rest._fakes import (
    DEFAULT_IDENTITY,
    DEFAULT_IDENTITY_MODEL,
    StubPort,
    make_facade,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    import pytest

    from punt_lux.operations import Operations
    from punt_lux.operations.display_reply import DisplayReply
    from punt_lux.wire.model.client_identity import ClientIdentity

_PAYLOAD = {
    "window_seconds": 60.0,
    "frames": 3600,
    "p50_ms": 16.7,
    "p95_ms": 17.4,
    "p99_ms": 33.4,
    "max_ms": 212.0,
    "slow_frames": 4,
    "fluid_threshold_ms": 20.0,
    "has_active_time": True,
    "fluid_active_pct": 91.5,
    "below_active_pct": 8.5,
    "idle_window_pct": 40.0,
    "fps_per_second": [60, 59, 0, 30],
}
_EXPECTED = {"kind": "ok", **_PAYLOAD}


class _RecordingPort(StubPort):
    """A StubPort that remembers which display query it was asked."""

    def __init__(self, reply: DisplayReply) -> None:
        super().__init__(reply)
        self.asked: list[str] = []

    def query(self, method: str, params: Mapping[str, object]) -> DisplayReply:
        self.asked.append(method)
        return super().query(method, params)


def _facade(reply: DisplayReply | None = None) -> Operations:
    return make_facade(display_port=StubPort(reply or DisplayReplied(_PAYLOAD)))


def _cli(
    facade: Operations, monkeypatch: pytest.MonkeyPatch, *args: str
) -> tuple[int, str]:
    def connect(**_kw: object) -> Operations:
        return facade

    def resolve(override: str | None = None) -> ClientIdentity:
        del override
        return DEFAULT_IDENTITY_MODEL

    monkeypatch.setattr("punt_lux.cli.display.connect_perf", connect)
    monkeypatch.setattr("punt_lux.cli._shared.CliIdentity.resolve", resolve)
    result = CliRunner().invoke(cli_app, ["display", "perf", *args])
    return result.exit_code, result.stdout


def test_the_hub_asks_the_display_for_frame_perf() -> None:
    port = _RecordingPort(DisplayReplied(_PAYLOAD))

    make_facade(display_port=port).get_display_perf()

    assert port.asked == ["frame_perf"]


def test_library_call_returns_the_readout() -> None:
    result = _facade().get_display_perf()

    assert isinstance(result, DisplayPerf)
    assert result.model_dump(mode="json") == _EXPECTED


def test_rest_route_matches_the_library_shape() -> None:
    app = FastAPI()
    RestSurface(_facade()).mount(app)

    resp = TestClient(app).get("/display/perf", headers=DEFAULT_IDENTITY)

    assert resp.status_code == 200
    assert resp.json() == _EXPECTED


def test_cli_json_matches_the_library_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    code, out = _cli(_facade(), monkeypatch, "--json")

    assert code == 0
    assert json.loads(out) == _EXPECTED


def test_cli_text_names_the_percentiles_and_the_slow_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code, out = _cli(_facade(), monkeypatch)

    assert code == 0
    assert "p50 16.7" in out
    assert "p95 17.4" in out
    assert "p99 33.4" in out
    assert "max 212.0" in out
    assert "slow frames: 4" in out
    assert "91.5% fluid (<= 20 ms), 8.5% below" in out
    assert "window time idle: 40.0%" in out
    assert "60 59 0 30" in out


def test_a_display_that_reports_an_error_is_a_failure_not_an_empty_readout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    facade = _facade(DisplayErrored("Unknown method: frame_perf"))

    assert isinstance(facade.get_display_perf(), OpError)
    code, _ = _cli(facade, monkeypatch)
    assert code != 0


def test_a_malformed_display_reply_is_rejected() -> None:
    facade = _facade(DisplayReplied({"frames": -1}))

    assert isinstance(facade.get_display_perf(), OpError)
