"""An ended terminal has no typing to pause, so it shows no pause line."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import Mock

import pytest

pytest.importorskip("imgui_bundle")

from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.pause_line import PauseLine
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.view import Overlay, TerminalView
from punt_lux.terminal.snapshot import encode_binary, snapshot_version, tracked_terminal
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.frames import Frame, FrameKind


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = ImVec2(800, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context()


def _session(*, ended: bool) -> RemoteSession:
    """Return a terminal older than this Display, which is therefore paused."""
    pauses = InputPauses().for_hub(HubId("hub.example.com", 1))
    session = RemoteSession("t1.1", Mock(), host="okinos", pauses=pauses)
    data = encode_binary(tracked_terminal(20, 4))
    session.request(1)
    session.attached(
        {
            "session": "t1.1",
            "position": 0,
            "cols": 20,
            "rows": 4,
            "snapshot_version": snapshot_version(),
            "format": "binary",
            "size": len(data),
            "channel": 1,
            "ended": ended,
            "exit_code": 0 if ended else None,
            "age_s": 3600.0,
        }
    )
    session.receive(Frame(1, FrameKind.SNAPSHOT, data))
    return session


def _paint_overlay(
    _view: TerminalView, _label: str, _size: ImVec2, overlay: Overlay
) -> bool:
    overlay(Mock(), Mock())
    return False


@pytest.mark.parametrize(("ended", "lines"), [(False, 1), (True, 0)])
def test_only_a_running_terminal_shows_its_pause_line(
    context: None, monkeypatch: pytest.MonkeyPatch, ended: bool, lines: int
) -> None:
    session = _session(ended=ended)
    assert session.phase is (RemotePhase.EXITED if ended else RemotePhase.READY)
    painted = Mock()
    monkeypatch.setattr(PauseLine, "paint", painted)
    monkeypatch.setattr(TerminalView, "render_in_child", _paint_overlay)
    imgui.new_frame()

    session.render_in_child("terminal", ImVec2(100, 100))

    imgui.end_frame()
    session.close()
    assert painted.call_count == lines
