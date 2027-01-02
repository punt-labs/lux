"""TiledFrames: one placement per pass, and Tile All tiles every frame once."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiled_frames import TiledFrames
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.wire.model import (
    RemoteEventHandlerInvocation,
    SceneMessage,
    TextElement,
)
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_HUB = HubId.stub()

_THEME = LuxTheme.dark()


class _Imgui:
    """A scripted ImGui: a region at the origin and a pointer that never moves."""

    def get_main_viewport(self) -> Any:
        return SimpleNamespace(
            work_pos=SimpleNamespace(x=0.0, y=20.0),
            work_size=SimpleNamespace(x=1000.0, y=600.0),
        )

    def is_popup_open(self, *_args: object) -> bool:
        return False

    def is_mouse_down(self, _button: int) -> bool:
        return False

    def is_mouse_released(self, _button: int) -> bool:
        return False

    def is_any_mouse_down(self) -> bool:
        return False

    PopupFlags_ = SimpleNamespace(any_popup_id=SimpleNamespace(value=0))

    Key = SimpleNamespace(
        **{
            name: name
            for name in (
                *("enter", "keypad_enter", "tab", "backspace", "delete", "escape"),
                *("left_arrow", "right_arrow", "up_arrow", "down_arrow"),
                *("home", "end", "page_up", "page_down"),
            )
        }
    )

    def get_io(self) -> Any:
        return SimpleNamespace(input_queue_characters=[], key_ctrl=False)

    def is_key_pressed(self, _key: object) -> bool:
        return False


def _tiles(*names: str) -> tuple[TiledFrames, SceneReplica]:
    scenes = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _ids: None)
    for name in names:
        msg = SceneMessage(
            id=f"s-{name}",
            elements=[TextElement(id=f"t-{name}", content="x")],
            frame_id=name,
        )
        scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)
    return TiledFrames(scenes, lambda _event: None, ContentFits()), scenes


def _pass(tiles: TiledFrames, scenes: SceneReplica) -> Any:
    return tiles.begin_pass(
        scenes.on_screen_frames(), cast("Any", _Imgui()), theme=_THEME
    )


def _key(name: str) -> HubScopedKey:
    return HubScopedKey(_HUB, name)


def test_a_pass_tiles_every_frame_on_screen() -> None:
    tiles, scenes = _tiles("a", "b")
    placement = _pass(tiles, scenes)
    assert [placement.placements[_key(n)].mode for n in "ab"] == [Mode.TILED] * 2


def _select_b(tiles: TiledFrames, scenes: SceneReplica) -> None:
    """Place the frames, then select the second one, as a menu pick does."""
    _pass(tiles, scenes)
    tiles.raised(_key("b"))


def test_the_first_frame_stays_selected_as_another_arrives() -> None:
    tiles, scenes = _tiles("a", "b")
    assert _pass(tiles, scenes).selected == _key("a")


def test_tile_all_tiles_a_floating_frame() -> None:
    tiles, scenes = _tiles("a", "b")
    _select_b(tiles, scenes)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    assert _pass(tiles, scenes).placements[_key("b")].mode is not Mode.TILED
    assert tiles.can_tile_all is True
    tiles.tile_all()
    assert _pass(tiles, scenes).placements[_key("b")].mode is Mode.TILED
    assert tiles.can_tile_all is False


def test_tile_all_undocks_a_docked_frame_and_tiles_it() -> None:
    tiles, scenes = _tiles("a", "b")
    _pass(tiles, scenes)
    scenes.minimize("b")
    _pass(tiles, scenes)
    tiles.tile_all()
    assert scenes.frame("b", _HUB).is_on_screen is True  # type: ignore[union-attr]
    assert _pass(tiles, scenes).placements[_key("b")].mode is Mode.TILED


def test_tile_all_tiles_a_frame_that_floats_by_default() -> None:
    tiles, scenes = _tiles("a")
    msg = SceneMessage(
        id="s-f",
        elements=[TextElement(id="t-f", content="x")],
        frame_id="f",
        frame_flags={"floating": True},
    )
    scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)
    assert _pass(tiles, scenes).placements[_key("f")].mode is not Mode.TILED
    tiles.tile_all()
    assert _pass(tiles, scenes).placements[_key("f")].mode is Mode.TILED


def test_tile_all_changes_nothing_for_one_pass_only() -> None:
    tiles, scenes = _tiles("a", "b")
    _select_b(tiles, scenes)
    tiles.tile_all()
    _pass(tiles, scenes)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    assert _pass(tiles, scenes).placements[_key("b")].mode is not Mode.TILED


def test_toggling_tiling_flips_it() -> None:
    tiles, _ = _tiles("a")
    tiles.toggle_tiling()
    assert tiles.is_tiling is False


def test_a_pass_tells_each_tile_whether_to_paint_its_name() -> None:
    tiles, scenes = _tiles("a")
    frames = scenes.on_screen_frames()
    imgui = cast("Any", _Imgui())
    assert tiles.begin_pass(frames, imgui, theme=_THEME).shows_names is True
    hidden = tiles.begin_pass(frames, imgui, theme=_THEME, shows_names=False)
    assert hidden.shows_names is False


def test_tiles_stop_above_the_dock_bar_when_a_frame_is_docked() -> None:
    tiles, scenes = _tiles("a", "b")
    scenes.minimize("b")
    cell = _pass(tiles, scenes).placements[_key("a")].rect
    assert cell.y + cell.height <= 20.0 + 600.0 - 28.0


def _closable(
    name: str, emitted: list[RemoteEventHandlerInvocation]
) -> tuple[TiledFrames, SceneReplica]:
    scenes = SceneReplica(popups=PopupLedger(), on_scene_replaced=lambda _ids: None)
    msg = SceneMessage(
        id=f"s-{name}",
        elements=[TextElement(id=f"t-{name}", content="x")],
        frame_id=name,
        frame_end_action="hub_remove",
    )
    scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)
    return TiledFrames(scenes, emitted.append, ContentFits()), scenes


def test_the_close_chord_sends_the_end_request_the_close_button_sends() -> None:
    emitted: list[RemoteEventHandlerInvocation] = []
    tiles, scenes = _closable("a", emitted)
    _pass(tiles, scenes)
    (report,) = emitted
    assert (report.action, report.element_id, report.scene_id, report.hub_token) == (
        "room_placement",
        "a",
        "s-a",
        _HUB.wire_token,
    )
    emitted.clear()
    tiles.apply(TileAction.CLOSE)
    frame = scenes.frame("a", _HUB)
    assert frame is not None
    (sent,) = emitted
    expected = frame.end_request()
    assert (sent.action, sent.scene_id, sent.hub_token) == (
        expected.action,
        expected.scene_id,
        expected.hub_token,
    )


class _Painted(_Imgui):
    """A scripted ImGui whose window was moved and sized by the user's hand."""

    def get_window_pos(self) -> Any:
        return SimpleNamespace(x=50.0, y=60.0)

    def get_window_size(self) -> Any:
        return SimpleNamespace(x=400.0, y=300.0)


def test_a_tile_floated_by_the_toggle_opens_afresh_at_its_content_size() -> None:
    tiles, scenes = _tiles("a", "b")
    _select_b(tiles, scenes)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    assert _pass(tiles, scenes).placements[_key("b")].mode is Mode.FREE_AGAIN
    assert _pass(tiles, scenes).placements[_key("b")].mode is Mode.FREE


def test_a_float_the_user_sized_returns_to_that_rect_after_a_tile() -> None:
    tiles, scenes = _tiles("a", "b")
    _select_b(tiles, scenes)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    _pass(tiles, scenes)
    floated = next(f for f in scenes.on_screen_frames() if f.frame_id == "b")
    tiles.painted(floated, cast("Any", _Painted()), is_open=True)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    assert _pass(tiles, scenes).placements[_key("b")].mode is Mode.TILED
    tiles.apply(TileAction.TOGGLE_FLOAT)
    returned = _pass(tiles, scenes).placements[_key("b")]
    assert (returned.mode, returned.rect) == (Mode.RETURNING, Rect(50, 60, 400, 300))


def test_tile_all_is_unavailable_while_every_frame_is_tiled_and_on_screen() -> None:
    tiles, scenes = _tiles("a", "b")
    _pass(tiles, scenes)
    assert tiles.can_tile_all is False


def test_tile_all_is_available_with_a_floating_frame() -> None:
    tiles, scenes = _tiles("a", "b")
    _pass(tiles, scenes)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    _pass(tiles, scenes)
    assert tiles.can_tile_all is True


def test_tile_all_is_available_with_a_docked_frame() -> None:
    tiles, scenes = _tiles("a", "b")
    _pass(tiles, scenes)
    scenes.minimize("b")
    _pass(tiles, scenes)
    assert tiles.can_tile_all is True


def test_tile_all_is_unavailable_while_tiling_is_off() -> None:
    tiles, scenes = _tiles("a", "b")
    _pass(tiles, scenes)
    scenes.minimize("b")
    tiles.toggle_tiling()
    assert tiles.can_tile_all is False


def _unexpected_error(severity: str, category: str, message: str) -> None:
    raise AssertionError(f"{severity} {category}: {message}")


def _restarted(path: Path, *names: str) -> tuple[TiledFrames, SceneReplica]:
    tiles, scenes = _tiles(*names)
    tiles.keep(_unexpected_error, RoomsFile(path))
    return tiles, scenes


def test_a_float_returns_after_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    tiles, scenes = _restarted(path, "a", "b")
    _select_b(tiles, scenes)
    tiles.apply(TileAction.TOGGLE_FLOAT)
    _pass(tiles, scenes)
    frame = next(f for f in scenes.on_screen_frames() if f.frame_id == "b")
    window = SimpleNamespace(
        get_window_pos=lambda: SimpleNamespace(x=300.0, y=200.0),
        get_window_size=lambda: SimpleNamespace(x=420.0, y=260.0),
    )
    tiles.painted(frame, window, is_open=True)
    tiles.save()

    after, shown = _restarted(path, "b", "a")
    placements = _pass(after, shown).placements

    returned = placements[_key("b")]
    assert (returned.mode, returned.rect) == (Mode.RETURNING, Rect(300, 200, 420, 260))


class _Typing(_Imgui):
    """A scripted ImGui with one character typed this pass."""

    def get_io(self) -> Any:
        return SimpleNamespace(input_queue_characters=[ord("x")], key_ctrl=False)


def test_typing_keeps_a_returning_frame_from_taking_the_keys(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    tiles, scenes = _restarted(path, "a", "b")
    _pass(tiles, scenes)
    tiles.raised(_key("a"))
    _pass(tiles, scenes)
    tiles.save()
    after, shown = _restarted(path, "b")
    _pass(after, shown)
    after.begin_pass(shown.on_screen_frames(), cast("Any", _Typing()), theme=_THEME)
    msg = SceneMessage(
        id="s-a", elements=[TextElement(id="t-a", content="x")], frame_id="a"
    )
    shown.handle_framed_scene(msg, owner_fd=1, hub=_HUB)

    assert _pass(after, shown).selected == _key("b")


def test_a_scene_closed_in_the_replica_loses_its_place(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    tiles, scenes = _restarted(path, "a", "b")
    _pass(tiles, scenes)
    closing = SceneMessage(id="s-a", elements=[], frame_id="a")
    scenes.handle_framed_scene(closing, owner_fd=1, hub=_HUB)

    _pass(tiles, scenes)
    tiles.save()

    assert [p["frame"][-1] for p in json.loads(path.read_text())["places"]] == ["b"]
