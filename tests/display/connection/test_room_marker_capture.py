"""Tests that RoomMarkers reads real RawFrame screenshots correctly.

These tests build tiny opaque RGBA frames in the bottom-row-first layout
``glReadPixels`` returns, run them through the real ``RawFrame.screenshot()``
pipeline (flip, PNG encode), and decode the result with RoomMarkers.  No
mocks and no real Display are involved.
"""

from __future__ import annotations

import io

import pytest
from PIL import Image

from punt_lux.display.connection.raw_frame import RawFrame
from tests.display.connection.room_markers import RoomMarkers

WIDTH = 4
HEIGHT = 3

# Unique colors for this file, so counts never bleed across tests.
MARKER = (255, 215, 0)
FOREIGN = (0, 0, 255)
NEUTRAL = (128, 128, 128)
NEAR_MISS_MARKER = (254, 215, 0)  # one red step off MARKER
NEAR_MISS_FOREIGN = (0, 1, 255)  # one green step off FOREIGN

MARKERS = RoomMarkers(expected=MARKER, foreign=FOREIGN)


def _frame_bytes(rows: list[list[tuple[int, int, int]]]) -> bytes:
    """Pack display-order rows into bottom-row-first opaque RGBA bytes.

    Parameters:
        rows: ``HEIGHT`` rows of ``WIDTH`` RGB tuples, top row first.

    Returns:
        Opaque RGBA pixel bytes with the bottom display row first, the way
        ``glReadPixels`` returns them and ``RawFrame`` expects.
    """
    out = bytearray()
    for row in reversed(rows):
        for r, g, b in row:
            out += bytes((r, g, b, 255))
    return bytes(out)


def _rows(fill: tuple[int, int, int]) -> list[list[tuple[int, int, int]]]:
    """Build a ``HEIGHT``x``WIDTH`` grid where every pixel is *fill*."""
    return [[fill] * WIDTH for _ in range(HEIGHT)]


def _pixel(img: Image.Image, x: int, y: int) -> tuple[int, int, int, int]:
    """Return the pixel at (x, y) as an RGBA tuple."""
    value = img.getpixel((x, y))
    assert isinstance(value, tuple)
    return (value[0], value[1], value[2], value[3])


def test_screenshot_keeps_dimensions() -> None:
    """A tiny frame is screenshotted at the same size, not shrunk or cropped."""
    frame = RawFrame(width=WIDTH, height=HEIGHT, pixels=_frame_bytes(_rows(NEUTRAL)))
    shot = frame.screenshot()
    assert (shot.width, shot.height) == (WIDTH, HEIGHT)
    assert (shot.captured_width, shot.captured_height) == (WIDTH, HEIGHT)
    with Image.open(io.BytesIO(shot.data)) as img:
        assert img.size == (WIDTH, HEIGHT)


def test_screenshot_flips_bottom_row_first_to_top_row_first() -> None:
    """The decoded PNG's top row is the display's first row, not the buffer's."""
    rows = [[(10 * i, 20 * i, 30) for _ in range(WIDTH)] for i in range(HEIGHT)]
    frame = RawFrame(width=WIDTH, height=HEIGHT, pixels=_frame_bytes(rows))
    shot = frame.screenshot()
    with Image.open(io.BytesIO(shot.data)) as img:
        # The buffer's last row is the display's first row; after the flip it
        # must decode at the top of the picture.
        assert [img.getpixel((x, 0)) for x in range(WIDTH)] == [
            (*pixel, 255) for pixel in rows[0]
        ]
        # The buffer's first row is the display's bottom row; it must decode
        # at the bottom, proving the order was reversed, not passed through.
        assert [img.getpixel((x, HEIGHT - 1)) for x in range(WIDTH)] == [
            (*pixel, 255) for pixel in rows[HEIGHT - 1]
        ]


def test_clean_capture_passes() -> None:
    """A capture with one marker and near-miss pixels, no foreign, passes."""
    rows = _rows(NEUTRAL)
    rows[1][2] = MARKER
    rows[2][0] = NEAR_MISS_MARKER
    rows[0][3] = NEAR_MISS_FOREIGN
    frame = RawFrame(width=WIDTH, height=HEIGHT, pixels=_frame_bytes(rows))
    MARKERS.assert_only_expected(frame.screenshot().data)


def test_single_foreign_pixel_in_decoded_bottom_right_corner_fails() -> None:
    """With the marker present, one foreign pixel in the bottom-right corner
    fails exactly: the failure isolates contamination, not a missing marker.
    """
    rows = _rows(NEUTRAL)
    rows[1][2] = MARKER
    rows[HEIGHT - 1][WIDTH - 1] = FOREIGN
    frame = RawFrame(width=WIDTH, height=HEIGHT, pixels=_frame_bytes(rows))
    shot = frame.screenshot()
    with Image.open(io.BytesIO(shot.data)) as img:
        assert _pixel(img, WIDTH - 1, HEIGHT - 1) == (*FOREIGN, 255)
        assert _pixel(img, 2, 1) == (*MARKER, 255)
    with pytest.raises(AssertionError, match="expected=1 foreign=1"):
        MARKERS.assert_only_expected(shot.data)


def test_near_miss_pixels_are_not_counted() -> None:
    """Colors one step off marker or foreign count as neither."""
    rows = _rows(NEAR_MISS_MARKER)
    rows[0][0] = NEUTRAL
    rows[HEIGHT - 1][WIDTH - 1] = NEAR_MISS_FOREIGN
    frame = RawFrame(width=WIDTH, height=HEIGHT, pixels=_frame_bytes(rows))
    with pytest.raises(AssertionError, match="expected=0 foreign=0"):
        MARKERS.assert_only_expected(frame.screenshot().data)
