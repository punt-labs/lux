"""The picture viewer, through real ImGui and the real render loop."""

from __future__ import annotations

import base64
import io
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui
from PIL import ExifTags, Image

from punt_lux.display.display_log import DisplayLog
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.identity import HubId
from tests.display.images.painted_picture import (
    FakeTextures,
    Quad,
    painted_quad,
    picture_file,
)
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_HUB = HubId("hub.example.com", 4242)


@pytest.fixture
def textures(monkeypatch: pytest.MonkeyPatch) -> FakeTextures:
    return FakeTextures(monkeypatch)


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    yield popups
    popups.destroy()


def _show(display: RealImguiPopups, path: str) -> None:
    display.show_wire(
        "pic", {"kind": "image", "id": "p", "path": path}, size=(640, 600)
    )
    display.frames(8)


def _painted(textures: FakeTextures) -> Quad:
    return painted_quad(textures.uploaded[-1])


def test_a_picture_with_no_size_keeps_its_shape(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    _show(display, picture_file(tmp_path, 1280, 800))

    quad = _painted(textures)

    assert quad.width / quad.height == pytest.approx(1.6, abs=0.01)


def test_a_picture_with_no_size_is_fitted_to_its_frame(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    _show(display, picture_file(tmp_path, 1280, 800))

    quad = _painted(textures)

    assert quad.width > 560


def _mouse(display: RealImguiPopups, x: float, y: float) -> None:
    imgui.get_io().add_mouse_pos_event(x, y)
    display.frames(3)


def _point_at_picture(display: RealImguiPopups, textures: FakeTextures) -> Quad:
    quad = _painted(textures)
    _mouse(display, quad.x + quad.width / 2, quad.y + quad.height / 2)
    return quad


def _wheel(display: RealImguiPopups, notches: float) -> None:
    imgui.get_io().add_mouse_wheel_event(0.0, notches)
    display.frames(3)


def _drag(display: RealImguiPopups, dx: float, dy: float) -> None:
    io = imgui.get_io()
    start = (io.mouse_pos.x, io.mouse_pos.y)
    io.add_mouse_button_event(0, True)
    display.frames(3)
    _mouse(display, start[0] + dx, start[1] + dy)
    io.add_mouse_button_event(0, False)
    display.frames(3)


def test_the_wheel_zooms_at_the_pointer(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    _show(display, picture_file(tmp_path, 1280, 800))
    before = _point_at_picture(display, textures)

    _wheel(display, 2.0)

    after = _painted(textures)
    assert after.width == pytest.approx(before.width * 1.15**2, rel=0.01)


def test_a_drag_pans_the_picture_and_leaves_the_frame_where_it_is(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    _show(display, picture_file(tmp_path, 1280, 800))
    _point_at_picture(display, textures)
    _wheel(display, 6.0)
    before = _painted(textures)
    frame_before = display.frame_window("pic").pos

    _drag(display, 40.0, 30.0)

    after = _painted(textures)
    frame_after = display.frame_window("pic").pos
    moved = (after.x - before.x, after.y - before.y)
    assert (moved, frame_after.x, frame_after.y) == (
        (40.0, 30.0),
        frame_before.x,
        frame_before.y,
    )


def test_the_wheel_scrolls_a_window_that_can_scroll_and_leaves_the_zoom(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    path = picture_file(tmp_path, 1280, 800)
    lines = [{"kind": "text", "id": f"t{i}", "content": "line"} for i in range(60)]
    display.show_wire(
        "pic", {"kind": "image", "id": "p", "path": path}, *lines, size=(640, 600)
    )
    display.frames(8)
    before = _point_at_picture(display, textures)

    _wheel(display, -3.0)

    assert display.frame_window("pic").scroll.y > 0
    assert _painted(textures).width == before.width


def test_a_picture_sent_again_keeps_its_zoom(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    path = picture_file(tmp_path, 1280, 800)
    _show(display, path)
    _point_at_picture(display, textures)
    _wheel(display, 4.0)
    zoomed = _painted(textures)

    _show(display, path)

    assert _painted(textures) == zoomed


def test_a_different_picture_under_the_same_id_starts_fitted(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    _show(display, picture_file(tmp_path, 1280, 800))
    fitted = _point_at_picture(display, textures)
    _wheel(display, 4.0)

    _show(display, picture_file(tmp_path, 640, 400))
    display.frames(4)

    assert _painted(textures).width == pytest.approx(fitted.width, abs=1)


@pytest.mark.parametrize(
    ("flags", "floats"),
    [
        (None, True),
        ({"floating": True}, True),
        ({"floating": False}, False),
        ({"no_collapse": True}, True),
    ],
)
def test_a_frame_holding_one_picture_floats_unless_told_not_to(
    display: RealImguiPopups,
    textures: FakeTextures,
    tmp_path: Path,
    flags: dict[str, bool] | None,
    *,
    floats: bool,
) -> None:
    path = picture_file(tmp_path, 400, 300)
    display.show_wire("pic", {"kind": "image", "id": "p", "path": path}, flags=flags)
    display.frames(8)

    assert (display.frame_window("pic").size.x < 600) is floats


def test_a_floating_picture_frame_opens_at_the_pictures_shape(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    path = picture_file(tmp_path, 1600, 400)
    display.show_wire("pic", {"kind": "image", "id": "p", "path": path})
    display.frames(8)

    quad = _painted(textures)
    window = display.frame_window("pic")
    assert quad.width / quad.height == pytest.approx(4.0, abs=0.05)
    assert quad.width < window.size.x <= min(1000, quad.width + 40)


def test_pictures_beside_each_other_each_keep_their_shape(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    children = [
        {"kind": "image", "id": "a", "path": picture_file(tmp_path, 800, 400)},
        {"kind": "image", "id": "b", "path": picture_file(tmp_path, 400, 800)},
    ]
    display.show_wire(
        "pic",
        {"kind": "group", "id": "g", "layout": "columns", "children": children},
        size=(800, 700),
    )
    display.frames(8)

    wide, tall = (painted_quad(texture) for texture in textures.uploaded)
    shapes = [wide.width / wide.height, tall.height / tall.width]
    assert shapes == pytest.approx([2.0, 2.0], abs=0.02)
    assert wide.x + wide.width <= tall.x


@pytest.mark.parametrize(
    ("declared", "expected"),
    [
        ({"width": 120, "height": 90}, (120.0, 90.0)),
        ({"width": 120}, (120.0, 60.0)),
        ({"height": 90}, (180.0, 90.0)),
    ],
)
def test_a_declared_size_is_drawn_as_declared(
    display: RealImguiPopups,
    textures: FakeTextures,
    tmp_path: Path,
    declared: dict[str, int],
    expected: tuple[float, float],
) -> None:
    path = picture_file(tmp_path, 800, 400)
    display.show_wire("pic", {"kind": "image", "id": "p", "path": path, **declared})
    display.frames(8)

    quad = _painted(textures)
    assert (quad.width, quad.height) == pytest.approx(expected, abs=4)


def test_a_picture_that_cannot_load_shows_its_alt_text(
    display: RealImguiPopups,
    textures: FakeTextures,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written: list[str] = []
    text = imgui.text_wrapped

    def record(line: str) -> None:
        written.append(line)
        text(line)

    monkeypatch.setattr(imgui, "text_wrapped", record)
    missing = str(tmp_path / "gone.png")
    display.show_wire(
        "pic", {"kind": "image", "id": "p", "path": missing, "alt": "a chart"}
    )
    display.frames(8)

    assert (textures.uploaded, "[a chart]" in written) == ([], True)


def test_changing_pictures_frees_the_textures_past_the_cap(
    monkeypatch: pytest.MonkeyPatch,
    textures: FakeTextures,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("LUX_TEXTURE_CACHE_CAP", "3")
    display = RealImguiPopups(monkeypatch)
    try:
        for side in range(10, 20):
            _show(display, picture_file(tmp_path, side, side))
        live = len(textures.uploaded) - len(textures.deleted)
    finally:
        display.destroy()

    assert (len(textures.uploaded), live) == (10, 3)


def test_a_second_stacked_picture_is_not_squeezed_to_nothing(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    for name, side in (("one", 300), ("two", 200)):
        path = picture_file(tmp_path, side, side)
        display._push_second(
            "pic",
            name,
            [agent_element_factory().element_from_dict(_image(name, path))],
        )
    display.frames(8)

    second = painted_quad(textures.uploaded[-1])
    assert second.height >= 100


def _image(ident: str, path: str) -> dict[str, object]:
    return {"kind": "image", "id": ident, "path": path}


@pytest.mark.parametrize("side", [16, 64])
def test_a_small_picture_alone_in_its_window_is_centred(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path, side: int
) -> None:
    path = picture_file(tmp_path, side, side)
    # A title longer than the button row widens the window past it.
    frame = "a picture with a long title, wider than the four buttons"
    display.show_wire(frame, {"kind": "image", "id": "p", "path": path})
    display.frames(8)

    quad = _painted(textures)
    window = display.frame_window(frame)
    assert quad.x + quad.width / 2 == pytest.approx(
        window.pos.x + window.size.x / 2, abs=1.0
    )


def _inside(display: RealImguiPopups, frame: str, bottom: float) -> bool:
    window = display.frame_window(frame)
    return bottom <= window.pos.y + window.size.y


def test_a_stacked_picture_leaves_the_scene_after_it_in_view(
    display: RealImguiPopups,
    textures: FakeTextures,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows: list[float] = []
    button = imgui.button

    def record(label: str) -> bool:
        pressed = button(label)
        if label.startswith("after"):
            rows.append(imgui.get_item_rect_max().y)
        return pressed

    monkeypatch.setattr(imgui, "button", record)
    path = picture_file(tmp_path, 1280, 800)
    factory = agent_element_factory()
    # The picture arrives first and sizes the window; the other scene joins it.
    chart = factory.element_from_dict(_image("p", path))
    display._push_second("both", "chart", [chart])
    display.frames(8)
    buttons = [
        factory.element_from_dict(
            {"kind": "button", "id": f"b{i}", "label": f"after {i}"}
        )
        for i in range(5)
    ]
    display._push_second("both", "numbers", buttons)
    display.frames(8)
    height = display.frame_window("both").size.y
    quad = _painted(textures)
    display.frames(4)

    assert _inside(display, "both", quad.y + quad.height)
    assert _inside(display, "both", rows[-1])
    assert display.frame_window("both").size.y == height


def test_a_cut_picture_opens_a_frame_that_fits_its_long_alt_text(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    whole = Path(picture_file(tmp_path, 1600, 1000)).read_bytes()
    cut = tmp_path / "cut.png"
    cut.write_bytes(whole[: len(whole) // 2])
    display.show_wire(
        "pic", {"kind": "image", "id": "p", "path": str(cut), "alt": "word " * 60}
    )
    display.frames(8)

    window = display.frame_window("pic")
    assert textures.uploaded == []
    assert window.size.x < 600
    assert window.size.y < 250
    assert window.scroll_max.x == 0


def test_a_small_picture_has_room_to_zoom(
    display: RealImguiPopups, textures: FakeTextures, tmp_path: Path
) -> None:
    display.show_wire("pic", _image("p", picture_file(tmp_path, 64, 64)))
    display.frames(8)
    _point_at_picture(display, textures)

    _wheel(display, 6.0)

    window = display.frame_window("pic")
    zoomed = _painted(textures)
    assert zoomed.width > 140
    assert window.pos.y < zoomed.y
    assert _inside(display, "pic", zoomed.y + zoomed.height)


def test_a_picture_with_no_alt_text_says_so_and_reaches_the_error_log(
    display: RealImguiPopups,
    textures: FakeTextures,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written: list[str] = []
    errors: list[str] = []
    monkeypatch.setattr(imgui, "text_wrapped", written.append)

    def keep(_log: DisplayLog, _severity: str, message: str, _context: str) -> None:
        errors.append(message)

    monkeypatch.setattr(DisplayLog, "record_error", keep)
    fresh = RealImguiPopups(monkeypatch)
    fresh.show_wire("pic", _image("chart", str(tmp_path / "gone.png")))
    fresh.frames(8)

    assert textures.uploaded == []
    assert written[-1].startswith("This picture could not be shown")
    assert len(errors) == 1
    assert "chart" in errors[0]


def _data(width: int, height: int, *, orientation: int = 1) -> str:
    """Return a picture as the Hub sends it: inline, never a path."""
    held = io.BytesIO()
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = orientation
    Image.new("RGB", (width, height), (90, 120, 200)).save(held, "JPEG", exif=exif)
    return base64.b64encode(held.getvalue()).decode()


def _picture(data: str, name: str = "p") -> dict[str, object]:
    return {"kind": "image", "id": name, "data": data}


def _text(name: str) -> dict[str, object]:
    return {"kind": "text", "id": name, "content": "A caption."}


@pytest.mark.parametrize(("above", "below"), [(1, 0), (0, 1), (1, 1)])
def test_a_picture_takes_the_room_its_neighbours_leave_in_a_tile(
    display: RealImguiPopups, textures: FakeTextures, above: int, below: int
) -> None:
    specs = [_text(f"a{i}") for i in range(above)]
    specs.append(_picture(_data(1600, 900)))
    specs += [_text(f"b{i}") for i in range(below)]
    display.show_wire("pic", *specs)
    display.frames(12)

    window = display.frame_window("pic")
    quad = _painted(textures)
    # As wide or as tall as the tile allows, and nothing pushed out of view.
    fills = max(quad.width / window.size.x, quad.height / window.size.y)
    assert (fills > 0.85, window.scroll_max.y) == (True, 0)


def test_growing_a_floating_frame_grows_the_picture_beside_a_caption(
    display: RealImguiPopups, textures: FakeTextures
) -> None:
    display.show_wire(
        "pic",
        _text("a"),
        _picture(_data(1600, 900)),
        flags={"floating": True},
    )
    display.frames(12)
    opened = _painted(textures)

    imgui.set_window_size(display.frame_window("pic").name, imgui.ImVec2(900, 640))
    display.frames(8)

    assert 150 < opened.height < 450
    # The window is capped at three quarters of the screen's width, which then
    # bounds the picture.
    window = display.frame_window("pic")
    assert _painted(textures).width == pytest.approx(window.size.x - 26, abs=8)


def test_a_jpeg_with_an_orientation_tag_shows_upright(
    display: RealImguiPopups, textures: FakeTextures
) -> None:
    display.show_wire("pic", _picture(_data(400, 200, orientation=6)))
    display.frames(8)

    quad = _painted(textures)
    window = display.frame_window("pic")
    assert quad.height / quad.width == pytest.approx(2.0, abs=0.05)
    assert textures.sizes == [(200, 400)]
    assert window.size.y > window.size.x


def test_two_lone_picture_tabs_open_at_the_pictures_shape(
    display: RealImguiPopups, textures: FakeTextures
) -> None:
    for name in ("one", "two"):
        element = agent_element_factory().element_from_dict(
            _picture(_data(640, 400), name)
        )
        msg = SceneMessage(
            id=f"scene-{name}",
            elements=[element],
            frame_id="pic",
            frame_layout="tab",
            frame_flags={"floating": True},
            frame_owner_facts=(("Client", "lux"),),
        )
        display._server._wrap_abc_elements(msg)
        display._server._scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)
    display.frames(8)

    assert display.frame_window("pic").size.x > 640
    assert textures.uploaded


def test_a_picture_the_hub_sent_empty_says_why_in_the_error_log(
    display: RealImguiPopups,
    textures: FakeTextures,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[str] = []

    def keep(_log: DisplayLog, _severity: str, message: str, _context: str) -> None:
        errors.append(message)

    monkeypatch.setattr(DisplayLog, "record_error", keep)
    fresh = RealImguiPopups(monkeypatch)
    fresh.show_wire("pic", _picture(""))
    fresh.frames(4)

    assert len(errors) == 1
    assert "unreadable, not a picture, or over the size limit" in errors[0]


def _paragraph() -> dict[str, object]:
    return {"kind": "text", "id": "c", "content": "long caption words " * 40}


def _table(rows: int) -> dict[str, object]:
    cells = [[str(i), "x"] for i in range(rows)]
    return {"kind": "table", "id": "t", "columns": ["a", "b"], "rows": cells}


def _floating(
    display: RealImguiPopups, *specs: Mapping[str, object]
) -> imgui.internal.Window:
    display.show_wire("pic", *specs, flags={"floating": True})
    display.frames(20)
    return display.frame_window("pic")


@pytest.mark.parametrize("picture_first", [True, False])
@pytest.mark.parametrize("other", [_paragraph(), _table(40)], ids=["text", "table"])
def test_a_floating_picture_opens_at_full_size_beside_long_content(
    display: RealImguiPopups,
    textures: FakeTextures,
    other: dict[str, object],
    *,
    picture_first: bool,
) -> None:
    specs = [_picture(_data(1600, 900)), other]
    _floating(display, *(specs if picture_first else specs[::-1]))

    assert _painted(textures).height == pytest.approx(204, abs=10)


def test_content_past_the_screen_scrolls_under_a_full_size_picture(
    display: RealImguiPopups, textures: FakeTextures
) -> None:
    text = {"kind": "text", "id": "c", "content": "long caption words " * 600}
    window = _floating(display, _picture(_data(1600, 900)), text)

    assert (_painted(textures).height > 190, window.scroll_max.y > 0) == (True, True)


@pytest.mark.parametrize("other", [_paragraph(), _table(6)], ids=["text", "table"])
def test_a_floating_picture_shrinks_and_grows_back_without_creeping(
    display: RealImguiPopups,
    textures: FakeTextures,
    other: dict[str, object],
) -> None:
    window = _floating(display, _picture(_data(1600, 900)), other)
    heights: list[list[float]] = []
    for tall in (700, 320, 700):
        imgui.set_window_size(window.name, imgui.ImVec2(window.size.x, tall))
        display.frames(12)
        heights.append([])
        for _ in range(4):
            display.frames(1)
            heights[-1].append(_painted(textures).height)

    assert [len(set(seen)) for seen in heights] == [1, 1, 1]
    assert heights[1][0] < heights[0][0] == heights[2][0]
