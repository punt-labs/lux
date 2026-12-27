"""The packaged fallback font ships, covers the arrows, and body text takes the size."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from punt_lux.display.fonts import FontLoader
from punt_lux.display.markdown_font import MarkdownFont
from punt_lux.wire.model.elements.markdown_option_groups import MarkdownSizes

_INTER = FontLoader.SYMBOLS.parents[1] / "inter"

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
    assert FontLoader.SYMBOLS.is_file()


def test_the_license_ships_beside_the_fonts() -> None:
    assert FontLoader.SYMBOLS.with_name("LICENSE").is_file()


def test_the_fallback_covers_the_required_glyphs() -> None:
    points = _cmap_codepoints(FontLoader.SYMBOLS)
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
    points = _cmap_codepoints(FontLoader.SYMBOLS)
    wanted = {ord(c) for c in _SYMBOL_LINE + _MATH_BLOCK if ord(c) > 0x7F}
    missing = [f"U+{cp:04X}" for cp in sorted(wanted - points)]
    assert not missing, f"fallback lacks {missing}"


@pytest.mark.parametrize("face", ["Regular", "Bold", "RegularItalic", "BoldItalic"])
def test_the_four_inter_faces_rich_md_reads_are_packaged(face: str) -> None:
    path = _INTER / f"Inter-{face}.ttf"
    assert path.is_file()


def test_the_packaged_inter_carries_its_licence() -> None:
    licence = _INTER / "LICENSE.txt"
    assert "SIL OPEN FONT LICENSE Version 1.1" in licence.read_text(encoding="utf-8")


def test_inter_covers_the_text_the_interface_draws() -> None:
    points = _cmap_codepoints(_INTER / "Inter-Regular.ttf")
    # Latin with accents, Greek, Cyrillic, typographic quotes and dashes, euro.
    wanted = {0x4C, 0x75, 0x78, 0xC0, 0xE9, 0xD6, 0xF1, 0x3A9, 0x3BB, 0x416, 0x434}
    wanted |= {0x201C, 0x201D, 0x2013, 0x2014, 0x2026, 0x20AC, 0xD7}
    assert wanted - points == set()


def test_body_text_follows_the_interface_size_and_so_does_a_size_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from imgui_bundle import rich_md

    font = rich_md.MarkdownFontOptions()
    monkeypatch.setattr(FontLoader, "size", FontLoader.default_size * 1.5)

    MarkdownFont().apply_to(font, MarkdownSizes())
    assert font.regular_size == pytest.approx(FontLoader.size)
    MarkdownFont().apply_to(font, MarkdownSizes(regular_size=20.0))
    assert font.regular_size == pytest.approx(30.0)


def test_rich_md_keeps_its_own_face_when_none_is_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from imgui_bundle import rich_md

    monkeypatch.setattr(FontLoader, "face", None)
    font = rich_md.MarkdownFontOptions()

    MarkdownFont().apply_to(font, MarkdownSizes())

    assert font.regular_font is None
    assert font.font_base_path == "fonts/Roboto/Roboto"
