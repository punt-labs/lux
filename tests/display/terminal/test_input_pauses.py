"""Which terminals a fresh Display starts paused."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.terminal.snapshot import encode_binary, snapshot_version, tracked_terminal
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.stream.frames import Frame, FrameKind

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_a_terminal_never_shown_is_not_paused(tmp_path: Path) -> None:
    shown = InputPauses(tmp_path / "shown.json")

    assert not shown.hold_for("t1.1").is_held


def test_the_next_process_pauses_what_this_one_showed(tmp_path: Path) -> None:
    InputPauses(tmp_path / "shown.json").record("t1.1")

    after = InputPauses(tmp_path / "shown.json")

    assert after.hold_for("t1.1").is_held
    assert not after.hold_for("t1.2").is_held


def test_showing_a_terminal_never_pauses_it_in_the_same_process(
    tmp_path: Path,
) -> None:
    shown = InputPauses(tmp_path / "shown.json")
    hold = shown.hold_for("t1.1")

    shown.record("t1.1")

    assert shown.hold_for("t1.1") is hold
    assert not hold.is_held


def test_a_record_that_cannot_be_read_pauses_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for content in ("{not json", json.dumps({"t1.1": 1})):
        (tmp_path / "shown.json").write_text(content)

        assert not InputPauses(tmp_path / "shown.json").hold_for("t1.1").is_held

    assert "starts paused" in caplog.text


def test_a_record_that_cannot_be_written_is_reported(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "file").write_text("")

    InputPauses(tmp_path / "file" / "shown.json").record("t1.1")

    assert "will not pause" in caplog.text


def test_the_oldest_names_are_dropped_and_a_reshown_one_is_kept(
    tmp_path: Path,
) -> None:
    path = tmp_path / "shown.json"
    path.write_text(json.dumps([f"t1.{n}" for n in range(1024)]))
    shown = InputPauses(path)

    shown.record("t1.0")
    shown.record("t2.0")

    after = InputPauses(path)
    assert after.hold_for("t1.0").is_held
    assert after.hold_for("t2.0").is_held
    assert not after.hold_for("t1.1").is_held


def test_the_pools_record_each_screen_they_adopt(tmp_path: Path) -> None:
    pools = RemotePools(Handoff.detached(), InputPauses(tmp_path / "shown.json"))
    session = pools.of(HubId("hub.example.com", 1)).get("t1.1")
    data = encode_binary(tracked_terminal(20, 4))
    metadata: dict[str, object] = {
        "session": "t1.1",
        "position": 0,
        "cols": 20,
        "rows": 4,
        "snapshot_version": snapshot_version(),
        "format": "binary",
        "size": len(data),
        "channel": 1,
        "ended": False,
        "exit_code": None,
    }

    session.begin(metadata)
    session.receive(Frame(1, FrameKind.SNAPSHOT, data))
    pools.close()

    assert InputPauses(tmp_path / "shown.json").hold_for("t1.1").is_held
