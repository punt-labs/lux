"""HelloVersions is the value both terminal peers build and compare."""

from __future__ import annotations

import pytest

from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest


def test_current_is_this_builds_wire_and_snapshot_version() -> None:
    assert HelloVersions.current() == HelloVersions(WIRE_VERSION, snapshot_version())


def test_hello_round_trips_through_a_request() -> None:
    versions = HelloVersions(5, "snap-x")
    request = versions.hello(7)
    assert request == HelloRequest(7, 5, "snap-x")
    assert HelloVersions.of_hello(request) == versions


def test_versions_differing_in_either_field_are_unequal() -> None:
    base = HelloVersions(5, "snap-x")
    assert base != HelloVersions(4, "snap-x")
    assert base != HelloVersions(5, "snap-y")


def test_str_names_both_versions() -> None:
    assert (
        str(HelloVersions(5, "pyghostty-0.1.4")) == "wire 5, snapshot pyghostty-0.1.4"
    )


def test_require_peer_accepts_equal_versions() -> None:
    HelloVersions(5, "snap-x").require_peer(HelloVersions(5, "snap-x"))


def test_require_peer_refuses_other_versions() -> None:
    with pytest.raises(ValueError, match="mismatch"):
        HelloVersions(5, "snap-x").require_peer(HelloVersions(4, "snap-x"))
