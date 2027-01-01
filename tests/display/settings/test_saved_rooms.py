"""SavedRooms: what rooms.json holds, and a bad or unwritable file."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from punt_lux.display.settings.rooms_content import RoomsContent
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.display.settings.saved_rooms import SavedRooms
from punt_lux.display.tiling.layout_snapshot import (
    AbsentPlace,
    LayoutSnapshot,
    SavedRoom,
)
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model.geometry import Rect

PLACE = PlaceKey("host", "frame")


def content(current: int = 1) -> RoomsContent:
    room = SavedRoom("r1", 1, (PLACE,), {"frame": PLACE.to_wire()})
    place = AbsentPlace(PLACE, "tiled", "r1")
    return RoomsContent(
        LayoutSnapshot(current, (room,), (place,)), {PLACE: Rect(1, 2, 3, 4)}
    )


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Errors(list[str]):
    def __call__(self, severity: str, message: str, context: str) -> None:
        self.append(message)


def opened(path: Path, errors: Errors, clock: Clock | None = None) -> SavedRooms:
    saved = SavedRooms(clock or Clock())
    saved.open(RoomsFile(path), errors)
    return saved


def settle(saved: SavedRooms, clock: Clock, held: RoomsContent) -> None:
    """Hold held until it has been still long enough to be written."""
    saved.hold(held)
    clock.now += 1.5
    saved.hold(held)


def kept(path: Path, errors: Errors, held: RoomsContent) -> None:
    clock = Clock()
    settle(opened(path, errors, clock), clock, held)


def test_what_is_held_is_read_back(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    kept(path, Errors(), content(current=3))
    assert SavedRooms().open(RoomsFile(path), Errors()) == content(current=3)


@pytest.mark.parametrize("legacy", [False, True])
def test_layout_id_exists_before_first_change_and_survives_restart(
    tmp_path: Path, legacy: bool
) -> None:
    path = tmp_path / "rooms.json"
    if legacy:
        RoomsFile(path).write(content().to_dict() | {"additional": 42})
    saved = opened(path, Errors())
    initial = json.loads(path.read_text())
    ident = initial["layout_id"]
    assert UUID(ident).hex == ident
    assert UUID(ident).version == 4
    if legacy:
        assert initial["additional"] == 42
    saved.hold(content(2))
    saved.save_owed()
    opened(path, Errors())
    assert json.loads(path.read_text())["layout_id"] == ident
    other = tmp_path / "other.json"
    opened(other, Errors())
    assert json.loads(other.read_text())["layout_id"] != ident


def test_a_failed_first_identity_write_retries_the_same_uuid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "rooms.json"
    errors, clock = Errors(), Clock()
    attempts: list[object] = []
    original = RoomsFile.write

    def write(file: RoomsFile, held: dict[str, object]) -> None:
        attempts.append(held.get("layout_id"))
        if len(attempts) == 1:
            raise PermissionError("read only")
        original(file, held)

    monkeypatch.setattr(RoomsFile, "write", write)
    saved = opened(path, errors, clock)
    assert len(errors) == 1 and not path.exists()
    clock.now += 2
    saved.hold(content(2))
    ident = json.loads(path.read_text())["layout_id"]
    assert attempts == [ident, ident]


def test_an_unchanged_layout_is_not_written_again(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    clock = Clock()
    saved = opened(path, Errors(), clock)
    settle(saved, clock, content())
    path.unlink()
    settle(saved, clock, content())
    assert not path.exists()


def test_keys_it_does_not_know_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    kept(path, Errors(), content())
    held = json.loads(path.read_text())
    path.write_text(json.dumps({**held, "later": 7}))
    kept(path, Errors(), content(current=2))
    assert json.loads(path.read_text())["later"] == 7


@pytest.mark.parametrize(
    "bad",
    [
        "{not json",
        "[1, 2]",
        '{"version": 1, "current": 99, "rooms": [], "layout": {}, "places": []}',
    ],
)
def test_a_bad_file_is_set_aside_and_warned_of(tmp_path: Path, bad: str) -> None:
    path = tmp_path / "rooms.json"
    path.write_text(bad)
    errors = Errors()
    clock = Clock()
    saved = opened(path, errors, clock)
    assert (tmp_path / "rooms.json.unread").read_text() == bad
    assert len(errors) == 1
    settle(saved, clock, content())
    assert SavedRooms().open(RoomsFile(path), Errors()) == content()


def test_an_unwritable_file_warns_once_and_is_retried(tmp_path: Path) -> None:
    blocker = tmp_path / "home"
    blocker.write_text("a file where the directory should be")
    errors, clock = Errors(), Clock()
    saved = opened(blocker / "rooms.json", errors, clock)
    errors.clear()
    settle(saved, clock, content())
    settle(saved, clock, content(current=2))
    assert len(errors) == 1
    blocker.unlink()
    clock.now += 100.0
    saved.hold(content(current=2))
    assert SavedRooms().open(RoomsFile(blocker / "rooms.json"), Errors()) == content(2)


def test_a_room_entry_keeps_the_keys_it_does_not_know(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    kept(path, Errors(), content())
    held = json.loads(path.read_text())
    held["rooms"][0]["colour"] = "teal"
    held["layout"]["r1"]["later"] = 7
    path.write_text(json.dumps(held))

    kept(path, Errors(), content(current=2))

    after = json.loads(path.read_text())
    assert (after["rooms"][0]["colour"], after["layout"]["r1"]["later"]) == ("teal", 7)


def test_a_removed_name_is_not_brought_back_from_the_file(
    tmp_path: Path,
) -> None:
    path = tmp_path / "rooms.json"
    kept(path, Errors(), content())
    held = json.loads(path.read_text())
    held["rooms"][0]["name"] = "ops"
    path.write_text(json.dumps(held))

    kept(path, Errors(), content(current=2))

    assert json.loads(path.read_text())["rooms"][0]["name"] == ""


@pytest.mark.parametrize("version", [2, "1", None, True])
def test_a_version_it_cannot_read_is_set_aside(tmp_path: Path, version: object) -> None:
    path = tmp_path / "rooms.json"
    kept(path, Errors(), content())
    newer = json.dumps({**json.loads(path.read_text()), "version": version})
    path.write_text(newer)
    errors = Errors()

    opened(path, errors)

    assert ((tmp_path / "rooms.json.unread").read_text(), len(errors)) == (newer, 1)


def test_a_file_unreadable_at_start_is_set_aside_before_it_is_written_over(
    tmp_path: Path,
) -> None:
    path = tmp_path / "rooms.json"
    path.write_text("the user's earlier layout")
    path.chmod(0o000)
    clock = Clock()
    saved = opened(path, Errors(), clock)

    settle(saved, clock, content())

    unread = tmp_path / "rooms.json.unread"
    unread.chmod(0o600)
    assert unread.read_text() == "the user's earlier layout"


def test_a_bad_file_that_cannot_be_moved_is_never_written_over(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_file: RoomsFile) -> Path:
        raise PermissionError("read-only")

    monkeypatch.setattr(RoomsFile, "set_aside", refuse)
    path = tmp_path / "rooms.json"
    path.write_text("{not json")
    errors, clock = Errors(), Clock()
    saved = opened(path, errors, clock)

    for current in range(1, 8):
        settle(saved, clock, content(current))
        clock.now += 100.0

    assert (path.read_text(), len(errors)) == ("{not json", 2)


def test_changes_that_keep_coming_are_written_once_they_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes: list[object] = []
    write = RoomsFile.write

    def count(file: RoomsFile, held: dict[str, object]) -> None:
        write(file, held)
        writes.append(held)

    monkeypatch.setattr(RoomsFile, "write", count)
    clock = Clock()
    saved = opened(tmp_path / "rooms.json", Errors(), clock)
    # The initial layout ID must be durable before the first user change.
    assert len(writes) == 1
    writes.clear()

    for crossing in range(20):
        saved.hold(content(current=1 + crossing % 2))
        clock.now += 0.1
    assert writes == []

    settle(saved, clock, content(current=2))
    assert len(writes) == 1


def test_outdated_sizes_are_read_back_and_an_older_file_has_none(
    tmp_path: Path,
) -> None:
    path = tmp_path / "rooms.json"
    held = replace(content(), outdated=frozenset({PLACE}))
    kept(path, Errors(), held)
    assert SavedRooms().open(RoomsFile(path), Errors()) == held

    raw = json.loads(path.read_text())
    del raw["outdated"]
    path.write_text(json.dumps(raw))
    errors = Errors()
    assert SavedRooms().open(RoomsFile(path), errors) == content()
    assert errors == []
