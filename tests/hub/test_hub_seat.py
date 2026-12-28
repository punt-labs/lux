"""HubSeat -- one Hub state directory, one identity across restarts."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.hub.hub_seat import HubSeat

if TYPE_CHECKING:
    from pathlib import Path


def test_the_token_outlives_the_object_that_made_it(tmp_path: Path) -> None:
    first = HubSeat(tmp_path).token()

    assert first
    assert HubSeat(tmp_path).token() == first
    assert [p.name for p in tmp_path.iterdir()] == ["hub-seat"]


def test_two_state_directories_get_two_tokens(tmp_path: Path) -> None:
    assert HubSeat(tmp_path / "a").token() != HubSeat(tmp_path / "b").token()


def test_an_unusable_state_directory_declares_no_seat(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")

    assert HubSeat(blocker).token() == ""
