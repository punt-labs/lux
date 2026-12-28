"""A repository where Lux is enabled reaches Files without any command."""

from __future__ import annotations

import time

import pytest

from punt_lux.kernel.checkout import PERSONAL
from punt_lux.operations.client_listing import ClientListing
from punt_lux.wire.operations import ClientList
from tests.files.rig import daemon_in_this_process, unlisted_rig
from tests.live_luxd import until

pytestmark = pytest.mark.integration


def test_a_connected_client_brings_its_repository_into_the_menu() -> None:
    with unlisted_rig() as rig:
        rig.mark(rig.repo)
        with rig.connected(rig.repo):
            rig.start()

            until(rig.has_entry)


def test_only_enabled_checkouts_appear_and_they_stay_after_their_client_leaves() -> (
    None
):
    with unlisted_rig() as rig:
        refused = [
            rig.checkout("turned-off"),
            rig.checkout("unmarked"),
            rig.checkout("vanished"),
            rig.repo.parent / "not-a-checkout",
        ]
        rig.mark(refused[0])
        (refused[0] / PERSONAL / "disabled").touch()
        refused[2].rename(rig.repo.parent / "moved-away")
        rig.mark(refused[3])
        rig.mark(rig.repo)
        with (
            rig.connected(refused[0]),
            rig.connected(refused[1]),
            rig.connected(refused[2]),
            rig.connected(refused[3]),
        ):
            with rig.connected(rig.repo / "docs"):
                rig.start()
                until(rig.has_entry)
            time.sleep(3)  # a sync after the client has gone

            assert rig.listed() == [str(rig.repo)]
            assert rig.has_entry()


def test_files_keeps_serving_when_the_hub_cannot_list_its_clients(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[float] = []

    def refuse(_: ClientListing) -> ClientList:
        asked.append(time.monotonic())
        msg = "no listing"
        raise RuntimeError(msg)

    with unlisted_rig() as rig:
        rig.enable()
        monkeypatch.setattr(ClientListing, "read", refuse)
        monkeypatch.setenv("HOME", str(rig.repo.parent))
        with daemon_in_this_process():
            until(rig.has_entry)
            until(lambda: len(asked) > 1)  # asked again at the next sync

            assert rig.has_entry()
