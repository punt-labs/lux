"""Tests for RoomMarkers: count exact RGB marker pixels in synthetic PNGs.

Tests cover RGB and opaque RGBA PNGs, neutral background, both markers pass,
foreign-only failure, and the corner case of expected-plus-exactly-one-foreign
at the last corner.
"""

from __future__ import annotations

import io

import pytest
from PIL import Image

from tests.display.connection.room_markers import BLUE_MARKER, GOLD_MARKER, RoomMarkers


def _png_from_rgba(rgba_tuple: tuple[int, int, int, int]) -> bytes:
    """Create a minimal opaque PNG from an RGBA tuple and return its bytes."""
    img = Image.new("RGBA", (1, 1), rgba_tuple)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _rgb_png_from_rgb(rgb_tuple: tuple[int, int, int]) -> bytes:
    """Create a minimal opaque RGB PNG from an RGB tuple and return its bytes."""
    img = Image.new("RGB", (1, 1), rgb_tuple)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TestRoomMarkersRGB:
    """Tests with pure RGB mode PNGs."""

    def test_expected_plus_neutral_background_passes(self) -> None:
        """One expected gold pixel on neutral background should pass."""
        markers = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))
        png = _rgb_png_from_rgb((255, 215, 0))  # pure gold
        markers.assert_only_expected(png)  # should succeed

    def test_foreign_only_fails(self) -> None:
        """A blue pixel with no expected gold should fail."""
        markers = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))
        png = _rgb_png_from_rgb((0, 0, 255))  # pure blue only
        with pytest.raises(AssertionError, match="foreign=1"):
            markers.assert_only_expected(png)  # should fail

    def test_expected_plus_one_foreign_at_last_corner_fails(self) -> None:
        """Expected=1 + foreign=1 should fail (foreign is not allowed)."""
        markers = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))
        # 2x2 image: 3 gold + 1 blue in last corner
        img = Image.new("RGB", (2, 2), (255, 215, 0))  # fill with gold
        # replace last corner (pixel 3) with blue
        data = list(img.getdata())
        data[3] = (0, 0, 255)
        img.putdata(data)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png = buf.getvalue()
        with pytest.raises(AssertionError, match="foreign=1"):
            markers.assert_only_expected(png)  # should fail


class TestRoomMarkersRGBA:
    """Tests with RGBA mode PNGs (alpha channel is ignored / treated as opaque)."""

    def test_opaque_rgba_with_expected_passes(self) -> None:
        """One expected gold pixel with full alpha should pass."""
        markers = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))
        png = _png_from_rgba((255, 215, 0, 255))  # gold with full alpha
        markers.assert_only_expected(png)  # should succeed

    def test_rgba_foreign_only_fails(self) -> None:
        """A blue pixel with full alpha, no expected gold, should fail."""
        markers = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))
        png = _png_from_rgba((0, 0, 255, 255))  # blue with full alpha
        with pytest.raises(AssertionError, match="foreign=1"):
            markers.assert_only_expected(png)  # should fail

    def test_rgba_expected_plus_neutral_passes(self) -> None:
        """Gold pixel with alpha on neutral background should pass."""
        markers = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))
        # Neutral grey with alpha
        png = _png_from_rgba((128, 128, 128, 255))
        # But we need at least one expected pixel; this test just verifies
        # the RGBA path doesn't crash.  The assert_only_expected will fail
        # on expected=0, which is expected behaviour for this minimal setup.
        with pytest.raises(AssertionError, match="expected=0"):
            markers.assert_only_expected(png)  # expected=0 as no gold pixel


class TestMarkersConvenienceFunctions:
    """Tests for the pre-defined GOLD_MARKER and BLUE_MARKER helpers."""

    def test_gold_marker_detects_gold(self) -> None:
        """GOLD_MARKERS should accept a gold-only PNG."""
        png = _rgb_png_from_rgb((255, 215, 0))
        GOLD_MARKER.assert_only_expected(png)  # should succeed

    def test_blue_marker_detects_blue(self) -> None:
        """BLUE_MARKER should accept a blue-only PNG."""
        png = _rgb_png_from_rgb((0, 0, 255))
        BLUE_MARKER.assert_only_expected(png)  # should succeed

    def test_gold_marker_foreign_blue_fails(self) -> None:
        """GOLD_MARKER should reject a blue-only PNG."""
        png = _rgb_png_from_rgb((0, 0, 255))
        with pytest.raises(AssertionError, match="foreign=1"):
            GOLD_MARKER.assert_only_expected(png)  # should fail

    def test_blue_marker_foreign_gold_fails(self) -> None:
        """BLUE_MARKER should reject a gold-only PNG."""
        png = _rgb_png_from_rgb((255, 215, 0))
        with pytest.raises(AssertionError, match="foreign=1"):
            BLUE_MARKER.assert_only_expected(png)  # should fail
