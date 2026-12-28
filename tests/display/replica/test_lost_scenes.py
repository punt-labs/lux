"""A scene is lost from its Hub's going until that Hub shows it again."""

from __future__ import annotations

from unittest.mock import MagicMock

from punt_lux.display.replica.lost_scenes import LostScenes
from punt_lux.wire.model.identity import HubId

_HUB = HubId("hub.example.com", 1)
_OTHER = HubId("hub.example.com", 2)


def test_a_lost_scene_is_lost_until_its_hub_shows_it_again() -> None:
    lost = LostScenes()
    lost.lose(_HUB, "a")

    assert lost.holds(_HUB, "a")
    assert not lost.holds(_HUB, "b")

    lost.recover(_HUB, "a")

    assert not lost.holds(_HUB, "a")


def test_another_hubs_scene_of_the_same_id_is_neither_lost_nor_recovering() -> None:
    lost = LostScenes()
    lost.lose(_HUB, "a")

    lost.recover(_OTHER, "a")

    assert lost.holds(_HUB, "a")
    assert not lost.holds(_OTHER, "a")


def test_a_frame_is_asked_only_about_the_scenes_it_holds() -> None:
    lost = LostScenes()
    lost.lose(_HUB, "a")
    frame = MagicMock(hub=_HUB, scenes={"a": object()})

    assert lost.any_in(frame)

    frame.scenes = {"b": object()}

    assert not lost.any_in(frame)
