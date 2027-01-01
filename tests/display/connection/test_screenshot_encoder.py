"""ScreenshotEncoder -- the PNG is encoded on its own worker and sent back."""

from __future__ import annotations

import hashlib
import io
import threading
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from PIL import Image

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.outbound import Reply
from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured
from punt_lux.display.connection.screenshot_encoder import ScreenshotEncoder
from punt_lux.wire.model import QueryRequest, QueryResponse
from punt_lux.wire.operations.display_probe import Screenshot

if TYPE_CHECKING:
    from punt_lux.display.connection.outbound import Outbound
    from punt_lux.display.display_log import ErrorSeverity

_A = ClientGeneration(1)
_ASKED = QueryRequest(id=6, method="screenshot")
_RED, _BLUE = bytes([255, 0, 0, 255]), bytes([0, 0, 255, 255])

type _Recorded = tuple[ErrorSeverity, str, str]


def _captured() -> ScreenshotCaptured:
    # glReadPixels delivers the bottom row first: blue is the bottom, red the top.
    return ScreenshotCaptured(
        _A, _ASKED, RawFrame(4, 2, _BLUE * 4 + _RED * 4).labelled(1, "Blue")
    )


def _noise(width: int, height: int) -> RawFrame:
    return RawFrame(
        width, height, hashlib.shake_256(b"noise").digest(width * height * 4)
    )


def _encoder() -> tuple[ScreenshotEncoder, list[Outbound], list[_Recorded]]:
    posted: list[Outbound] = []
    recorded: list[_Recorded] = []

    def record(severity: ErrorSeverity, message: str, context: str) -> None:
        recorded.append((severity, message, context))

    return ScreenshotEncoder(posted.append, record), posted, recorded


def _response(posted: list[Outbound]) -> QueryResponse:
    (reply,) = posted
    assert isinstance(reply, Reply)
    assert reply.generation is _A
    assert isinstance(reply.message, QueryResponse)
    return reply.message


def test_the_requester_is_sent_the_png_top_row_first() -> None:
    encoder, posted, _ = _encoder()

    encoder.submit(_captured())
    encoder.close()

    response = _response(posted)
    assert (response.id, response.error) == (6, None)
    assert (response.result["room_number"], response.result["room_name"]) == (1, "Blue")
    shot = Screenshot.model_validate(response.result)
    with Image.open(io.BytesIO(shot.data)) as image:
        rgba = image.convert("RGBA")
        assert rgba.size == (4, 2)
        assert rgba.getpixel((0, 0)) == (255, 0, 0, 255)
        assert rgba.getpixel((0, 1)) == (0, 0, 255, 255)


def test_the_encode_runs_on_the_encoders_own_thread() -> None:
    encoder, posted, _ = _encoder()
    seen: list[int] = []
    real = RawFrame.screenshot

    def spy(frame: RawFrame) -> Screenshot:
        seen.append(threading.get_ident())
        return real(frame)

    with patch.object(RawFrame, "screenshot", spy):
        encoder.submit(_captured())
        encoder.close()

    assert seen
    assert seen != [threading.get_ident()]
    assert len(posted) == 1


def test_a_frame_that_cannot_be_encoded_is_answered_with_its_error() -> None:
    encoder, posted, recorded = _encoder()

    encoder.submit(
        ScreenshotCaptured(_A, _ASKED, RawFrame(4, 2, b"short").labelled(1, "Blue"))
    )
    encoder.close()

    response = _response(posted)
    assert response.id == 6
    assert response.error is not None
    assert recorded == [("error", response.error, "screenshot")]


def test_a_screen_over_the_limit_is_shrunk_whole_and_says_so() -> None:
    shot = _noise(400, 200).screenshot(limit=40_000)

    assert len(shot.png) <= 40_000
    assert (shot.captured_width, shot.captured_height) == (400, 200)
    assert shot.width < 400
    assert abs(shot.width / shot.height - 2.0) < 0.05
    assert shot.caption == (
        f"Lux, {shot.width} x {shot.height}, shrunk from 400 x 200 to fit"
    )


def test_a_limit_no_picture_fits_is_refused() -> None:
    with pytest.raises(ValueError, match="fits in 10 bytes"):
        _noise(8, 8).screenshot(limit=10)


def test_neither_repr_nor_a_rejection_quotes_the_picture() -> None:
    shot = _noise(8, 8).screenshot()
    payload = shot.model_dump()

    with pytest.raises(ValueError, match="PNG") as refused:
        Screenshot.model_validate({**payload, "width": 9})

    assert shot.png[:16] not in repr(shot)
    assert shot.png[:16] not in str(refused.value)


def test_an_error_with_no_text_is_still_an_error() -> None:
    encoder, posted, recorded = _encoder()

    with patch.object(RawFrame, "screenshot", side_effect=MemoryError()):
        encoder.submit(_captured())
        encoder.close()

    assert _response(posted).error == "MemoryError"
    assert recorded == [("error", "MemoryError", "screenshot")]


def test_encoder_errors_never_disclose_pixels(caplog: pytest.LogCaptureFixture) -> None:
    encoder, posted, recorded = _encoder()
    with patch.object(RawFrame, "screenshot", side_effect=ValueError("private pixels")):
        encoder.submit(_captured())
        encoder.close()
    assert _response(posted).error == "ValueError"
    assert "private pixels" not in caplog.text
    assert recorded == [("error", "ValueError", "screenshot")]


@pytest.mark.parametrize(
    "side", ["width", "height", "captured_width", "captured_height"]
)
def test_a_size_no_png_can_have_is_refused_by_validation(side: str) -> None:
    payload = _noise(8, 8).screenshot().model_dump()

    with pytest.raises(ValueError, match="less than"):
        Screenshot.model_validate({**payload, side: 2**32})
