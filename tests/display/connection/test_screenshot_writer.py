"""ScreenshotWriter -- the PNG is encoded and written on its own worker."""

from __future__ import annotations

import stat
import threading
from typing import TYPE_CHECKING
from unittest.mock import patch

from PIL import Image

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.outbound import Reply
from punt_lux.display.connection.raw_frame import RawFrame
from punt_lux.display.connection.screenshot_captured import ScreenshotCaptured
from punt_lux.display.connection.screenshot_writer import ScreenshotWriter
from punt_lux.wire.model import QueryResponse

if TYPE_CHECKING:
    from pathlib import Path
    from typing import BinaryIO

    from punt_lux.display.connection.outbound import Outbound
    from punt_lux.display.display_log import ErrorSeverity

_A = ClientGeneration(1)
_RED, _BLUE = bytes([255, 0, 0, 255]), bytes([0, 0, 255, 255])

type _Recorded = tuple[ErrorSeverity, str, str]


def _captured(directory: Path) -> ScreenshotCaptured:
    # glReadPixels delivers the bottom row first: blue is the bottom, red the top.
    bottom, top = _BLUE * 4, _RED * 4
    return ScreenshotCaptured(_A, RawFrame(4, 2, bottom + top), directory)


def _writer() -> tuple[ScreenshotWriter, list[Outbound], list[_Recorded]]:
    posted: list[Outbound] = []
    recorded: list[_Recorded] = []

    def record(severity: ErrorSeverity, message: str, context: str) -> None:
        recorded.append((severity, message, context))

    return ScreenshotWriter(posted.append, record), posted, recorded


def _response(posted: list[Outbound]) -> QueryResponse:
    ((reply,),) = [(p,) for p in posted]
    assert isinstance(reply, Reply)
    assert reply.generation is _A
    assert isinstance(reply.message, QueryResponse)
    return reply.message


def test_the_png_is_written_top_row_first_and_the_requester_answered(
    tmp_path: Path,
) -> None:
    writer, posted, _ = _writer()

    writer.submit(_captured(tmp_path / "shots"))
    writer.close()

    response = _response(posted)
    assert response.error is None
    with Image.open(response.result["path"]) as shot:
        assert shot.size == (4, 2)
        assert shot.convert("RGBA").getpixel((0, 0)) == (255, 0, 0, 255)
        assert shot.convert("RGBA").getpixel((0, 1)) == (0, 0, 255, 255)


def test_the_encode_runs_on_the_writers_own_thread(tmp_path: Path) -> None:
    writer, posted, _ = _writer()
    seen: list[int] = []
    real = RawFrame.write_png

    def spy(frame: RawFrame, file: BinaryIO) -> None:
        seen.append(threading.get_ident())
        real(frame, file)

    with patch.object(RawFrame, "write_png", spy):
        writer.submit(_captured(tmp_path / "shots"))
        writer.close()

    assert seen
    assert seen != [threading.get_ident()]
    assert len(posted) == 1


def test_the_png_lands_in_the_displays_own_directory_owner_only(
    tmp_path: Path,
) -> None:
    writer, posted, _ = _writer()

    writer.submit(_captured(tmp_path / "shots"))
    writer.close()

    path = tmp_path / "shots" / _response(posted).result["path"].rsplit("/", 1)[1]
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_directory_this_process_does_not_own_is_refused(tmp_path: Path) -> None:
    (tmp_path / "shots").mkdir(mode=0o777)
    writer, posted, recorded = _writer()

    with patch("punt_lux.display.connection.screenshot_writer.os.getuid", lambda: -1):
        writer.submit(_captured(tmp_path / "shots"))
        writer.close()

    response = _response(posted)
    assert response.error is not None
    assert "not owned" in response.error
    assert recorded == [("error", response.error, "screenshot")]
    assert list((tmp_path / "shots").iterdir()) == []
