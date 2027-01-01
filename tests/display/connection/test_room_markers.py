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
    return _encode(img)


def _encode(img: Image.Image, file_format: str = "PNG") -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=file_format)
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


class TestMarkerOpacity:
    """Only fully opaque matches prove presence; any foreign match fails."""

    @pytest.mark.parametrize("alpha", [0, 127, 254])
    def test_nonopaque_gold_is_not_evidence(self, alpha: int) -> None:
        image = Image.new("RGBA", (1, 1), (*GOLD, alpha))
        with pytest.raises(AssertionError, match=r"^expected=0 foreign=0$"):
            GOLD_MARKER.assert_only_expected(_encode(image))

    @pytest.mark.parametrize("mode", ["RGB", "P"])
    def test_transparency_chunk_hides_gold(self, mode: str) -> None:
        image = Image.new(mode, (1, 1))
        if mode == "P":
            image.putpalette(bytes(GOLD))
            image.info["transparency"] = bytes([127])
        else:
            image.putpixel((0, 0), GOLD)
            image.info["transparency"] = GOLD
        with pytest.raises(AssertionError, match=r"^expected=0 foreign=0$"):
            GOLD_MARKER.assert_only_expected(_encode(image))

    @pytest.mark.parametrize("alpha", [0, 127])
    def test_foreign_rgb_still_counts(self, alpha: int) -> None:
        image = Image.new("RGBA", (3, 1), (*GOLD, 255))
        image.putpixel((1, 0), (*GOLD, alpha))
        image.putpixel((2, 0), (*BLUE, alpha))
        with pytest.raises(AssertionError, match=r"^expected=1 foreign=1$"):
            GOLD_MARKER.assert_only_expected(_encode(image))

    def test_translucent_background_is_allowed(self) -> None:
        image = Image.new("RGBA", (2, 1), (*NEUTRAL, 127))
        image.putpixel((0, 0), (*GOLD, 255))
        GOLD_MARKER.assert_only_expected(_encode(image))


class TestInvalidScreenshot:
    """Require a complete PNG even if Pillow can recover the marker pixels."""

    def test_unidentified_bytes(self) -> None:
        with pytest.raises(AssertionError, match="invalid PNG"):
            GOLD_MARKER.assert_only_expected(b"not a picture")

    def test_other_image_format(self) -> None:
        bmp = _encode(Image.new("RGB", (1, 1), GOLD), "BMP")
        with pytest.raises(AssertionError, match="invalid PNG"):
            GOLD_MARKER.assert_only_expected(bmp)

    @pytest.mark.parametrize("missing", [1, 12, 24])
    def test_truncated_png(self, missing: int) -> None:
        png = _png_2x2("RGB", [GOLD] * 4)
        with pytest.raises(AssertionError, match="invalid PNG"):
            GOLD_MARKER.assert_only_expected(png[:-missing])

    @pytest.mark.parametrize("offset", [-13, -1], ids=["IDAT", "IEND"])
    def test_corrupt_chunk_checksum(self, offset: int) -> None:
        png = bytearray(_png_2x2("RGB", [GOLD] * 4))
        png[offset] ^= 1
        with pytest.raises(AssertionError, match="invalid PNG"):
            GOLD_MARKER.assert_only_expected(bytes(png))

    def test_appended_iend_cannot_mask_corrupt_iend(self) -> None:
        png = _png_2x2("RGBA", [GOLD] * 4)
        damaged = png[:-1] + bytes([png[-1] ^ 1])
        with pytest.raises(AssertionError, match="invalid PNG"):
            GOLD_MARKER.assert_only_expected(damaged + png[-12:])

    def test_animation_cannot_hide_foreign_frame(self) -> None:
        gold = Image.new("RGBA", (2, 2), (*GOLD, 255))
        blue = Image.new("RGBA", (2, 2), (*BLUE, 255))
        buf = io.BytesIO()
        gold.save(buf, format="PNG", save_all=True, append_images=[blue])
        with pytest.raises(AssertionError, match="invalid PNG"):
            GOLD_MARKER.assert_only_expected(buf.getvalue())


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
