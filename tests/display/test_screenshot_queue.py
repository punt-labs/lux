"""ScreenshotQueue -- one capture per frame, read before the swap, written elsewhere."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.screenshot_queue import ScreenshotQueue

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.display_log import ErrorSeverity

_A = ClientGeneration(1)
_B = ClientGeneration(2)
_READ = "punt_lux.display.screenshot_queue.FramebufferCapture.read_frame"

type _Recorded = tuple[ErrorSeverity, str, str]


def _frame() -> RawFrame:
    return RawFrame(4, 2, bytes([255, 0, 0, 255]) * 8)


def _queue(tmp_path: Path) -> tuple[ScreenshotQueue, MagicMock, list[_Recorded]]:
    handoff = MagicMock()
    recorded: list[_Recorded] = []

    def record(severity: ErrorSeverity, message: str, context: str) -> None:
        recorded.append((severity, message, context))

    return ScreenshotQueue(record, handoff, tmp_path / "shots"), handoff, recorded


def test_nothing_is_read_or_posted_while_nobody_waits(tmp_path: Path) -> None:
    queue, handoff, _ = _queue(tmp_path)
    with patch(_READ) as read:
        queue.before_swap()

    read.assert_not_called()
    handoff.post_screenshot.assert_not_called()
    handoff.reply.assert_not_called()


def test_the_frame_is_read_before_the_swap_and_handed_off_unencoded(
    tmp_path: Path,
) -> None:
    queue, handoff, _ = _queue(tmp_path)
    queue.request(_A)
    frame = _frame()

    with patch(_READ, return_value=frame) as read:
        queue.before_swap()

    read.assert_called_once()
    handoff.post_screenshot.assert_called_once_with(_A, frame, tmp_path / "shots")
    handoff.reply.assert_not_called()


def test_the_queue_has_nothing_to_do_after_the_swap() -> None:
    assert not hasattr(ScreenshotQueue, "after_swap")


def test_a_read_that_fails_is_answered_at_once(tmp_path: Path) -> None:
    queue, handoff, recorded = _queue(tmp_path)
    queue.request(_A)

    with patch(_READ, side_effect=RuntimeError("no GL context")):
        queue.before_swap()

    ((sock, reply),) = [tuple(c.args) for c in handoff.reply.call_args_list]
    assert sock is _A
    assert reply.error == "no GL context"
    assert recorded == [("error", "no GL context", "screenshot")]
    handoff.post_screenshot.assert_not_called()


def test_a_request_arriving_after_the_read_waits_for_the_next_frame(
    tmp_path: Path,
) -> None:
    queue, handoff, _ = _queue(tmp_path)
    queue.request(_A)
    with patch(_READ, return_value=_frame()) as read:
        queue.before_swap()
        queue.request(_B)
        assert handoff.post_screenshot.call_count == 1

        queue.before_swap()
        assert read.call_count == 2
    assert [c.args[0] for c in handoff.post_screenshot.call_args_list] == [_A, _B]


def test_a_second_request_while_one_waits_is_refused_at_once(tmp_path: Path) -> None:
    queue, handoff, _ = _queue(tmp_path)
    queue.request(_A)

    queue.request(_B)

    ((sock, busy),) = [tuple(c.args) for c in handoff.reply.call_args_list]
    assert sock is _B
    assert busy.error is not None
