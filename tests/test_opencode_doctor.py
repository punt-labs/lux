"""The OpenCode check waits for a host that is still loading its plugins."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

from punt_lux.service.opencode_doctor import OpenCodeDoctor

if TYPE_CHECKING:
    import pytest


class SlowHost:
    """An OpenCode whose plugin and MCP server come up some seconds after start."""

    def __init__(self, *, plugin_at: float, mcp_at: float) -> None:
        self.now = 0.0
        self.plugin_at = plugin_at
        self.mcp_at = mcp_at

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def run(self, _binary: str, args: list[str], payload: str = "") -> str:
        if payload:
            self.registry = json.loads(payload)
            return "ok probed"
        if args[0] == "--version":
            return "2.6.7"
        self.now += 0.5  # each call starts a new opencode process
        if args[1] == "plugin.list":
            status = "active" if self.now >= self.plugin_at else "pending"
            return json.dumps({"data": [{"id": "lux", "state": {"status": status}}]})
        if args[1] == "mcp.list":
            status = "connected" if self.now >= self.mcp_at else "pending"
            return json.dumps({"data": [{"name": "lux", "status": {"status": status}}]})
        return "[]"

    def status(self, operation: str, field: str) -> str:
        return str(json.loads(self.registry[operation])["data"][0][field]["status"])


def _ignore(symbol: str, message: str, *, required: bool = True) -> None:
    """Take a check's outcome; these tests read the registry instead."""


def _probe(monkeypatch: pytest.MonkeyPatch, host: SlowHost) -> None:
    monkeypatch.setattr(time, "monotonic", lambda: host.now)
    monkeypatch.setattr(time, "sleep", host.sleep)
    monkeypatch.setattr(OpenCodeDoctor, "_run", staticmethod(host.run))
    OpenCodeDoctor(_ignore)._probe("/node", "/opencode")


def test_the_check_waits_for_a_host_that_has_just_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Timings of a real failed install: the MCP server connected after 34 s.
    host = SlowHost(plugin_at=12, mcp_at=34)
    _probe(monkeypatch, host)

    assert host.status("plugin.list", "state") == "active"
    assert host.status("mcp.list", "status") == "connected"


def test_a_slow_plugin_does_not_use_up_the_wait_for_its_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = SlowHost(plugin_at=55, mcp_at=70)
    _probe(monkeypatch, host)

    assert host.status("mcp.list", "status") == "connected"


def test_a_host_that_never_finishes_loading_is_reported_within_minutes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = SlowHost(plugin_at=1e9, mcp_at=1e9)
    _probe(monkeypatch, host)

    assert host.status("plugin.list", "state") == "pending"
    assert host.now <= 130


def test_a_ready_host_is_not_kept_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    host = SlowHost(plugin_at=0, mcp_at=0)
    _probe(monkeypatch, host)

    assert host.now < 5
