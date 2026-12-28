"""An elided text over real ImGui: one line, its end kept, told whole on hover."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from punt_lux.display.renderers.text_renderer import TextRenderer
from punt_lux.wire.model.elements.text import TextElement

_PATH = "0-edge/a-rather-long-directory-name/another-long-one/yet-more/a_file.py"


class _Window:
    """A real window painting one elided text."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.drawn: list[str] = []
        self.height = 0.0
        real = imgui.text_unformatted

        def spy(text: str) -> None:
            self.drawn.append(text)
            real(text)

        monkeypatch.setattr(imgui, "text_unformatted", spy)

    def frame(
        self, elem: TextElement, width: float, flags: int = 0, indent: float = 0.0
    ) -> None:
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        if not flags:
            imgui.set_next_window_size(imgui.ImVec2(width, 200))
        imgui.begin("page", flags=flags)
        self.drawn.clear()
        if indent:
            imgui.set_cursor_pos_x(indent)
        TextRenderer().render(elem)
        self.height = imgui.get_item_rect_size().y
        imgui.end()
        imgui.render()

    def hover(self, elem: TextElement, width: float) -> list[str]:
        self.frame(elem, width)
        imgui.get_io().add_mouse_pos_event(30, 33)
        for _ in range(60):
            self.frame(elem, width)
        return self.drawn


@pytest.fixture
def window(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Window]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield _Window(monkeypatch)
    imgui.destroy_context()


def _elided(content: str = _PATH, tooltip: str | None = None) -> TextElement:
    return TextElement(id="p", content=content, elide=True, tooltip=tooltip)


def test_a_long_path_keeps_its_end_on_one_line(window: _Window) -> None:
    for _ in range(3):
        window.frame(_elided(), 250)
    [shown] = window.drawn
    assert shown.startswith("\u2026")
    assert _PATH.endswith(shown[1:])
    assert window.height < 2 * imgui.get_font_size()
    assert imgui.calc_text_size(shown).x <= 250


def test_a_path_that_fits_is_drawn_whole_and_tells_nothing(window: _Window) -> None:
    assert window.hover(_elided("src/a.py"), 500) == ["src/a.py"]


def test_a_shortened_path_is_told_whole_on_hover(window: _Window) -> None:
    assert _PATH in window.hover(_elided(), 250)


def test_its_own_tooltip_shows_when_nothing_is_cut(window: _Window) -> None:
    said: list[str] = []
    real = imgui.set_tooltip
    with pytest.MonkeyPatch.context() as patch:

        def hear(text: str) -> None:
            said.append(text)
            real(text)

        patch.setattr(imgui, "set_tooltip", hear)
        window.hover(_elided("src/a.py", tooltip="the open file"), 500)
    assert said[-1] == "the open file"


def test_line_breaks_do_not_make_a_second_line(window: _Window) -> None:
    window.frame(_elided("one\ntwo"), 500)
    assert window.drawn == ["one two"]


def test_a_window_sizing_to_its_content_is_asked_for_the_whole(
    window: _Window,
) -> None:
    flags = imgui.WindowFlags_.always_auto_resize.value
    for _ in range(3):
        window.frame(_elided(), 0, flags)
    assert window.drawn == [_PATH]


def test_no_room_at_all_draws_nothing_and_does_not_raise(window: _Window) -> None:
    for _ in range(3):
        window.frame(_elided(), 250, indent=400)
    assert window.drawn == [""]
