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
from tests.display.connection.room_markers import BLUE_MARKER, RoomMarkers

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


NATIVE_WIDTH = 320
NATIVE_HEIGHT = 160
SHRINK_LIMIT = 500
TINY_LIMIT = 200
SPLIT_WIDTH = 64
SPLIT_HEIGHT = 64


def _native_frame(one_gold_corner: bool) -> RawFrame:
    """Build a 320x160 opaque blue frame, optionally with one gold top-left pixel.

    Parameters:
        one_gold_corner: when true, the display's top-left pixel is MARKER
            gold instead of the blue screen color.

    Returns:
        A RawFrame in glReadPixels bottom-row-first order.
    """
    row = bytes((*FOREIGN, 255)) * NATIVE_WIDTH
    pixels = bytearray(row * NATIVE_HEIGHT)
    if one_gold_corner:
        # Bottom-row-first: the display's top row is the buffer's last row.
        offset = (NATIVE_HEIGHT - 1) * NATIVE_WIDTH * 4
        pixels[offset : offset + 4] = bytes((*MARKER, 255))
    return RawFrame(width=NATIVE_WIDTH, height=NATIVE_HEIGHT, pixels=bytes(pixels))


def test_assert_native_clean_passes() -> None:
    """A native-size clean blue screenshot passes assert_native."""
    frame = _native_frame(one_gold_corner=False)
    BLUE_MARKER.assert_native(frame.screenshot())


def test_assert_native_contaminated_fails_with_exact_counts() -> None:
    """One gold pixel on a native blue screen fails with exact counts."""
    frame = _native_frame(one_gold_corner=True)
    expected = NATIVE_WIDTH * NATIVE_HEIGHT - 1
    with pytest.raises(AssertionError, match=f"expected={expected} foreign=1"):
        BLUE_MARKER.assert_native(frame.screenshot())


def test_assert_native_rejects_scaled_clean() -> None:
    """A shrunk clean screenshot is refused for its changed dimensions."""
    frame = _native_frame(one_gold_corner=False)
    shot = frame.screenshot(limit=SHRINK_LIMIT)
    assert shot.width < shot.captured_width
    with pytest.raises(AssertionError, match="scaled"):
        BLUE_MARKER.assert_native(shot)


def test_assert_native_rejects_scaled_contaminated() -> None:
    """A shrunk contaminated screenshot is refused before counting."""
    frame = _native_frame(one_gold_corner=True)
    shot = frame.screenshot(limit=SHRINK_LIMIT)
    assert shot.width < shot.captured_width
    with pytest.raises(AssertionError, match="scaled"):
        BLUE_MARKER.assert_native(shot)


def test_assert_native_reports_width_only_scaling_with_both_sizes() -> None:
    """An 8192x1 frame shrinks in width only; the error names both sizes."""
    frame = RawFrame(width=8192, height=1, pixels=bytes((*FOREIGN, 255)) * 8192)
    shot = frame.screenshot(limit=TINY_LIMIT)
    assert shot.height == shot.captured_height == 1
    assert shot.width < shot.captured_width
    with pytest.raises(AssertionError) as excinfo:
        BLUE_MARKER.assert_native(shot)
    message = str(excinfo.value)
    assert f"{shot.captured_width}x{shot.captured_height}" in message
    assert f"{shot.width}x{shot.height}" in message


def test_assert_native_reports_height_only_scaling_with_both_sizes() -> None:
    """A 1x8192 frame shrinks in height only; the error names both sizes."""
    frame = RawFrame(width=1, height=8192, pixels=bytes((*FOREIGN, 255)) * 8192)
    shot = frame.screenshot(limit=TINY_LIMIT)
    assert shot.width == shot.captured_width == 1
    assert shot.height < shot.captured_height
    with pytest.raises(AssertionError) as excinfo:
        BLUE_MARKER.assert_native(shot)
    message = str(excinfo.value)
    assert f"{shot.captured_width}x{shot.captured_height}" in message
    assert f"{shot.width}x{shot.height}" in message


def _split_rows(
    left: tuple[int, int, int], right: tuple[int, int, int]
) -> list[list[tuple[int, int, int]]]:
    """Build SPLIT_HEIGHT rows of SPLIT_WIDTH: *left* half, then *right* half."""
    half = SPLIT_WIDTH // 2
    return [[left] * half + [right] * half for _ in range(SPLIT_HEIGHT)]


# Pixel-count/color-cardinality knobs for the counting fast path.
COLOR_CAP = 4096
# 64x64 = 4096 pixels: exactly at the histogram fast-path cap.
CAP_WIDTH = 64
CAP_HEIGHT = 64
# 65x64 = 4160 pixels: above the cap, forcing the exact fallback loop.
FALLBACK_WIDTH = 65
FALLBACK_HEIGHT = 64


def _distinct_pixels(count: int) -> bytes:
    """Pack *count* opaque RGBA pixels of distinct colors.

    Pixel *i* gets color ``(i % 256, i // 256, 0)``, distinct for every
    ``i`` below 65536, so callers control the image's color cardinality
    exactly.
    """
    out = bytearray()
    for i in range(count):
        out += bytes((i % 256, i // 256, 0, 255))
    return bytes(out)


def test_scaled_half_contaminated_reports_scaling_error_first() -> None:
    """Half gold/half blue contamination survives scaling; refuse on size first.

    Both colors stay exact in the shrunk picture, so counting alone would
    also fail — but assert_native must raise the scaling error before it
    ever counts.
    """
    rows = _split_rows(MARKER, FOREIGN)
    frame = RawFrame(width=SPLIT_WIDTH, height=SPLIT_HEIGHT, pixels=_frame_bytes(rows))
    shot = frame.screenshot(limit=TINY_LIMIT)
    assert shot.width < shot.captured_width
    with Image.open(io.BytesIO(shot.data)) as img:
        colors = {
            img.getpixel((x, y)) for x in range(shot.width) for y in range(shot.height)
        }
    assert (*MARKER, 255) in colors
    assert (*FOREIGN, 255) in colors
    with pytest.raises(AssertionError, match="scaled"):
        MARKERS.assert_native(shot)


def test_at_color_cap_histogram_counts_marker_and_foreign() -> None:
    """Exactly 4096 distinct colors stay on the histogram fast path.

    64x64 = 4096 pixels of distinct colors; the first becomes the gold
    marker and the last foreign blue, so the fast path must still report
    expected=1 foreign=1 exactly.
    """
    total = CAP_WIDTH * CAP_HEIGHT
    pixels = bytearray(_distinct_pixels(total))
    # Swap two gradient colors for marker/foreign; cardinality stays at the cap.
    pixels[0:4] = bytes((*MARKER, 255))
    pixels[(total - 1) * 4 :] = bytes((*FOREIGN, 255))
    frame = RawFrame(width=CAP_WIDTH, height=CAP_HEIGHT, pixels=bytes(pixels))
    shot = frame.screenshot()
    # Prove the fast path was available: the decoded image fits the cap.
    with Image.open(io.BytesIO(shot.data)) as img:
        assert img.convert("RGB").getcolors(maxcolors=COLOR_CAP) is not None
    with pytest.raises(AssertionError, match=r"expected=1 foreign=1"):
        MARKERS.assert_only_expected(shot.data)


def test_over_color_cap_fallback_counts_final_foreign_pixel() -> None:
    """A >4096-distinct-color image uses the exact fallback loop.

    4160 pixels of distinct colors with the final pixel foreign blue:
    the histogram declines (over its 4096 cap), and the exact fallback
    still counts the single foreign pixel in the final position.
    """
    total = FALLBACK_WIDTH * FALLBACK_HEIGHT
    pixels = bytearray(_distinct_pixels(total - 1))
    pixels += bytes((*FOREIGN, 255))  # the final pixel is foreign
    frame = RawFrame(width=FALLBACK_WIDTH, height=FALLBACK_HEIGHT, pixels=bytes(pixels))
    shot = frame.screenshot()
    # Prove the fallback was required: the decoded image exceeds the cap.
    with Image.open(io.BytesIO(shot.data)) as img:
        assert img.convert("RGB").getcolors(maxcolors=COLOR_CAP) is None
    with pytest.raises(AssertionError, match=r"expected=0 foreign=1"):
        MARKERS.assert_only_expected(shot.data)
