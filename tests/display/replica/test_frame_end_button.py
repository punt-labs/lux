"""FrameEndButton.request: the close button becomes the frame-end event."""

from __future__ import annotations

import pytest

from punt_lux.display.replica.frame_book import FrameBook
from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.hub_id import HubId


def _scene(scene_id: str) -> SceneMessage:
    return SceneMessage(
        id=scene_id, elements=[TextElement(id="t", content="hi")], frame_id="board"
    )


def test_the_invocation_names_the_frame_and_routes_by_its_first_scene() -> None:
    frame = FrameBook().ensure(_scene("s1"), owner_fd=3)
    frame.scenes.update({"s1": _scene("s1"), "s2": _scene("s2")})
    frame.scene_order = ["s1", "s2"]

    event = frame.end_request()

    assert event.action == "frame_end"
    assert event.event_kind == "frame_end"
    assert event.element_id == "board"
    assert event.scene_id == "s1"


def test_a_frame_without_scenes_cannot_be_ended() -> None:
    frame = FrameBook().ensure(_scene("s1"), owner_fd=3)
    with pytest.raises(ValueError, match="no scene"):
        frame.end_request()


def test_a_frame_without_a_close_button_cannot_be_ended() -> None:
    msg = SceneMessage(
        id="s1",
        elements=[TextElement(id="t", content="hi")],
        frame_id="board",
        frame_end_action="none",
    )
    frame = FrameBook().ensure(msg, owner_fd=3)
    frame.scenes["s1"] = msg
    frame.scene_order = ["s1"]
    with pytest.raises(ValueError, match="no close button"):
        frame.end_request()


def test_the_invocation_names_the_frames_own_hub() -> None:
    hub = HubId("voxd-host", 99)
    frame = FrameBook().ensure(_scene("s1"), owner_fd=3, hub=hub)
    frame.scenes["s1"] = _scene("s1")
    frame.scene_order = ["s1"]

    assert frame.end_request().hub_token == hub.wire_token


def test_the_invocation_carries_the_generation_the_frame_was_drawn_on() -> None:
    generation = FrameGeneration(boot="b1", serial=3)
    msg = SceneMessage(
        id="s1",
        elements=[TextElement(id="t", content="hi")],
        frame_id="board",
        frame_generation=generation,
    )
    frame = FrameBook().ensure(msg, owner_fd=3)
    frame.scenes["s1"] = msg
    frame.scene_order = ["s1"]
    frame.end_button.painted()

    assert FrameGeneration.model_validate(frame.end_request().value) == generation


def test_a_resend_moves_the_button_to_the_new_generation_once_painted() -> None:
    book = FrameBook()
    first = FrameGeneration(boot="b1", serial=1)
    later = FrameGeneration(boot="b1", serial=2)
    for generation in (first, later):
        msg = SceneMessage(
            id="s1",
            elements=[TextElement(id="t", content="hi")],
            frame_id="board",
            frame_generation=generation,
        )
        frame = book.ensure(msg, owner_fd=3)
        frame.scenes["s1"] = msg
        frame.scene_order = ["s1"]
        if generation == first:
            frame.end_button.painted()
            assert FrameGeneration.model_validate(frame.end_request().value) == first

    assert FrameGeneration.model_validate(frame.end_request().value) == first

    frame.end_button.painted()

    assert FrameGeneration.model_validate(frame.end_request().value) == later


def test_a_replacement_drawn_during_a_held_press_is_not_named_by_its_release() -> None:
    first = FrameGeneration(boot="b1", serial=1)
    later = FrameGeneration(boot="b1", serial=2)
    msg = SceneMessage(
        id="s1",
        elements=[TextElement(id="t", content="hi")],
        frame_id="board",
        frame_generation=first,
    )
    frame = FrameBook().ensure(msg, owner_fd=3)
    frame.scenes["s1"] = msg
    frame.scene_order = ["s1"]
    frame.end_button.painted()

    # The press lands on the first showing; the replacement is drawn while held.
    frame.end_button.adopt("hub_remove", later)
    frame.end_button.painted(pressed=True)

    assert FrameGeneration.model_validate(frame.end_request().value) == first

    frame.end_button.painted()

    assert FrameGeneration.model_validate(frame.end_request().value) == later


def test_a_frame_never_drawn_names_never_shown() -> None:
    msg = SceneMessage(
        id="s1",
        elements=[TextElement(id="t", content="hi")],
        frame_id="board",
        frame_generation=FrameGeneration(boot="b1", serial=5),
    )
    frame = FrameBook().ensure(msg, owner_fd=3)
    frame.scenes["s1"] = msg
    frame.scene_order = ["s1"]

    assert (
        FrameGeneration.model_validate(frame.end_request().value)
        == FrameGeneration.never_shown()
    )


def test_the_generation_survives_the_scene_wire_codec() -> None:
    generation = FrameGeneration(boot="b1", serial=7)
    msg = SceneMessage(id="s", elements=[], frame_id="f", frame_generation=generation)

    assert SceneMessage.from_dict(msg.to_dict()).frame_generation == generation
