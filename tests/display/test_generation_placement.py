"""Exercise the Display's arrival, placement, persistence and reporting paths."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.display.content_fits import ContentFits
from punt_lux.display.replica import PopupLedger, SceneReplica
from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiled_frames import TiledFrames
from punt_lux.display.tiling.tile_action import MoveToRoom, SwitchRoom, TileAction
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.operations.room_requests import RoomAccess
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from tests.display.test_frame_origin_rooms import _Imgui
from tests.hub.test_room_snapshot import Resident
from tests.rest._fakes import ForbiddenPort, make_facade

if TYPE_CHECKING:
    from pathlib import Path

    from punt_lux.display.replica import Frame
    from punt_lux.hub.hub_display import HubDisplay
    from punt_lux.wire.model.messages.remote_invocation import (
        RemoteEventHandlerInvocation,
    )

_REPORT = "report-" + "a" * 32
_PANEL = "owner\x1fdaily"


class _Display:
    def __init__(self, path: Path, pid: int = 1) -> None:
        self.hub = HubId("local.test", pid)
        self.events: list[RemoteEventHandlerInvocation] = []
        self.errors: list[str] = []
        self.scenes = SceneReplica(
            popups=PopupLedger(), on_scene_replaced=lambda _: None
        )
        self.tiles = TiledFrames(self.scenes, self.events.append, ContentFits())
        self.tiles.keep(lambda _, msg, __: self.errors.append(msg), RoomsFile(path))
        self.layout = self.tiles._layout
        self.layout.set_tiling(on=True)

    def paint(self) -> None:
        self.tiles.begin_pass(
            self.scenes.on_screen_frames(), _Imgui(), theme=LuxTheme.dark()
        )

    def show(self, name: str, serial: int = 1, room: str | None = None) -> Frame:
        msg = SceneMessage(
            id=name,
            frame_id=name,
            frame_room=room,
            frame_generation=FrameGeneration(boot=f"boot{self.hub.pid}", serial=serial),
            elements=[TextElement(id="data", content=str(serial))],
        )
        return self.install(msg)

    def install(self, msg: SceneMessage) -> Frame:
        self.scenes.handle_framed_scene(
            SceneMessage.from_dict(msg.to_dict()), 1, self.hub
        )
        self.paint()
        frame = self.scenes.frame(msg.frame_id, self.hub)
        assert frame is not None
        return frame

    def save(self) -> None:
        self.tiles.save()
        self.paint()
        assert not self.errors
        assert not self.layout.snapshot().ambiguous
        assert self.events[-1].value["layout_id"]

    def replicate(self, owner: Resident, name: str) -> Frame:
        sid = SceneId(ConnectionScopedId.compose(owner.scope.connection_id, name))
        return self.receive(owner.display, sid)

    def receive(self, hub: HubDisplay, sid: SceneId) -> Frame:
        msg = hub.frames.presentation_for(sid).message(
            sid, hub.scene_roots(sid), generation=hub.frames.generation_of(sid)
        )
        return self.install(msg)

    def deliver(self, store: HubStoreFactory) -> None:
        self.paint()
        self.save()
        for event in self.events:
            placement = RoomPlacement.model_validate(event.value)
            assert event.scene_id
            accepted = store.display.rooms.receive(
                event.element_id, event.scene_id, placement
            )
            assert accepted == bool(placement.layout_id)
        self.events.clear()


def test_first_paint_confirms_inherited_room_before_notifying_hub(
    tmp_path: Path,
) -> None:
    path = tmp_path / "rooms.json"
    desk = _Display(path)
    one = desk.layout.rooms.current.id
    desk.show(_PANEL, room=one)
    assert desk.events[0].value["room"] == one
    assert desk.events[0].value["layout_id"] == RoomsFile(path).read()["layout_id"]
    saved = RoomsContent.from_dict(RoomsFile(path).read())
    assert any(p.place.frame == _PANEL and p.room == one for p in saved.layout.places)


def test_failed_first_paint_save_withholds_room(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _Display(tmp_path / "rooms.json")

    def fail(_file: RoomsFile, _data: object) -> None:
        raise PermissionError("read-only")

    monkeypatch.setattr(RoomsFile, "write", fail)
    desk.show(_PANEL, room=desk.layout.rooms.current.id)
    assert not desk.events[0].value["layout_id"]
    assert desk.errors


def test_late_blank_cannot_remove_a_reopened_frame(tmp_path: Path) -> None:
    display = _Display(tmp_path / "rooms.json")
    old = display.show(_PANEL).scenes[_PANEL].frame_generation
    current = display.show(_PANEL, serial=2)
    blank = SceneMessage(id=_PANEL, frame_id=_PANEL, frame_generation=old, elements=[])
    display.scenes.handle_framed_scene(
        SceneMessage.from_dict(blank.to_dict()), 1, display.hub
    )
    assert display.scenes.frame(_PANEL, display.hub) is current
    assert current.scenes[_PANEL].frame_generation.serial == 2


def test_restored_report_is_readable_after_both_processes_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    path = tmp_path / "rooms.json"
    receipt: dict[str, str] = {}
    for pid in (1, 2):
        store = HubStoreFactory(GraceSetting(GracePeriod.default()))
        hub = store.display
        operations = make_facade(
            factory=store,
            display_port=ForbiddenPort(),
            rooms=RoomAccess(hub, hub.rooms),
        )
        operations.reports.restore()
        desk = _Display(path, pid)
        reader = Resident(store, "Reader")
        anchor = desk.replicate(reader, "anchor")
        if pid == 1:
            desk.layout.select(anchor.key)
            desk.tiles.apply(MoveToRoom(2))
            receipt = operations.reports.publish(
                {
                    "request": "1" * 64,
                    "proof": "2" * 64,
                    "name": "Daily",
                    "elements": [{"kind": "text", "content": "Backups complete"}],
                }
            )
        desk.deliver(store)
        sid = SceneId(receipt["frame"])
        assert hub.rooms.frame_room(sid) is None
        report = desk.receive(hub, sid)
        if pid == 1:
            assert report.is_docked
            desk.deliver(store)
            assert "Daily" not in reader.client.get("/frames").text
            desk.tiles.apply(SwitchRoom(2))
            assert desk.scenes.raise_frame(sid, desk.hub)
            desk.paint()
            desk.tiles.apply(SwitchRoom(1))
        desk.deliver(store)
        assert not report.is_docked and desk.tiles.current_room == 1
        frames = reader.client.get("/frames").json()["frames"]
        (daily,) = [item for item in frames if item["provenance"]["passive"]]
        page = reader.client.get("/frames/" + daily["frame_id"])
        assert page.is_success and "Backups complete" in page.text


def test_readers_follow_the_reopened_panel_after_display_confirmation(
    tmp_path: Path,
) -> None:
    store = HubStoreFactory(GraceSetting(GracePeriod.default()))
    desk = _Display(tmp_path / "rooms.json")
    alice, bob = Resident(store, "Alice"), Resident(store, "Bob")
    for client in (alice, bob):
        anchor = desk.replicate(client, "anchor")
        desk.layout.select(anchor.key)
        desk.tiles.apply(MoveToRoom(2))
        desk.deliver(store)
    alice.show("daily")
    desk.replicate(alice, "daily")
    desk.deliver(store)
    assert "daily" in bob.client.get("/frames").text
    assert alice.client.delete("/scenes/daily").is_success
    desk.tiles.apply(SwitchRoom(2))
    anchor = desk.replicate(alice, "anchor")
    desk.layout.select(anchor.key)
    desk.tiles.apply(MoveToRoom(1))
    desk.deliver(store)
    alice.show("daily")
    # Only the final contents of the coalesced scene reach this Display.
    desk.replicate(alice, "daily")
    desk.deliver(store)
    assert desk.tiles.current_room == 2
    old = bob.client.get("/frames")
    assert old.is_success and "daily" not in old.text
    assert "daily" in alice.client.get("/frames").text


@pytest.mark.parametrize("name", [_PANEL, _REPORT])
@pytest.mark.parametrize("docked", [True, False])
def test_manifest_and_return_in_one_pass(
    tmp_path: Path, name: str, docked: bool
) -> None:
    desk = _Display(tmp_path / "rooms.json")
    one = desk.layout.rooms.current.id
    two = desk.layout.rooms.room(2).id
    report = name == _REPORT
    desk.show(name, room=None if report else one)
    if report:
        assert desk.scenes.raise_frame(name, desk.hub)
        desk.paint()
    if docked:
        desk.tiles.apply(TileAction.DOCK_FRAME)
        desk.paint()
    desk.save()
    desk.scenes.departure.sweep.run(desk.hub, frozenset(), frozenset({desk.hub}))
    frame = desk.show(name, 1 if report else 2, None if report else two)
    assert desk.layout.assigned(frame.key) == (one if report else two)
    assert frame.is_docked == (report and docked)
    desk.save()


@pytest.mark.parametrize("restart", [False, True])
@pytest.mark.parametrize("docked", [False, True])
def test_reopen_in_another_room_without_an_intervening_blank(
    tmp_path: Path, restart: bool, docked: bool
) -> None:
    path = tmp_path / "rooms.json"
    desk = _Display(path)
    one = desk.layout.rooms.current.id
    two = desk.layout.rooms.room(2).id
    desk.show(_PANEL, room=one)
    if docked:
        desk.tiles.apply(TileAction.DOCK_FRAME)
        desk.paint()
    desk.save()
    if restart:
        desk = _Display(path)
    frame = desk.show(_PANEL, 2, two)
    assert desk.layout.assigned(frame.key) == two
    assert not frame.is_docked
    assert desk.tiles.current_room == 1
    desk.save()
    assert desk.events[-1].value["room"] == two
    assert not desk.events[-1].value["user_placed"]


@pytest.mark.parametrize("pid", [1, 2])
def test_same_showing_or_restarted_hub_preserves_user_move(
    tmp_path: Path, pid: int
) -> None:
    path = tmp_path / "rooms.json"
    desk = _Display(path)
    one = desk.layout.rooms.current.id
    frame = desk.show(_PANEL, room=one)
    desk.tiles.apply(MoveToRoom(2))
    two = desk.layout.assigned(frame.key)
    assert two != one
    desk.show(_PANEL, room=one)
    desk.save()
    assert desk.events[-1].value["room"] == two
    desk = _Display(path, pid)
    frame = desk.show(_PANEL, pid, one)
    desk.save()
    assert desk.layout.assigned(frame.key) == two
    assert desk.events[-1].value["user_placed"]


@pytest.mark.parametrize("kind", ["new", "tiled", "floating", "docked", "shelved"])
@pytest.mark.parametrize("pid", [1, 2])
def test_report_returns_once_without_visiting_its_room(
    tmp_path: Path, kind: str, pid: int
) -> None:
    path = tmp_path / "rooms.json"
    desk = _Display(path)
    assert desk.show(_REPORT).is_docked
    if kind != "new":
        assert desk.scenes.raise_frame(_REPORT, desk.hub)
        desk.paint()
        if kind in ("floating", "shelved"):
            desk.tiles.apply(TileAction.TOGGLE_FLOAT)
        if kind in ("docked", "shelved"):
            desk.tiles.apply(TileAction.DOCK_FRAME)
        desk.paint()
    desk.tiles.apply(SwitchRoom(2))
    desk.save()
    (before,) = desk.layout.snapshot().places
    desk = _Display(path, pid)
    report = desk.show(_REPORT)
    assert not desk.layout.snapshot().ambiguous
    assert report.is_docked == (kind in ("new", "docked", "shelved"))
    assert desk.layout.assigned(report.key) == before.room
    assert desk.tiles.current_room == 2
    desk.save()
    assert desk.events[-1].value["room"] == before.room
    assert desk.events[-1].value["minimized"] == report.is_docked
    count = len(desk.events)
    desk.tiles.apply(SwitchRoom(1))
    desk.show(_REPORT)
    desk.save()
    assert len(desk.events) == count
    assert desk.layout.snapshot().places == (before,)
