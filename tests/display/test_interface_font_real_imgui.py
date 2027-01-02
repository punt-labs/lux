"""A font choice reaches real ImGui on the next frame, and the old face goes."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.point_size import PointSize
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.terminal.terminal_face import TerminalFace
from punt_lux.display.typeface import FaceFiles, FontFile
from punt_lux.wire.model.elements.markdown import MarkdownElement
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId
from tests.menu_doubles import make_interface_font

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.display.interface_font import InterfaceFont

_SCENE = HubScopedKey(HubId.stub(), "notes")
_DEJAVU = Path(FontLoader.SYMBOLS)


@pytest.fixture
def font(monkeypatch: pytest.MonkeyPatch) -> Iterator[InterfaceFont]:
    """The interface font over a live ImGui, with a system sans on any machine."""
    system = FaceFiles.in_directory(_DEJAVU.parent, *[_DEJAVU.name] * 4)
    for families in ("_SYSTEM_MACOS", "_SYSTEM_LINUX"):
        monkeypatch.setattr(InterfaceFace, families, (system,))
    monkeypatch.setattr(TerminalFont, "font", None)
    monkeypatch.setattr(TerminalFont, "_styles", {})
    for held in ("face", "code", "size"):
        monkeypatch.setattr(FontLoader, held, getattr(FontLoader, held))
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    chosen = make_interface_font()
    chosen.load()
    FontLoader.load_code()
    TerminalFont.clear()
    TerminalFont.wear(TerminalFace.named("jetbrains_mono"))
    yield chosen
    imgui.destroy_context(context)


def _frame(font: InterfaceFont, paint: Callable[[], object]) -> None:
    """Run one frame the way the window does: the font follows, then paint."""
    font.follow()
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.begin("window")
    paint()
    imgui.end()
    imgui.render()


def _cap_height(files: FaceFiles) -> float:
    """Return how tall ``files`` draws a capital at one large size."""
    heights: list[float] = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(FontLoader, "face", None)
        FontLoader.wear(InterfaceFace("probe", "Probe", (files,)))
        assert FontLoader.face is not None
        glyph = FontLoader.face.regular.get_font_baked(200.0).find_glyph(ord("H"))
        heights.append(glyph.y1 - glyph.y0)
    return heights[0]


# What this machine has, read before a test puts a stand-in for it.
_SYSTEM = InterfaceFace.named("system").files


def test_the_system_sans_draws_letters_the_size_of_inters(font: InterfaceFont) -> None:
    inter = _cap_height(InterfaceFace.named("inter").files)

    assert _cap_height(_SYSTEM) == pytest.approx(inter, rel=0.06)


def test_a_file_whose_letters_are_small_is_drawn_larger(font: InterfaceFont) -> None:
    plain = FontFile(_DEJAVU)
    larger = FontFile(_DEJAVU, enlarge=1.15)

    ratio = _cap_height(FaceFiles(*[larger] * 4)) / _cap_height(FaceFiles(*[plain] * 4))

    assert ratio == pytest.approx(1.15, rel=0.02)


def _sizes(font: InterfaceFont) -> tuple[float, float, float]:
    """Return the size of plain text, a bold header and terminal text."""
    seen: list[float] = []

    def paint() -> None:
        seen.append(imgui.get_font_size())
        with FontLoader.header_face():
            seen.append(imgui.get_font_size())
        imgui.push_font(TerminalFont.font, TerminalFont.size)
        seen.append(imgui.get_font_size())
        imgui.pop_font()

    _frame(font, paint)
    text, header, terminal = seen
    return text, header, terminal


def test_a_larger_size_shows_on_the_next_frame_and_not_in_the_terminal(
    font: InterfaceFont,
) -> None:
    before = _sizes(font)
    for _step in range(6):
        font.grow()

    text, header, terminal = _sizes(font)

    wanted = round(PointSize.to_pixels(font.points))
    assert (text, header) == (wanted, wanted)
    assert text > before[0]
    assert terminal == before[2]


def test_a_new_face_is_used_at_once_and_the_old_one_released(
    font: InterfaceFont,
) -> None:
    atlas = imgui.get_io().fonts
    _frame(font, lambda: imgui.text("Larger"))
    count, old = len(atlas.fonts), FontLoader.face
    used: list[imgui.ImFont] = []

    font.choose_face("system")
    _frame(font, lambda: used.append(imgui.get_font()))

    assert FontLoader.face is not None
    assert old is not None
    assert used == [FontLoader.face.regular]
    assert len(atlas.fonts) == count
    assert old.regular not in list(atlas.fonts)


def test_going_back_and_forth_leaves_no_font_behind(font: InterfaceFont) -> None:
    _frame(font, lambda: imgui.text("Larger"))
    count = len(imgui.get_io().fonts.fonts)

    for name in ("system", "inter") * 3:
        font.choose_face(name)
        _frame(font, lambda: imgui.text("Larger"))

    assert len(imgui.get_io().fonts.fonts) == count


def test_a_header_face_held_across_a_change_draws_in_the_new_bold(
    font: InterfaceFont,
) -> None:
    held = FontLoader.header_face()
    font.choose_face("system")
    used: list[imgui.ImFont] = []

    def paint() -> None:
        with held:
            used.append(imgui.get_font())

    _frame(font, paint)

    assert FontLoader.face is not None
    assert used == [FontLoader.face.bold]


@pytest.fixture
def host() -> Iterator[MarkdownHost]:
    """Markdown as the window starts it: one context, never painted in."""
    imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
    yield MarkdownHost.detached()
    imgui_bundle.rich_md.de_initialize_markdown()


def _markdown(host: MarkdownHost, elem_id: str = "notes") -> Callable[[], None]:
    elem = MarkdownElement(id=elem_id, content="Some **bold** and `code`.")
    state = WidgetState(TableStates())
    return lambda: host.paint(elem, _SCENE, state)


def test_markdown_draws_in_the_interface_fonts_and_adds_none(
    font: InterfaceFont, host: MarkdownHost
) -> None:
    count = len(imgui.get_io().fonts.fonts)

    for name in ("inter", "system", "inter"):
        font.choose_face(name)
        _frame(font, _markdown(host))

    assert len(imgui.get_io().fonts.fonts) == count


def test_the_markdown_body_follows_the_size(
    font: InterfaceFont, host: MarkdownHost
) -> None:
    heights: list[float] = []

    def paint() -> None:
        top = imgui.get_cursor_pos_y()
        _markdown(host)()
        heights.append(imgui.get_cursor_pos_y() - top)

    _frame(font, paint)
    for _step in range(8):
        font.grow()
    _frame(font, paint)

    assert heights[1] > heights[0] * 1.3
