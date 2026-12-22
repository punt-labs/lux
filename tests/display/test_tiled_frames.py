"""TiledFrames: one placement per pass, Fit All once and only while floating."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.tiled_frames import TiledFrames
from punt_lux.display.tiling.placement import Mode
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

_HUB = HubId.stub()


class _Imgui:
    """A scripted ImGui: a region at the origin and a pointer that never moves."""

    def get_cursor_screen_pos(self) -> Any:
        return SimpleNamespace(x=0.0, y=20.0)

    def get_content_region_avail(self) -> Any:
        return SimpleNamespace(x=1000.0, y=600.0)

    def is_popup_open(self, *_args: object) -> bool:
        return False

    def is_mouse_down(self, _button: int) -> bool:
        return False

    def is_mouse_released(self, _button: int) -> bool:
        return False

    PopupFlags_ = SimpleNamespace(any_popup_id=SimpleNamespace(value=0))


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
    return tiles.begin_pass(scenes.on_screen_frames(), cast("Any", _Imgui()))


def _key(name: str) -> HubScopedKey:
    return HubScopedKey(_HUB, name)


def test_a_pass_tiles_every_frame_on_screen() -> None:
    tiles, scenes = _tiles("a", "b")
    placement = _pass(tiles, scenes)
    assert [placement.placements[_key(n)].mode for n in "ab"] == [Mode.TILED] * 2


def test_the_newest_frame_is_the_selected_one() -> None:
    tiles, scenes = _tiles("a", "b")
    assert _pass(tiles, scenes).selected == _key("b")


def test_fit_all_lays_floating_frames_into_the_grid_for_one_pass() -> None:
    tiles, scenes = _tiles("a", "b")
    tiles.set_tiling(on=False)
    tiles.request_fit_all()
    assert _pass(tiles, scenes).placements[_key("a")].mode is Mode.FITTED
    assert _pass(tiles, scenes).placements[_key("a")].mode is Mode.FREE


def test_fit_all_leaves_tiles_alone_while_tiling_is_on() -> None:
    tiles, scenes = _tiles("a", "b")
    tiles.request_fit_all()
    assert _pass(tiles, scenes).placements[_key("a")].mode is Mode.TILED
    tiles.set_tiling(on=False)
    assert _pass(tiles, scenes).placements[_key("a")].mode is Mode.FREE


def test_toggling_tiling_flips_it() -> None:
    tiles, _ = _tiles("a")
    tiles.toggle_tiling()
    assert tiles.is_tiling is False


def test_tiles_stop_above_the_dock_bar_when_a_frame_is_docked() -> None:
    tiles, scenes = _tiles("a", "b")
    scenes.minimize("b")
    cell = _pass(tiles, scenes).placements[_key("a")].rect
    assert cell.y + cell.height <= 20.0 + 600.0 - 28.0
