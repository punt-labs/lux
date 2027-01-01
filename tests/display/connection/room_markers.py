"""Room marker detection: count exact RGB pixel matches in PNG screenshots.

When we capture Blue while Gold is visible, we need to detect even one Gold
marker pixel.  This module provides a typed helper that decodes a PNG, counts
exact RGB matches across the whole image, and reports both the expected matches
and any foreign (unexpected) pixels.

The RoomMarkers class takes two distinct RGB tuples: ``expected`` is the
marker colour we are looking for, and ``foreign`` is the colour we expect
nowhere in the image.  ``assert_only_expected`` succeeds only when
``expected > 0`` (at least one expected marker pixel) and ``foreign == 0``
(no unexpected pixels).
"""

from __future__ import annotations

import io
from typing import TYPE_CHECKING

from PIL import Image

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


class RoomMarkers:
    """Helper for counting marker pixels in room display screenshots.

    Parameters:
        expected: the RGB colour of the marker we expect to find.
        foreign: the RGB colour that must not appear anywhere in the image.

    Use :meth:`assert_only_expected` to verify a PNG screenshot:
        markers.assert_only_expected(png_bytes)

    On success the method returns normally (no return value).
    On failure it raises ``AssertionError`` whose message carries both
    counts, e.g. ``expected=12 foreign=1``.

    Tiny PNGs can be generated in memory with ``PIL.Image.new`` and
    ``Image.save`` into a ``BytesIO`` buffer (``Image.tobytes`` alone
    yields raw pixel data, not a PNG).
    """

    __slots__ = ("_expected", "_foreign")

    _expected: RGB
    _foreign: RGB

    # Images with at most this many distinct colors are counted from
    # Pillow's C-level color histogram instead of a per-pixel Python loop.
    _COLOR_HISTOGRAM_LIMIT = 4096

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

    def _count(self, rgb_img: Image.Image) -> tuple[int, int]:
        """Count expected and foreign pixels in an already-RGB image.

        Images with at most ``_COLOR_HISTOGRAM_LIMIT`` distinct colors are
        counted from Pillow's C-level color histogram (``getcolors``);
        higher-cardinality images fall back to an exact per-pixel loop so
        the counts never depend on the histogram cap.

        Parameters:
            rgb_img: the decoded image, already converted to RGB.

        Returns:
            The ``(expected_count, foreign_count)`` pair.
        """
        histogram = rgb_img.getcolors(maxcolors=self._COLOR_HISTOGRAM_LIMIT)
        if histogram is not None:
            expected_count = 0
            foreign_count = 0
            for count, color in histogram:
                if color == self._expected:
                    expected_count = count
                elif color == self._foreign:
                    foreign_count = count
            return expected_count, foreign_count

        # Exact fallback for images with more distinct colors than the
        # histogram cap: walk the raw RGB bytes three at a time.  ``tobytes``
        # on an RGB image yields raw R,G,B bytes in row-major order, which
        # avoids the deprecated ``Image.getdata`` API and keeps the loop
        # fully typed.
        raw = rgb_img.tobytes()
        expected_count = 0
        foreign_count = 0
        for offset in range(0, len(raw), 3):
            pixel = (raw[offset], raw[offset + 1], raw[offset + 2])
            if pixel == self._expected:
                expected_count += 1
            elif pixel == self._foreign:
                foreign_count += 1
        return expected_count, foreign_count

    def assert_only_expected(self, png: bytes) -> None:
        """Decode *png* and assert ``expected > 0`` and ``foreign == 0``.

        Parameters:
            png: raw PNG bytes (RGBA or RGB), produced e.g. by
                 ``PIL.Image.save`` into a ``BytesIO`` buffer.

        Raises:
            AssertionError: with message
                ``f"expected={expected_count} foreign={foreign_count}"``
                when the counts do not match the contract.
        """
        with Image.open(io.BytesIO(png)) as img:
            # Work in RGB so we ignore alpha channel differences.
            rgb_img = img.convert("RGB")
        expected_count, foreign_count = self._count(rgb_img)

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
