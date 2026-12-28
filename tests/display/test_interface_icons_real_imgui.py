"""Icons and emoji in the interface: every font text is drawn in has them."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.typeface import FaceFiles

_ICONS = "\uf04b\uf04c\uf074\uf01e\uf07b\ue725"
_EMOJI = "\u2705\u26a1\U0001f680\U0001f44d"
_SIGNS = "\u26a0\u2699\u23f8\u2600\U0001f6e0\U0001f5d1\U0001f5a5\U0001f3f7\U0001f6e1"
_STYLES = ("regular", "bold", "italic", "bold_italic", "code")


@pytest.fixture(autouse=True, params=["inter", "system"])
def _frame(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """Open a frame of a real ImGui that has worn each face and now wears one."""
    dejavu = FontLoader.SYMBOLS  # a system sans on any machine
    system = FaceFiles.in_directory(dejavu.parent, *[dejavu.name] * 4)
    for families in ("_SYSTEM_MACOS", "_SYSTEM_LINUX"):
        monkeypatch.setattr(InterfaceFace, families, (system,))
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(800.0, 600.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    monkeypatch.setattr(FontLoader, "face", None)
    monkeypatch.setattr(FontLoader, "code", None)
    for name in ("system", "inter", request.param):
        FontLoader.wear(InterfaceFace.named(name))
    FontLoader.load_code()
    imgui.new_frame()
    yield
    imgui.end_frame()
    imgui.destroy_context()


def _glyph(style: str, character: str, size: float) -> imgui.ImFontGlyph | None:
    owner = FontLoader if style == "code" else FontLoader.face
    font: imgui.ImFont = getattr(owner, style)
    return font.get_font_baked(size).find_glyph_no_fallback(ord(character))


def _extent(style: str, character: str, size: float) -> tuple[float, float]:
    """Return the top and bottom of what is drawn: the next lookup moves the glyph."""
    glyph = _glyph(style, character, size)
    assert glyph is not None
    assert glyph.is_visible()
    return glyph.y0, glyph.y1


@pytest.mark.parametrize("style", _STYLES)
@pytest.mark.parametrize("character", _ICONS + _EMOJI, ids=ascii)
@pytest.mark.parametrize("larger", [0.0, 1.0], ids=["default size", "one larger"])
def test_an_icon_stands_level_with_the_text_beside_it(
    style: str, character: str, larger: float
) -> None:
    size = FontLoader.default_size + larger
    top, bottom = _extent(style, character, size)
    capital_top, capital_bottom = _extent(style, "H", size)

    assert 0.0 <= top < bottom <= size + 1.0  # a tall one may reach a pixel below
    middle, beside = (top + bottom) / 2, (capital_top + capital_bottom) / 2
    assert middle == pytest.approx(beside, abs=1.5)


@pytest.mark.parametrize("style", _STYLES)
@pytest.mark.parametrize("emoji", _EMOJI, ids=ascii)
def test_an_emoji_has_colour(style: str, emoji: str) -> None:
    glyph = _glyph(style, emoji, FontLoader.default_size)

    assert glyph is not None
    assert glyph.is_colored()


@pytest.mark.parametrize("style", _STYLES)
@pytest.mark.parametrize("sign", _SIGNS, ids=ascii)
def test_a_sign_that_is_text_by_default_is_drawn(style: str, sign: str) -> None:
    glyph = _glyph(style, sign, FontLoader.default_size)

    assert glyph is not None
    assert glyph.is_visible()


@pytest.mark.parametrize("style", _STYLES)
@pytest.mark.parametrize("unseen", "\ufe0e\ufe0f\u20e3\U000e007f", ids=ascii)
def test_a_character_that_only_changes_an_emoji_takes_no_room(
    style: str, unseen: str
) -> None:
    glyph = _glyph(style, unseen, FontLoader.default_size)

    assert glyph is not None
    assert not glyph.is_visible()
    assert glyph.advance_x == 0.0
