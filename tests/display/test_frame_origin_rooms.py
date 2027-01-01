"""A new frame opens in the Room that holds the terminal it was sent from."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiled_frames import TiledFrames
from punt_lux.display.tiling.placement import Mode
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom, TileAction
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.messages.remote_invocation import RemoteEventHandlerInvocation
from punt_lux.wire.model.terminal_origin import TerminalOrigin

_HUB = HubId.stub()
_SESSION = "0a1b2c3d.1"


class _Imgui:
    """A scripted ImGui: a region at the origin and a pointer that never moves."""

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

    def get_io(self) -> Any:
        return SimpleNamespace(input_queue_characters=[], key_ctrl=False)

    def is_key_pressed(self, _key: object) -> bool:
        return False


class _Desk:
    """A terminal in Room 1, and the frames sent to the Display after it."""

    def __init__(self) -> None:
        self.scenes = SceneReplica(
            popups=PopupLedger(), on_scene_replaced=lambda _ids: None
        )
        self.events: list[RemoteEventHandlerInvocation] = []
        self.tiles = TiledFrames(self.scenes, self.events.append, ContentFits())
        self.send("term", TerminalElement(id="t", session=_SESSION))

    def send(
        self,
        name: str,
        element: Any = None,
        origin: str = "",
        *,
        room: str | None = None,
    ) -> Any:
        msg = SceneMessage(
            id=f"s-{name}",
            elements=[element or TextElement(id=f"t-{name}", content=name)],
            frame_id=name,
            frame_generation=FrameGeneration(boot="boot", serial=1),
            frame_origin=TerminalOrigin.parse(origin),
            frame_room=room,
        )
        self.scenes.handle_framed_scene(msg, owner_fd=1, hub=_HUB)
        return self.render()

    def render(self) -> Any:
        return self.tiles.begin_pass(
            self.scenes.on_screen_frames(), cast("Any", _Imgui()), theme=LuxTheme.dark()
        )

    def go(self, number: int) -> Any:
        self.tiles.apply(SwitchRoom(number))
        return self.render()

    def room(self, name: str) -> int:
        return self.tiles.room_of(_key(name))

    def marked(self) -> list[int]:
        return [e.number for e in self.tiles.room_entries() if e.is_marked]


def _key(name: str) -> HubScopedKey:
    return HubScopedKey(_HUB, name)


def test_launch_uses_the_original_room_and_only_the_writer_loses_its_seat() -> None:
    desk = _Desk()
    blue = desk.events[0].value["room"]
    desk.go(2)
    for name, seat in (("panel", False), ("browser", True)):
        msg = SceneMessage(
            id=name,
            frame_id=name,
            launch_seat=seat,
            frame_room=blue,
            elements=[TextElement(id="s", content=name)],
            frame_generation=FrameGeneration(boot="boot", serial=2),
        )
        desk.scenes.handle_framed_scene(
            SceneMessage.from_dict(msg.to_dict()), owner_fd=1, hub=_HUB
        )
        desk.render()
        assert desk.room(name) == 1
        assert desk.tiles.current_room == 2
        desk.scenes.minimize(name)
        desk.render()
        assert desk.events[-1].value["minimized"]
        assert desk.events[-1].value["room"] == ("" if seat else blue)


def test_only_changed_placements_reach_the_owning_hub() -> None:
    desk = _Desk()
    (initial,) = desk.events
    assert initial.action == "room_placement"
    assert initial.hub_token == _HUB.wire_token
    desk.go(2)
    desk.go(1)
    assert desk.events == [initial]
    desk.tiles.apply(MoveToRoom(3))
    desk.render()
    moved = desk.events[-1]
    assert moved.value["room"] != initial.value["room"]
    assert moved.value["serial"] > initial.value["serial"]
    desk.scenes.minimize("term")
    desk.render()
    assert desk.events[-1].value["minimized"]
    assert desk.events[-1].value["room"] == ""


def test_a_frame_from_a_terminal_opens_in_that_terminals_room() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("table", origin=_SESSION)
    assert desk.room("table") == 1


def test_a_frame_from_another_room_leaves_view_selection_and_keys() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("mine")
    placement = desk.send("table", origin=_SESSION)
    assert desk.tiles.current_room == 2
    assert desk.tiles.selected == _key("mine")
    assert placement.placements[_key("table")].mode is Mode.HIDDEN


def test_the_room_is_marked_until_it_is_visited() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("table", origin=_SESSION)
    assert desk.marked() == [1]
    desk.go(1)
    desk.go(2)
    assert desk.marked() == []


def test_the_return_puts_the_selection_where_it_was_left() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("table", origin=_SESSION)
    desk.go(1)
    assert desk.tiles.selected == _key("term")


def test_a_full_screen_terminal_stays_full_screen() -> None:
    desk = _Desk()
    desk.tiles.apply(TileAction.TOGGLE_FULLSCREEN)
    desk.go(2)
    desk.send("table", origin=_SESSION)
    placement = desk.go(1)
    assert placement.placements[_key("term")].mode is Mode.FULLSCREEN


def test_a_moved_terminal_takes_the_next_frame_with_it() -> None:
    desk = _Desk()
    desk.send("first", origin=_SESSION)
    desk.tiles.raised(_key("term"))
    desk.tiles.apply(MoveToRoom(3))
    desk.go(2)
    desk.send("second", origin=_SESSION)
    assert (desk.room("first"), desk.room("second")) == (1, 3)


def test_an_update_never_moves_a_frame() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("plain")
    desk.send("plain", origin=_SESSION)
    assert desk.room("plain") == 2


def test_explicitly_unplaced_output_waits_in_dock_until_user_undocks() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("report", origin="0a1b2c3d.99", room="")
    frame = desk.scenes.frame("report", _HUB)
    assert frame is not None and frame.is_docked
    desk.go(3)
    assert frame.is_docked
    desk.tiles.undock_last()
    desk.render()
    restored = desk.scenes.frame("report", _HUB)
    assert restored is not None and not restored.is_docked
    assert desk.room("report") == 3


def test_an_unknown_terminal_opens_in_the_room_on_screen() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("table", origin="0a1b2c3d.99")
    assert desk.room("table") == 2
    assert desk.marked() == []


def test_a_docked_terminal_opens_in_the_room_on_screen() -> None:
    desk = _Desk()
    desk.tiles.apply(TileAction.DOCK_FRAME)
    desk.render()
    desk.go(2)
    desk.send("table", origin=_SESSION)
    assert desk.room("table") == 2


def test_a_closed_terminal_opens_in_the_room_on_screen() -> None:
    desk = _Desk()
    desk.scenes.dispose_frame("term", _HUB)
    desk.go(2)
    desk.send("table", origin=_SESSION)
    assert desk.room("table") == 2


def test_an_undocked_frame_joins_the_room_on_screen() -> None:
    desk = _Desk()
    desk.send("table", origin=_SESSION)
    desk.tiles.raised(HubScopedKey(_HUB, "table"))
    desk.tiles.apply(TileAction.DOCK_FRAME)
    desk.render()
    desk.go(2)
    desk.tiles.undock_last()
    desk.render()
    assert desk.room("table") == 2


def _marked_by(*names: str) -> _Desk:
    """A desk in Room 2 after ``names`` opened in Room 1 unseen."""
    desk = _Desk()
    desk.go(2)
    for name in names:
        desk.send(name, origin=_SESSION)
    return desk


def test_closing_the_unseen_frame_takes_the_mark() -> None:
    desk = _marked_by("table")
    desk.scenes.dispose_frame("table", _HUB)
    desk.render()
    assert desk.marked() == []


def test_docking_the_unseen_frame_takes_the_mark() -> None:
    desk = _marked_by("table")
    desk.scenes.minimize("table")
    desk.render()
    assert desk.marked() == []


def test_one_of_two_unseen_frames_leaving_keeps_the_mark() -> None:
    desk = _marked_by("table", "plot")
    desk.scenes.dispose_frame("table", _HUB)
    desk.render()
    assert desk.marked() == [1]


def test_a_saved_place_beats_the_origin() -> None:
    desk = _Desk()
    desk.go(2)
    desk.send("table")
    others = [f for f in desk.scenes.on_screen_frames() if f.frame_id != "table"]
    # Lost, not closed: the layout keeps its place in Room 2.
    desk.tiles.begin_pass(others, cast("Any", _Imgui()), theme=LuxTheme.dark())
    desk.go(1)
    desk.send("table", origin=_SESSION)
    assert desk.room("table") == 2
