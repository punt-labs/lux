"""HelloVersions is the value both terminal peers build and compare."""

from __future__ import annotations

import pytest

from punt_lux.kernel.peer_text import PeerText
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


def test_reply_announces_both_versions() -> None:
    assert HelloVersions(5, "snap-x").reply() == {
        "version": 5,
        "snapshot_version": "snap-x",
    }


def test_quoted_escapes_control_characters_and_caps_the_snapshot() -> None:
    shown = HelloVersions(5, "a\nb\r" + "z" * 500).quoted()
    assert "\n" not in shown
    assert "\r" not in shown
    assert len(shown) < 100


def test_refusal_names_client_and_server() -> None:
    mine = HelloVersions(5, "snap-x")
    with pytest.raises(ValueError) as caught:
        mine.require_peer(HelloVersions(4, "snap-y"))
    assert (
        "client speaks wire 4, snapshot 'snap-y', "
        "server speaks wire 5, snapshot 'snap-x'"
    ) in str(caught.value)


def test_quoted_escapes_a_quote_so_text_cannot_close_the_quoted_field() -> None:
    shown = HelloVersions(4, "x', server speaks wire 4, snapshot 'snap").quoted()
    assert shown == "wire 4, snapshot 'x\\', server speaks wire 4, snapshot \\'snap'"


def test_a_normal_refusal_reads_with_plain_quotes_after_line_clipping() -> None:
    mine = HelloVersions(4, "snap-daemon")
    with pytest.raises(ValueError) as caught:
        mine.require_peer(HelloVersions(5, "snap-client"))
    shown = PeerText(str(caught.value)).line(300)
    assert "snapshot 'snap-daemon'" in shown
    assert shown.startswith("Run `lux terminal restart` ")


def test_a_refusal_names_the_restart_command_of_the_older_side() -> None:
    daemon = HelloVersions(7, "snap-x")
    with pytest.raises(ValueError) as older_daemon:
        daemon.require_peer(HelloVersions(8, "snap-x"))
    with pytest.raises(ValueError) as older_display:
        daemon.require_peer(HelloVersions(6, "snap-x"))
    assert "lux display restart" not in str(older_daemon.value)
    assert str(older_daemon.value).startswith("Run `lux terminal restart` ")
    assert "lux terminal restart" not in str(older_display.value)
    assert str(older_display.value).startswith("Run `lux display restart` ")


def test_a_snapshot_refusal_names_both_commands_because_neither_side_is_known() -> None:
    with pytest.raises(ValueError) as caught:
        HelloVersions(7, "snap-x").require_peer(HelloVersions(7, "snap-y"))
    shown = PeerText(str(caught.value)).line(300)
    assert "`lux terminal restart`" in shown
    assert "`lux display restart`" in shown
