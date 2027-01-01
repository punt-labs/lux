"""Tests for RoomMarkers: count exact RGB marker pixels in synthetic PNGs.

Covers RGB and opaque RGBA PNGs across four scenarios: expected plus
neutral background, neither marker, foreign only, and exactly one foreign
pixel in the final corner.  Failure cases assert both counts.
"""

from __future__ import annotations

import io

import pytest
from PIL import Image

from tests.display.connection.room_markers import BLUE_MARKER, GOLD_MARKER, RoomMarkers

GOLD = (255, 215, 0)
BLUE = (0, 0, 255)
NEUTRAL = (128, 128, 128)


def _png_2x2(mode: str, pixels: list[tuple[int, int, int]]) -> bytes:
    """Create a 2x2 opaque PNG from four RGB tuples in the given mode."""
    img = Image.new(mode, (2, 2))
    for idx, rgb in enumerate(pixels):
        color = (*rgb, 255) if mode == "RGBA" else rgb
        img.putpixel((idx % 2, idx // 2), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
class TestRoomMarkers:
    """Scenario tests run against both RGB and opaque RGBA PNGs."""

    def test_expected_plus_neutral_passes(self, mode: str) -> None:
        """One gold pixel on neutral background passes in both modes."""
        markers = RoomMarkers(expected=GOLD, foreign=BLUE)
        png = _png_2x2(mode, [GOLD, NEUTRAL, NEUTRAL, NEUTRAL])
        markers.assert_only_expected(png)

    def test_neither_marker_fails(self, mode: str) -> None:
        """Neutral-only image fails with both counts zero."""
        markers = RoomMarkers(expected=GOLD, foreign=BLUE)
        png = _png_2x2(mode, [NEUTRAL] * 4)
        with pytest.raises(AssertionError, match=r"^expected=0 foreign=0$"):
            markers.assert_only_expected(png)

    def test_foreign_only_fails(self, mode: str) -> None:
        """Foreign-only image fails with expected=0 and foreign=4."""
        markers = RoomMarkers(expected=GOLD, foreign=BLUE)
        png = _png_2x2(mode, [BLUE] * 4)
        with pytest.raises(AssertionError, match=r"^expected=0 foreign=4$"):
            markers.assert_only_expected(png)

    def test_one_foreign_in_final_corner_fails(self, mode: str) -> None:
        """Three gold plus one foreign in the final corner fails."""
        markers = RoomMarkers(expected=GOLD, foreign=BLUE)
        png = _png_2x2(mode, [GOLD, GOLD, GOLD, BLUE])
        with pytest.raises(AssertionError, match=r"^expected=3 foreign=1$"):
            markers.assert_only_expected(png)


class TestMarkersConvenienceFunctions:
    """Tests for the pre-defined GOLD_MARKER and BLUE_MARKER helpers."""

    def test_gold_marker_detects_gold(self) -> None:
        """GOLD_MARKER accepts a gold-only PNG."""
        png = _png_2x2("RGB", [GOLD] * 4)
        GOLD_MARKER.assert_only_expected(png)

    def test_blue_marker_detects_blue(self) -> None:
        """BLUE_MARKER accepts a blue-only PNG."""
        png = _png_2x2("RGB", [BLUE] * 4)
        BLUE_MARKER.assert_only_expected(png)

    def test_gold_marker_foreign_blue_fails(self) -> None:
        """GOLD_MARKER rejects a blue-only PNG."""
        png = _png_2x2("RGB", [BLUE] * 4)
        with pytest.raises(AssertionError, match=r"^expected=0 foreign=4$"):
            GOLD_MARKER.assert_only_expected(png)

    def test_blue_marker_foreign_gold_fails(self) -> None:
        """BLUE_MARKER rejects a gold-only PNG."""
        png = _png_2x2("RGB", [GOLD] * 4)
        with pytest.raises(AssertionError, match=r"^expected=0 foreign=4$"):
            BLUE_MARKER.assert_only_expected(png)


class TestRoomMarkersConstruction:
    """Construction refuses degenerate or invalid marker pairs."""

    def test_equal_expected_and_foreign_rejected(self) -> None:
        """Identical expected/foreign cannot be constructed.

        Previously such a pair constructed and silently passed: the foreign
        branch of the count loop is unreachable when the colors are equal.
        """
        with pytest.raises(ValueError, match="must differ"):
            RoomMarkers(expected=BLUE, foreign=BLUE)

    def test_out_of_range_rgb_rejected(self) -> None:
        """RGB components outside 0..255 are refused at construction."""
        with pytest.raises(ValueError, match=r"0\.\.255"):
            RoomMarkers(expected=(256, 0, 0), foreign=BLUE)
        with pytest.raises(ValueError, match=r"0\.\.255"):
            RoomMarkers(expected=GOLD, foreign=(0, -1, 255))
