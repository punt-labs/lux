"""ScreenshotQueue -- one capture per frame, read before the swap, written elsewhere."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from OpenGL.error import GLError

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.raw_frame import RawFrame, RoomFrame
from punt_lux.display.framebuffer_capture import FramebufferCapture
from punt_lux.display.screenshot_queue import ScreenshotQueue
from punt_lux.wire.model import QueryRequest

if TYPE_CHECKING:
    from punt_lux.display.display_log import ErrorSeverity

_A = ClientGeneration(1)
_B = ClientGeneration(2)
_READ = "punt_lux.display.framebuffer_capture.FramebufferCapture.read_frame"
# The first call a read makes, so a failure here runs the real error handling.
_GL_STATE = "punt_lux.display.framebuffer_capture.imgui.get_io"

type _Recorded = tuple[ErrorSeverity, str, str]


def _asked(number: int = 1) -> QueryRequest:
    return QueryRequest(id=number, method="screenshot", params={"room_id": "blue"})


@pytest.mark.parametrize(
    "params", [{}, {"room_id": ""}, {"room_id": 1}, {"room_id": "blue", "whole": True}]
)
def test_no_unscoped_or_override_request_reads_pixels(
    params: dict[str, object],
) -> None:
    queue, handoff, _ = _queue()
    queue.request(_A, QueryRequest(id=7, method="screenshot", params=params))
    with patch(_READ) as read:
        queue.before_swap()
    read.assert_not_called()
    handoff.post_screenshot.assert_not_called()
    reply = handoff.reply.call_args.args[1]
    assert reply.id == 7 and reply.error and not reply.result


def _frame() -> RawFrame:
    return RawFrame(4, 2, bytes([255, 0, 0, 255]) * 8)


def _queue() -> tuple[ScreenshotQueue, MagicMock, list[_Recorded]]:
    handoff = MagicMock()
    recorded: list[_Recorded] = []

    def record(severity: ErrorSeverity, message: str, context: str) -> None:
        recorded.append((severity, message, context))

    def capture(ident: str) -> RoomFrame:
        assert ident == "blue"
        return FramebufferCapture.read_frame().labelled(1, "Blue")

    return ScreenshotQueue(record, handoff, capture), handoff, recorded


def test_nothing_is_read_or_posted_while_nobody_waits() -> None:
    queue, handoff, _ = _queue()
    with patch(_READ) as read:
        queue.before_swap()

    read.assert_not_called()
    handoff.post_screenshot.assert_not_called()
    handoff.reply.assert_not_called()


def test_the_frame_is_read_before_the_swap_and_handed_off_unencoded() -> None:
    queue, handoff, _ = _queue()
    queue.request(_A, _asked())
    frame = _frame()

    with patch(_READ, return_value=frame) as read:
        queue.before_swap()

    read.assert_called_once()
    handoff.post_screenshot.assert_called_once_with(
        _A, _asked(), frame.labelled(1, "Blue")
    )
    handoff.reply.assert_not_called()


def test_the_queue_has_nothing_to_do_after_the_swap() -> None:
    assert not hasattr(ScreenshotQueue, "after_swap")


def test_departure_cancels_only_the_matching_generation() -> None:
    queue, handoff, _ = _queue()
    queue.request(_A, _asked())
    queue.departed(_A)
    queue.request(_B, _asked(2))
    queue.departed(_A)
    with patch(_READ, return_value=_frame()):
        queue.before_swap()
    handoff.post_screenshot.assert_called_once_with(
        _B, _asked(2), _frame().labelled(1, "Blue")
    )
    handoff.reply.assert_not_called()


def test_a_read_that_fails_is_answered_at_once() -> None:
    queue, handoff, recorded = _queue()
    queue.request(_A, _asked(4))

    with patch(_GL_STATE, side_effect=RuntimeError("no GL context")):
        queue.before_swap()

    ((sock, reply),) = [tuple(c.args) for c in handoff.reply.call_args_list]
    assert sock is _A
    said = "the screen could not be read (RuntimeError)"
    assert (reply.id, reply.error) == (4, said)
    assert recorded == [("error", said, "screenshot")]
    handoff.post_screenshot.assert_not_called()


@pytest.mark.parametrize(
    ("failure", "said"),
    [
        (
            GLError(err=1282, description="PIXELS"),
            "the screen could not be read (GLError 1282)",
        ),
        (MemoryError(), "the screen could not be read (MemoryError)"),
    ],
)
def test_a_failed_read_never_repeats_what_the_error_held(
    failure: Exception, said: str, caplog: pytest.LogCaptureFixture
) -> None:
    queue, handoff, recorded = _queue()
    queue.request(_A, _asked())

    with patch(_GL_STATE, side_effect=failure):
        queue.before_swap()

    ((_, reply),) = [tuple(c.args) for c in handoff.reply.call_args_list]
    assert reply.error == said
    assert recorded == [("error", said, "screenshot")]
    assert "PIXELS" not in caplog.text
    assert "Traceback" not in caplog.text


def test_a_request_arriving_after_the_read_waits_for_the_next_frame() -> None:
    queue, handoff, _ = _queue()
    queue.request(_A, _asked())
    with patch(_READ, return_value=_frame()) as read:
        queue.before_swap()
        queue.request(_B, _asked())
        assert handoff.post_screenshot.call_count == 1

        queue.before_swap()
        assert read.call_count == 2
    assert [c.args[0] for c in handoff.post_screenshot.call_args_list] == [_A, _B]


def test_another_connections_request_while_one_waits_is_refused_at_once() -> None:
    queue, handoff, _ = _queue()
    queue.request(_A, _asked())

    queue.request(_B, _asked(9))

    ((sock, busy),) = [tuple(c.args) for c in handoff.reply.call_args_list]
    assert sock is _B
    assert busy.id == 9
    assert busy.error is not None


def test_a_second_request_from_the_waiting_connection_takes_its_place() -> None:
    queue, handoff, _ = _queue()
    frame = _frame()
    queue.request(_A, _asked(1))

    queue.request(_A, _asked(2))
    with patch(_READ, return_value=frame):
        queue.before_swap()

    handoff.reply.assert_not_called()
    handoff.post_screenshot.assert_called_once_with(
        _A, _asked(2), frame.labelled(1, "Blue")
    )
