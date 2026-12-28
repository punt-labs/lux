"""Subset the emoji face the terminal bundles, Twemoji Mozilla.

Run through ``uv run --no-project --with fonttools python scripts/subset_twemoji.py
Twemoji.Mozilla.ttf OUT.ttf``, once, when the source font changes. The source is in a
release of github.com/mozilla/twemoji-colr.

It keeps the characters a terminal gives two cells by default. The others (a heart, a
record button, digits) are text, which the text faces draw.

It draws colour as layered outlines (COLR version 0). ImGui's FreeType has no PNG
decoder, so Apple Color Emoji and Noto Color Emoji, which hold PNG pictures, draw blank.

An emoji drawn only in near-black or dark brown (a plus sign, a paw print) would vanish
on a dark terminal, so all of it becomes a grey that shows on dark and on light.
"""

from __future__ import annotations

import sys
from unicodedata import east_asian_width

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.C_P_A_L_ import Color

_CJK = range(0x3000, 0x3400)  # wide, but text
_FLAG_LETTERS = range(0x1F1E6, 0x1F200)  # a pair of them is a flag

_GREY = Color(red=0x82, green=0x8E, blue=0x98, alpha=0xFF)
_DARK = 0.05  # relative luminance: hardly lighter than a dark terminal


def _luminance(color: Color) -> float:
    linear = [
        (part / 255 / 12.92 if part <= 10 else ((part / 255 + 0.055) / 1.055) ** 2.4)
        for part in (color.red, color.green, color.blue)
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _lighten_dark_emoji(font: TTFont) -> int:
    """Give each emoji with no light layer a grey one, and return how many."""
    (palette,) = font["CPAL"].palettes
    grey = len(palette)
    palette.append(_GREY)
    font["CPAL"].numPaletteEntries = len(palette)
    changed = 0
    for layers in font["COLR"].ColorLayers.values():
        light = [_luminance(palette[layer.colorID]) for layer in layers]
        if max(light) < _DARK:
            changed += 1
            for layer in layers:
                layer.colorID = grey
    return changed


source, target = sys.argv[1:]
font = TTFont(source)
emoji = [
    code
    for code in font.getBestCmap()
    if code in _FLAG_LETTERS
    or (east_asian_width(chr(code)) == "W" and code not in _CJK)
]
subsetter = Subsetter(Options(hinting=False, layout_features=[], notdef_outline=True))
subsetter.populate(unicodes=emoji)
subsetter.subset(font)
lightened = _lighten_dark_emoji(font)
font.save(target)
sys.stdout.write(f"{len(emoji)} emoji, {lightened} lightened -> {target}\n")
