"""The packaged fallback font ships, covers the arrows, and is merged into rich_md."""

from __future__ import annotations

import logging
import struct
from pathlib import Path

import pytest

from punt_lux.display.fonts import FontLoader
from punt_lux.display.markdown_font import MarkdownFont
from punt_lux.display.packaged_fonts import PackagedFonts
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSizes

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
    """Return the codepoints a TrueType font's Unicode cmap (format 12 or 4) maps."""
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
    found: dict[int, int] = {}
    for i in range(subtable_count):
        rec = cmap_off + 4 + i * 8
        sub = cmap_off + struct.unpack(">I", data[rec + 4 : rec + 8])[0]
        found[struct.unpack(">H", data[sub : sub + 2])[0]] = sub
    if 12 in found:
        return _format12(data, found[12])
    assert 4 in found, f"{path.name} has no format-12 or format-4 cmap subtable"
    return _format4(data, found[4])


def _format12(data: bytes, at: int) -> set[int]:
    groups = struct.unpack(">I", data[at + 12 : at + 16])[0]
    points: set[int] = set()
    for group in range(groups):
        start, end, _ = struct.unpack(">III", data[at + 16 + group * 12 :][:12])
        points.update(range(start, end + 1))
    return points


def _format4(data: bytes, at: int) -> set[int]:
    segments = struct.unpack(">H", data[at + 6 : at + 8])[0] // 2
    ends = struct.unpack(f">{segments}H", data[at + 14 :][: segments * 2])
    starts = struct.unpack(
        f">{segments}H", data[at + 16 + segments * 2 :][: segments * 2]
    )
    points: set[int] = set()
    for start, end in zip(starts, ends, strict=True):
        if start != 0xFFFF:
            points.update(range(start, end + 1))
    return points


def test_the_fallback_file_is_packaged() -> None:
    font = MarkdownFont()
    assert (font.search_dir / PackagedFonts.FALLBACK).is_file()


def test_the_license_ships_beside_the_fonts() -> None:
    assert (MarkdownFont().search_dir / "dejavu" / "LICENSE").is_file()


def test_the_fallback_covers_the_required_glyphs() -> None:
    font = MarkdownFont()
    points = _cmap_codepoints(font.search_dir / PackagedFonts.FALLBACK)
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
    points = _cmap_codepoints(font.search_dir / PackagedFonts.FALLBACK)
    wanted = {ord(c) for c in _SYMBOL_LINE + _MATH_BLOCK if ord(c) > 0x7F}
    missing = [f"U+{cp:04X}" for cp in sorted(wanted - points)]
    assert not missing, f"fallback lacks {missing}"


def test_apply_to_merges_the_fallback_and_points_rich_md_at_inter() -> None:
    from imgui_bundle import rich_md

    registered: list[str] = []
    font = MarkdownFont()
    options = rich_md.MarkdownOptions()
    font.apply_to(options, registered.append, MarkdownSizes())
    assert list(options.font_options.merge_fonts) == [PackagedFonts.FALLBACK]
    assert options.font_options.font_base_path == "inter/Inter"
    assert registered == [str(font.search_dir)]


@pytest.mark.parametrize("face", ["Regular", "Bold", "RegularItalic", "BoldItalic"])
def test_the_four_inter_faces_rich_md_reads_are_packaged(face: str) -> None:
    path = MarkdownFont().search_dir / "inter" / f"Inter-{face}.ttf"
    assert path.is_file()


def test_the_packaged_inter_carries_its_licence() -> None:
    licence = MarkdownFont().search_dir / "inter" / "LICENSE.txt"
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence.read_text(encoding="utf-8")


def test_inter_covers_the_text_the_interface_draws() -> None:
    points = _cmap_codepoints(MarkdownFont().search_dir / "inter" / "Inter-Regular.ttf")
    # Latin with accents, Greek, Cyrillic, typographic quotes and dashes, euro.
    wanted = {0x4C, 0x75, 0x78, 0xC0, 0xE9, 0xD6, 0xF1, 0x3A9, 0x3BB, 0x416, 0x434}
    wanted |= {0x201C, 0x201D, 0x2013, 0x2014, 0x2026, 0x20AC, 0xD7}
    assert wanted - points == set()


def test_body_text_follows_the_interface_size_unless_the_element_sets_one() -> None:
    from imgui_bundle import rich_md

    options = rich_md.MarkdownOptions()
    MarkdownFont().apply_to(options, lambda _dir: None, MarkdownSizes())
    assert options.font_options.regular_size == FontLoader.BODY_SIZE
    MarkdownFont().apply_to(
        options, lambda _dir: None, MarkdownSizes(regular_size=20.0)
    )
    assert options.font_options.regular_size == 20.0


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
    assert options.font_options.font_base_path == "fonts/Roboto/Roboto"
    assert registered == []
    assert any("missing" in record.getMessage() for record in caplog.records)
