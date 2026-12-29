# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow==12.3.0", "resvg-py==0.6.0"]
# ///
"""Draw the Lux app icon and write macos/Lux.icns.

Run on a Mac, for its iconutil, only to change the icon:

    uv run --script tools/build_app_icon.py macos/Lux.icns

Then rebuild the app with tools/build_macos_app.py. A test holds the checksum of
the approved icon, so a new drawing needs approval and a new checksum.

The flame repeats draw_flame_shape in display/idle_screen.py. The frame is the
border of a selected Lux tile, open where the flame passes through it.
"""

from __future__ import annotations

import argparse
import io
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import resvg_py
from PIL import Image

ORANGE, AMBER, PALE = "#FF731A", "#FFB326", "#FFF2B3"
FRAME = "#F4F6FA"
TOP, BOTTOM, RIM = "#2A2C31", "#0C0C0E", "#83878F"

# The 16 pixel flame, pixel by pixel; its first cell is column 5, row 2.
PIXELS = (
    "..tt..",
    "..OO..",
    ".dOOd.",
    ".OAAO.",
    "dOAAOd",
    "OAAAAO",
    "OAPPAO",
    "OAPPAO",
    "dOPPOd",
    ".dOOd.",
)
INKS = {"O": ORANGE, "A": AMBER, "P": PALE, "t": "#A9511D", "d": "#8A431A"}
PIXEL_FLAME = "".join(
    f'<rect x="{(5 + x) * 64}" y="{(2 + y) * 64}" width="64" height="64"'
    f' fill="{INKS[ink]}"/>'
    for y, row in enumerate(PIXELS)
    for x, ink in enumerate(row)
    if ink != "."
)

# Apple's continuous corner, as distances along the two edges in corner radii.
CORNER = (
    (1.52866, 0),
    (1.08849, 0),
    (0.86841, 0),
    (0.63149, 0.07491),
    (0.37282, 0.16906),
    (0.16906, 0.37282),
    (0.07491, 0.63149),
    (0, 0.86841),
    (0, 1.08849),
    (0, 1.52866),
)


def tile_outline(x: float, side: float, radius: float) -> str:
    """Return the path of a centred square tile with Apple's corners."""
    far = x + side
    corners = (
        [(far - a * radius, x + b * radius) for a, b in CORNER],
        [(far - b * radius, far - a * radius) for a, b in CORNER],
        [(x + a * radius, far - b * radius) for a, b in CORNER],
        [(x + b * radius, x + a * radius) for a, b in CORNER],
    )
    path = ""
    for i, points in enumerate(corners):
        path += f"{'L' if i else 'M'}{points[0][0]:.1f},{points[0][1]:.1f}"
        for j in (1, 4, 7):
            path += "C" + " ".join(f"{a:.1f},{b:.1f}" for a, b in points[j : j + 3])
    return path + "Z"


def flame_layer(base: float, w: float, h: float) -> str:
    """Return the path of one flame layer at rest, centred on the canvas."""
    cx, k, ix, iy = 512, w * 0.5522847498, w * 0.09, h * 0.105
    tip, foot, left, right = base - h, base + w * 0.5, cx - w, cx + w
    curves = (
        (right - ix, base + iy, cx + k, foot, cx, foot),
        (cx - k, foot, left + ix, base + iy, left, base),
        (cx - w * 1.3, base - h * 0.35, cx - w * 0.08, tip + h * 0.25, cx, tip),
        (cx + w * 0.08, tip + h * 0.25, cx + w * 1.3, base - h * 0.35, right, base),
    )
    path = "".join("C" + " ".join(f"{n:.1f}" for n in curve) for curve in curves)
    return f"M{right:.1f} {base:.1f}{path}Z"


def flame(top: float, bottom: float) -> str:
    """Return the three-layer flame between two heights on the canvas."""
    scale = (bottom - top) / 31  # 26 tall, and a foot 5 deep
    base = top + 26 * scale
    layers = ((10, 26, 0, ORANGE), (6.5, 19.5, 0, AMBER), (3, 11.7, 2, PALE))
    return "".join(
        f'<path d="{flame_layer(base + drop * scale, w * scale, h * scale)}"'
        f' fill="{ink}"/>'
        for w, h, drop, ink in layers
    )


@dataclass(frozen=True, slots=True)
class Drawing:
    """The icon on a 1024 unit canvas, with edges on whole pixels at one size."""

    tile: tuple[float, float, float]  # inset, side, corner radius
    frame: tuple[int, int, int, int, int]  # left, top, right, bottom, line width
    gap: int  # half the width of the opening in the frame
    flame: str
    rim: int

    def svg(self) -> str:
        """Return the drawing as an SVG document."""
        tile = tile_outline(*self.tile)
        x0, y0, x1, y1, w = self.frame
        a, b = 512 - self.gap, 512 + self.gap
        frame = (
            f"M{a},{y0} H{x0} V{y1} H{x1} V{y0} H{b} V{y0 + w} H{x1 - w}"
            f" V{y1 - w} H{x0 + w} V{y0 + w} H{a}Z"
        )
        return f"""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024"
 height="1024">
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="{TOP}"/><stop offset="1" stop-color="{BOTTOM}"/>
</linearGradient>
<radialGradient id="glow" gradientUnits="userSpaceOnUse" cx="512" cy="560" r="400">
<stop offset="0" stop-color="#FF8A1F" stop-opacity=".38"/>
<stop offset=".55" stop-color="#FF7A1A" stop-opacity=".1"/>
<stop offset="1" stop-color="#FF7A1A" stop-opacity="0"/>
</radialGradient>
<clipPath id="tile"><path d="{tile}"/></clipPath>
<filter id="blur" x="-20%" y="-20%" width="140%" height="140%">
<feGaussianBlur stdDeviation="14"/></filter>
</defs>
<path d="{tile}" transform="translate(0 12)" fill="#000" fill-opacity=".4"
 filter="url(#blur)"/>
<path d="{tile}" fill="url(#bg)"/>
<g clip-path="url(#tile)"><rect width="1024" height="1024" fill="url(#glow)"/>
<path d="{frame}" fill="{FRAME}"/>
{self.flame}
<path d="{tile}" fill="none" stroke="{RIM}" stroke-width="{self.rim * 2}"/></g>
</svg>
"""

    def png(self, pixels: int) -> Image.Image:
        """Return the drawing rendered at one size."""
        data = resvg_py.svg_to_bytes(svg_string=self.svg(), width=pixels, height=pixels)
        return Image.open(io.BytesIO(bytes(data))).convert("RGBA")


FULL = Drawing((100, 824, 185.4), (208, 304, 816, 800, 16), 112, flame(176, 728), 5)
# Sizes in pixels whose lines need their own weight; FULL serves every other size.
SMALL = {
    128: Drawing((100, 824, 185.4), (208, 304, 816, 800, 24), 120, flame(176, 720), 7),
    64: Drawing((96, 832, 187), (208, 304, 816, 800, 32), 128, flame(168, 712), 10),
    32: Drawing((96, 832, 190), (192, 320, 832, 800, 32), 128, flame(148, 708), 14),
    16: Drawing((64, 896, 205), (128, 320, 896, 896, 64), 256, PIXEL_FLAME, 8),
}


def build(icon: Path) -> None:
    """Render every size macOS asks for and pack them into ``icon``."""
    with tempfile.TemporaryDirectory(suffix=".iconset") as iconset:
        for points in (16, 32, 128, 256, 512):
            for scale, suffix in ((1, ""), (2, "@2x")):
                pixels = points * scale
                name = f"icon_{points}x{points}{suffix}.png"
                image = SMALL.get(pixels, FULL).png(pixels)
                image.save(Path(iconset) / name)
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", icon], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("icon", type=Path, help="the .icns file to write")
    build(parser.parse_args().icon)
