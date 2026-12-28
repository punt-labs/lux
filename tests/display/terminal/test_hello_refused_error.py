"""A refused hello tells the reader which command fixes it."""

from __future__ import annotations

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.terminal.attachment_requests import AttachmentRequests
from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.remote import STATUS_LIMIT, RemoteSession
from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.wire.stream.failure_code import FailureCode
from punt_lux.wire.stream.replies import FailureReply, ReplyCodec

# What a daemon from before the command was named sends, with the longest
# snapshot names it can quote.
_OLD_DAEMON = (
    f"wire/model/snapshot mismatch: client speaks wire 7, snapshot '{'c' * 64}', "
    f"server speaks wire 6, snapshot '{'d' * 64}'; restart client and daemon"
)


def _refused(reason: str, code: FailureCode = "rejected") -> str:
    requests = AttachmentRequests(lambda _frame: None, lambda _channel: None)
    requests.hello(1)
    with pytest.raises(HelloRefusedError) as caught:
        requests.receive(ReplyCodec.encode(FailureReply(1, reason, code)))
    return str(caught.value)


def test_an_older_daemons_refusal_leads_with_the_restart_command() -> None:
    session = RemoteSession("build-1", lambda _frame: None, host="okinos")
    session.fail(_refused(_OLD_DAEMON))
    assert len(_OLD_DAEMON) <= STATUS_LIMIT
    assert session.status.startswith("failed: Run `lux terminal restart` on ")
    assert "keep running" in session.status
    assert "server speaks wire 6" in _refused(_OLD_DAEMON)


def test_a_daemon_that_names_the_command_is_quoted_as_it_wrote() -> None:
    with pytest.raises(ValueError) as newer_daemon:
        HelloVersions(8, "s").require_peer(HelloVersions(7, "s"))
    reason = str(newer_daemon.value)
    assert _refused(reason) == reason
    assert "lux terminal restart" not in reason


def test_a_daemon_fault_is_not_blamed_on_its_version() -> None:
    assert _refused("the terminal daemon failed", "fault") == (
        "the terminal daemon failed"
    )


def test_the_status_line_wraps_inside_a_narrow_terminal_frame() -> None:
    session = RemoteSession("build-1", lambda _frame: None, host="okinos")
    session.fail(_refused(_OLD_DAEMON))
    imgui.create_context()
    try:
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.display_size = ImVec2(800, 700)
        io.delta_time = 1 / 60
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        imgui.new_frame()
        imgui.set_next_window_size(ImVec2(560, 400))
        imgui.begin("terminal window")
        room = imgui.get_content_region_avail().x
        session.render_in_child("terminal", ImVec2(0, 220))
        painted = imgui.get_item_rect_size()
        line = imgui.get_text_line_height()
        imgui.end()
        imgui.render()
    finally:
        session.close()
        imgui.destroy_context()
    assert painted.x <= room
    assert painted.y > line
