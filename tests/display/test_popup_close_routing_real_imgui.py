"""A popup close names its own scene and Hub; one Escape closes one popup.

Driven through the production ``RenderLoop`` and real ImGui, observing the
interaction the Display queues for delivery. Delivery to the right Hub is
covered in ``tests/test_interaction_delivery.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.display.real_imgui_popups import OTHER_HUB, RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

_KINDS = ("modal", "dialog")


@pytest.fixture
def popups(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    """A headless display that records the closes queued for the Hub."""
    display = RealImguiPopups(monkeypatch)
    yield display
    display.destroy()


@pytest.mark.parametrize("kind", _KINDS)
def test_a_close_names_the_scene_of_its_popup_not_the_one_painting(
    popups: RealImguiPopups, kind: str
) -> None:
    if kind == "modal":
        popups.show_modal("a", frame="fa")
    else:
        popups.show_dialog("a", frame="fa")
    popups.show_text("fb")  # painted after fa: the last scene to render
    popups.frames(4)

    popups.click_close_button("a")

    assert [e.scene_id for e in popups.queued] == ["scene-fa"]
    assert [e.scene_id for e in popups.placements] == ["scene-fa", "scene-fb"]


@pytest.mark.parametrize("kind", _KINDS)
def test_a_close_names_the_hub_of_its_popup(popups: RealImguiPopups, kind: str) -> None:
    if kind == "modal":
        popups.show_modal("p", frame="f", hub=OTHER_HUB)
    else:
        popups.show_dialog("p", frame="f", hub=OTHER_HUB)
    popups.frames(4)

    popups.click_close_button("p")

    assert [e.hub_token for e in popups.queued] == [OTHER_HUB.wire_token]
    assert [(e.hub_token, e.element_id) for e in popups.placements] == [
        (OTHER_HUB.wire_token, "f")
    ]


def test_one_escape_closes_the_child_and_leaves_the_parent(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)

    popups.press_escape()
    popups.frames(3)

    assert popups.closes == ["b"]
    assert popups.painted("a")


def test_a_held_escape_closes_the_child_and_not_the_parent(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("a", frame="f", inside=popups.modal_spec("b"))
    popups.frames(5)

    popups.hold_escape(60)  # a second: well past the key-repeat delay
    popups.frames(3)

    assert popups.closes == ["b"]
    assert popups.painted("a")


def test_an_open_popup_survives_a_second_scene_joining_its_frame(
    popups: RealImguiPopups,
) -> None:
    popups.show_modal("p", frame="f")
    popups.frames(4)
    assert popups.painted("p")

    popups.add_scene("f", "two")  # the frame now stacks its scenes
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []

    popups.drop_scene("f", "two")
    popups.frames(4)

    assert popups.painted("p")
    assert popups.closes == []
