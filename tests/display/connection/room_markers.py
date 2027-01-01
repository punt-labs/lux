"""Room marker detection: count exact RGB pixel matches in PNG screenshots.

When we capture Blue while Gold is visible, we need to detect even one Gold
marker pixel.  This module provides a typed helper that decodes a PNG, counts
exact RGB matches across the whole image, and reports both the expected matches
and any foreign (unexpected) pixels.

The RoomMarkers class takes two distinct RGB tuples: ``expected`` is the
marker colour we are looking for, and ``foreign`` is the colour we expect
nowhere in the image.  ``assert_only_expected`` succeeds only when
``expected > 0`` (at least one opaque expected pixel) and ``foreign == 0``
(no foreign RGB matches at any opacity).
"""

from __future__ import annotations

import io
import struct
import zlib
from functools import reduce
from typing import TYPE_CHECKING

from PIL import Image, ImageChops
from PIL.PngImagePlugin import PngImageFile

if TYPE_CHECKING:
    from typing import Self

    from punt_lux.wire.operations.display_probe import Screenshot

RGB = tuple[int, int, int]


def _validated_color(label: str, color: object) -> RGB:
    """Validate *color* as a pixel color and return it as :data:`RGB`.

    The parameter is deliberately typed ``object``: this helper is the
    boundary where untrusted values are checked, so the checks run against
    the real runtime types rather than an annotation callers may violate
    with :func:`typing.cast`.

    Parameters:
        label: the parameter name used in error messages.
        color: the candidate pixel color.

    Returns:
        *color* as a tuple of exactly three ints, each in 0..255.

    Raises:
        ValueError: when *color* is not a tuple of exactly three ints in
            0..255.  ``bool`` components are rejected even though ``bool``
            subclasses ``int``: ``True``/``False`` are not pixel values.
    """
    if not isinstance(color, tuple) or len(color) != 3:
        msg = f"{label} must be a tuple of three ints in 0..255, got {color!r}"
        raise ValueError(msg)
    for component in color:
        if (
            isinstance(component, bool)
            or not isinstance(component, int)
            or not 0 <= component <= 255
        ):
            msg = f"{label} must be a tuple of three ints in 0..255, got {color!r}"
            raise ValueError(msg)
    return (color[0], color[1], color[2])


def _decode_png(png: bytes) -> Image.Image:
    """Check chunk integrity, then decode pixels including tRNS transparency."""
    stream = io.BytesIO(png)
    try:
        with Image.open(stream, formats=("PNG",)) as image:
            if not isinstance(image, PngImageFile) or image.is_animated:
                raise AssertionError("invalid PNG screenshot: expected a static PNG")
            image.verify()
            # Pillow stops just before the first IEND's four-byte CRC. Only
            # that checksum may remain, even if another IEND ends the file.
            if stream.tell() != len(png) - 4 or not png.endswith(
                b"\x00\x00\x00\x00IEND\xae\x42\x60\x82"
            ):
                raise AssertionError("invalid PNG: missing, damaged or nonfinal IEND")
        # verify() consumes the stream without decompressing the pixels.
        with Image.open(io.BytesIO(png), formats=("PNG",)) as image:
            return image.convert("RGBA")
    except (
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
        struct.error,
        zlib.error,
        Image.DecompressionBombError,
    ) as exc:
        raise AssertionError("invalid PNG screenshot") from exc


def _exact_match_count(
    image: Image.Image, color: RGB | tuple[int, int, int, int]
) -> int:
    """Count the pixels of *image* exactly equal to *color*.

    Everything runs at C level: subtract a solid *color* image from
    *image* with ``ImageChops.difference``, fold the difference channels
    together with ``ImageChops.lighter`` (the per-channel maximum), and
    read histogram bucket 0. A pixel lands there exactly when all
    differences are 0 — when it equals *color* exactly; a near-miss
    differs in at least one channel and never reaches bucket 0.

    Parameters:
        image: the decoded image, in RGB or RGBA mode.
        color: the exact color to count, including alpha for RGBA.

    Returns:
        The number of pixels exactly equal to *color*.
    """
    difference = ImageChops.difference(image, Image.new(image.mode, image.size, color))
    worst = reduce(ImageChops.lighter, difference.split())
    return worst.histogram()[0]


class RoomMarkers:
    """Helper for counting marker pixels in room display screenshots.

    Parameters:
        expected: the RGB colour of the marker we expect to find.
        foreign: the RGB colour that must not appear anywhere in the image.

    Use :meth:`assert_only_expected` to verify a PNG screenshot:
        markers.assert_only_expected(png_bytes)

    On success the method returns normally (no return value).
    On a marker mismatch it raises ``AssertionError`` carrying both
    counts, e.g. ``expected=12 foreign=1``.

    Tiny PNGs can be generated in memory with ``PIL.Image.new`` and
    ``Image.save`` into a ``BytesIO`` buffer (``Image.tobytes`` alone
    yields raw pixel data, not a PNG).
    """

    __slots__ = ("_expected", "_foreign")

    _expected: RGB
    _foreign: RGB

    def __new__(cls, expected: RGB, foreign: RGB) -> Self:
        """Create markers, refusing degenerate or invalid color pairs.

        Parameters:
            expected: the RGB colour of the marker we expect to find.
            foreign: the RGB colour that must not appear anywhere.

        Raises:
            ValueError: when a colour is not a tuple of exactly three ints
                in 0..255 (bools included), or when ``expected`` and
                ``foreign`` are equal — an identical pair would make the
                foreign branch of the count unreachable and silently pass.
        """
        expected_color = _validated_color("expected", expected)
        foreign_color = _validated_color("foreign", foreign)
        if expected_color == foreign_color:
            msg = f"expected and foreign must differ, both are {expected_color!r}"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._expected = expected_color
        self._foreign = foreign_color
        return self

    @property
    def expected(self) -> RGB:
        """The RGB colour of the marker we expect to find."""
        return self._expected

    @property
    def foreign(self) -> RGB:
        """The RGB colour that must not appear anywhere in the image."""
        return self._foreign

    def assert_only_expected(self, png: bytes) -> None:
        """Decode *png* and assert ``expected > 0`` and ``foreign == 0``.

        Parameters:
            png: raw PNG bytes (RGBA or RGB), produced e.g. by
                 ``PIL.Image.save`` into a ``BytesIO`` buffer.

        Raises:
            AssertionError: for an invalid PNG, or with message
                ``f"expected={expected_count} foreign={foreign_count}"``
                when the counts do not match the contract.
        """
        rgba = _decode_png(png)
        expected_count = _exact_match_count(rgba, (*self._expected, 255))
        foreign_count = _exact_match_count(rgba.convert("RGB"), self._foreign)

        if expected_count == 0 or foreign_count > 0:
            raise AssertionError(f"expected={expected_count} foreign={foreign_count}")

    def assert_native(self, screenshot: Screenshot) -> None:
        """Assert *screenshot* is native size, then verify its marker pixels.

        Parameters:
            screenshot: the capture to verify.

        Raises:
            AssertionError: when either dimension changed — the picture was
                scaled to fit a limit — with a message naming both sizes,
                or when the marker contract fails on the PNG data (see
                :meth:`assert_only_expected`).
        """
        if (screenshot.width, screenshot.height) != (
            screenshot.captured_width,
            screenshot.captured_height,
        ):
            msg = (
                f"screenshot scaled from {screenshot.captured_width}x"
                f"{screenshot.captured_height} to {screenshot.width}x"
                f"{screenshot.height}"
            )
            raise AssertionError(msg)
        self.assert_only_expected(screenshot.data)


# Convenient pre-defined markers for common test scenarios.
GOLD_MARKER = RoomMarkers(expected=(255, 215, 0), foreign=(0, 0, 255))  # gold vs blue
BLUE_MARKER = RoomMarkers(expected=(0, 0, 255), foreign=(255, 215, 0))  # blue vs gold
