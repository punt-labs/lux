"""A program's OSC 52 writes reach the Display's clipboard, and nothing reads it."""

from __future__ import annotations

import base64
import logging
from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui

from punt_lux.display.terminal.view import TerminalView
from punt_lux.terminal.ffi import Terminal
from punt_lux.terminal.snapshot import encode_binary, restore_binary, tracked_terminal

_LIMIT = 1024 * 1024


def _osc52(data: bytes, location: bytes = b"c") -> bytes:
    return b"\x1b]52;" + location + b";" + base64.b64encode(data) + b"\x07"


def _replica_of(daemon: Terminal) -> Terminal:
    return restore_binary(encode_binary(daemon))


@pytest.fixture
def clipboard(monkeypatch: pytest.MonkeyPatch) -> Mock:
    system = Mock()
    monkeypatch.setattr(imgui, "set_clipboard_text", system.put)
    monkeypatch.setattr(imgui, "get_clipboard_text", system.get)
    return system


@pytest.fixture
def daemon() -> Iterator[Terminal]:
    term = tracked_terminal(40, 5)
    yield term
    term.close()


@pytest.fixture
def view(daemon: Terminal) -> Iterator[TerminalView]:
    """A Display replica, attached the way a snapshot attaches one."""
    view = TerminalView(40, 5)
    view.adopt(_replica_of(daemon))
    yield view
    view.close()


@pytest.mark.parametrize("location", [b"c", b"p", b"s", b""])
def test_a_write_to_any_location_reaches_the_clipboard(
    view: TerminalView, clipboard: Mock, location: bytes
) -> None:
    view.feed(_osc52("grüße".encode(), location))
    clipboard.put.assert_called_once_with("grüße")


def test_a_write_split_across_frames_arrives_once(
    view: TerminalView, clipboard: Mock
) -> None:
    sequence = _osc52(b"split")
    view.feed(sequence[:9])
    view.feed(sequence[9:])
    clipboard.put.assert_called_once_with("split")


def test_a_replaced_replica_still_writes(
    view: TerminalView, daemon: Terminal, clipboard: Mock
) -> None:
    view.adopt(_replica_of(daemon))
    view.feed(_osc52(b"again"))
    clipboard.put.assert_called_once_with("again")


def test_the_daemon_terminal_does_not_act(daemon: Terminal, clipboard: Mock) -> None:
    daemon.feed(_osc52(b"daemon"))
    clipboard.put.assert_not_called()


def test_attaching_replays_no_old_write(daemon: Terminal, clipboard: Mock) -> None:
    daemon.feed(_osc52(b"old") + b"after")
    view = TerminalView(40, 5)
    view.adopt(_replica_of(daemon))
    view.close()
    clipboard.put.assert_not_called()


def test_a_write_cut_by_the_snapshot_completes_once(
    daemon: Terminal, clipboard: Mock
) -> None:
    sequence = _osc52(b"straddle")
    daemon.feed(sequence[:9])
    view = TerminalView(40, 5)
    view.adopt(_replica_of(daemon))
    view.feed(sequence[9:])
    view.close()
    clipboard.put.assert_called_once_with("straddle")


@pytest.mark.parametrize("query", [b"\x1b]52;c;?\x07", b"\x1b]52;p;?\x07"])
@pytest.mark.parametrize("is_replica", [True, False], ids=["replica", "local"])
def test_a_read_request_gets_no_clipboard_text(
    view: TerminalView, clipboard: Mock, query: bytes, *, is_replica: bool
) -> None:
    """A local terminal answers queries, so silence there is the refusal."""
    clipboard.get.return_value = "secret"
    asked = view if is_replica else TerminalView(40, 5)
    sent: list[bytes] = []
    asked.on_input = sent.append
    asked.feed(query)
    if asked is not view:
        asked.close()
    assert (sent, clipboard.get.call_count) == ([], 0)


def test_a_write_at_the_limit_is_accepted(view: TerminalView, clipboard: Mock) -> None:
    view.feed(_osc52(b"x" * _LIMIT))
    clipboard.put.assert_called_once_with("x" * _LIMIT)


@pytest.mark.parametrize(
    "refused",
    [
        _osc52(b"x" * (_LIMIT + 1)),
        _osc52(b"x" * (8 * _LIMIT)),
        _osc52(b"\xff\xfe binary"),
        _osc52(b"nul\x00inside"),
        _osc52(b""),
        b"\x1b]52;c;!!!not base64!!!\x07",
    ],
    ids=["over", "far-over", "not-utf8", "nul", "empty", "not-base64"],
)
def test_a_refused_write_changes_nothing_and_the_terminal_carries_on(
    view: TerminalView, clipboard: Mock, refused: bytes
) -> None:
    view.feed(refused + b"carries on")
    assert (clipboard.put.call_count, view.term.text()) == (0, "carries on")


def test_a_failing_clipboard_is_logged_without_the_text(
    view: TerminalView, clipboard: Mock, caplog: pytest.LogCaptureFixture
) -> None:
    clipboard.put.side_effect = RuntimeError("secret")
    with caplog.at_level(logging.DEBUG):
        view.feed(_osc52(b"secret") + b"carries on")
    assert "clipboard" in caplog.text
    assert "secret" not in caplog.text
    assert view.term.text() == "carries on"
