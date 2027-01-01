"""Only IDs successfully persisted by the Display can authorize Room work."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from punt_lux.display.settings.rooms_file import RoomsFile
from tests.display.settings.test_saved_rooms import Clock, Errors, content, opened

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_failed_save_withdraws_authority_until_the_latest_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "rooms.json"
    clock = Clock()
    saved = opened(path, Errors(), clock)
    ident = RoomsFile(path).read()["layout_id"]
    assert saved.layout_id == ident

    def fail(_file: RoomsFile, _content: object) -> None:
        raise PermissionError("read-only")

    with monkeypatch.context() as patch:
        patch.setattr(RoomsFile, "write", fail)
        saved.hold(content())
        saved.save_owed()
        assert saved.layout_id == ""
    clock.now += 2
    saved.hold(content(2))
    assert saved.layout_id == ident
    assert RoomsFile(path).read()["current"] == 2


def test_different_saved_layout_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "rooms.json"
    errors = Errors()
    saved = opened(path, errors)
    file = RoomsFile(path)
    replacement = file.read() | {"layout_id": "a" * 32}
    file.write(replacement)
    saved.hold(content(2))
    saved.save_owed()
    assert file.read() == replacement
    assert not saved.layout_id and errors


def test_duplicate_window_keys_do_not_authorize_either_writer(tmp_path: Path) -> None:
    saved = opened(tmp_path / "rooms.json", Errors())
    state = content()
    (place,) = state.layout.places
    saved.hold(replace(state, layout=replace(state.layout, places=(place, place))))
    saved.save_owed()
    assert not saved.confirmed(place.place, (place.room, False, False))
