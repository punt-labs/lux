"""HubInstance -- one Hub state directory, one instance ID across restarts."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.hub_instance import HubInstance

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    "invalid", ["node", "A" * 32, "f" * 31, "d" * 33, "g" * 32, "a" * 32 + "\n"]
)
def test_bad_id_never_replaced_or_declared(tmp_path: Path, invalid: str) -> None:
    path = tmp_path / "hub-instance-id"
    path.write_text(invalid, encoding="ascii")
    assert HubInstance(tmp_path).instance_id() == ""
    assert path.read_text(encoding="ascii") == invalid


def test_the_id_outlives_the_object_that_made_it(tmp_path: Path) -> None:
    first = HubInstance(tmp_path).instance_id()

    assert first
    assert HubInstance(tmp_path).instance_id() == first
    assert [p.name for p in tmp_path.iterdir()] == ["hub-instance-id"]


def test_two_state_directories_get_two_ids(tmp_path: Path) -> None:
    assert (
        HubInstance(tmp_path / "a").instance_id()
        != HubInstance(tmp_path / "b").instance_id()
    )


def test_an_unusable_state_directory_declares_no_id(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")

    assert HubInstance(blocker).instance_id() == ""
