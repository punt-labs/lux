"""The packaged fallback font ships, covers the arrows, and is merged into rich_md."""

from __future__ import annotations

import logging
import struct
from pathlib import Path
from typing import TYPE_CHECKING

from punt_lux.display.markdown_font import MarkdownFont
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSizes

if TYPE_CHECKING:
    import pytest

# The glyphs rich_md's own Roboto subset omits, which the packaged DejaVu must
# carry — and which the dev-time subset (scripts/subset-markdown-fonts.sh) must keep.
_REQUIRED = (
    0x2192,  # → rightwards arrow (the reported tofu)
    0x2190,  # ← leftwards arrow
    0x2191,  # ↑ upwards arrow
    0x2193,  # ↓ downwards arrow
    0x2014,  # — em dash
    0x2713,  # ✓ check mark
    0x2714,  # ✔ heavy check mark
    0x2717,  # ✗ ballot x
    0x2264,  # ≤ less-than or equal
    0x2265,  # ≥ greater-than or equal
    0x2248,  # ≈ almost equal
    0x2211,  # ∑ n-ary summation
    0x221A,  # √ square root
    0x25CF,  # ● black circle
    0x2022,  # • bullet
)


def _cmap_codepoints(path: Path) -> set[int]:
    """Return the codepoints a TrueType font's format-12 (full Unicode) cmap maps."""
    data = path.read_bytes()
    assert data[:4] in (b"\x00\x01\x00\x00", b"true"), f"{path.name} is not a TTF"
    table_count = struct.unpack(">H", data[4:6])[0]
    cmap_off = None
    for i in range(table_count):
        record = 12 + i * 16
        if data[record : record + 4] == b"cmap":
            cmap_off = struct.unpack(">I", data[record + 8 : record + 12])[0]
    assert cmap_off is not None, f"{path.name} has no cmap table"
    subtable_count = struct.unpack(">H", data[cmap_off + 2 : cmap_off + 4])[0]
    fmt12_off = None
    for i in range(subtable_count):
        rec = cmap_off + 4 + i * 8
        sub = cmap_off + struct.unpack(">I", data[rec + 4 : rec + 8])[0]
        if struct.unpack(">H", data[sub : sub + 2])[0] == 12:
            fmt12_off = sub
    assert fmt12_off is not None, f"{path.name} has no format-12 cmap subtable"
    groups = struct.unpack(">I", data[fmt12_off + 12 : fmt12_off + 16])[0]
    points: set[int] = set()
    for group in range(groups):
        at = fmt12_off + 16 + group * 12
        start, end, _ = struct.unpack(">III", data[at : at + 12])
        points.update(range(start, end + 1))
    return points


def test_the_fallback_file_is_packaged() -> None:
    font = MarkdownFont()
    assert (font.search_dir / font.fallback_asset).is_file()


def test_the_license_ships_beside_the_fonts() -> None:
    assert (MarkdownFont().search_dir / "dejavu" / "LICENSE").is_file()


def test_the_fallback_covers_the_required_glyphs() -> None:
    font = MarkdownFont()
    points = _cmap_codepoints(font.search_dir / font.fallback_asset)
    missing = [f"U+{cp:04X}" for cp in _REQUIRED if cp not in points]
    assert not missing, f"fallback lacks {missing}"


# What the styles demo line and the Z-notation math (double-struck letters, which
# live above U+FFFF) ask the fallback for.
_SYMBOL_LINE = "Arrows → ← ↑ ↓, checks ✓ ✔ ✗, math ≤ ≥ ≈ ∑ √, bullets • ●."
_MATH_BLOCK = "".join(
    chr(cp)
    for cp in (0x2115, 0x2124, 0x211A, 0x211D, 0x2102, 0x1D53D, 0x1D538, 0x1D539)
)


def test_the_fallback_covers_every_symbol_the_demos_use() -> None:
    font = MarkdownFont()
    points = _cmap_codepoints(font.search_dir / font.fallback_asset)
    wanted = {ord(c) for c in _SYMBOL_LINE + _MATH_BLOCK if ord(c) > 0x7F}
    missing = [f"U+{cp:04X}" for cp in sorted(wanted - points)]
    assert not missing, f"fallback lacks {missing}"


def test_apply_to_merges_the_fallback_and_keeps_rich_md_roboto() -> None:
    from imgui_bundle import rich_md

    registered: list[str] = []
    font = MarkdownFont()
    options = rich_md.MarkdownOptions()
    default_base = options.font_options.font_base_path
    font.apply_to(options, registered.append, MarkdownSizes())
    assert list(options.font_options.merge_fonts) == [font.fallback_asset]
    assert options.font_options.font_base_path == default_base
    assert registered == [str(font.search_dir)]


def test_apply_to_leaves_options_alone_when_the_file_is_missing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # A broken install must not point rich_md at an absent file: the load fails
    # deep in the immapp runner and kills the display.
    from imgui_bundle import rich_md

    font = MarkdownFont()
    font._dir = tmp_path
    options = rich_md.MarkdownOptions()
    registered: list[str] = []

    with caplog.at_level(logging.WARNING):
        font.apply_to(options, registered.append, MarkdownSizes())

    assert list(options.font_options.merge_fonts) == []
    assert registered == []
    assert any("missing" in record.getMessage() for record in caplog.records)
