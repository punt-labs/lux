"""SceneCodec decodes a frame's generation without ever raising on a bad one."""

from __future__ import annotations

import logging

import pytest

from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.frame_generation import FrameGeneration


def _wire(**extra: object) -> dict[str, object]:
    wire = SceneMessage(id="s", elements=[], frame_id="f").to_dict()
    wire.pop("frame_generation", None)
    wire.update(extra)
    return wire


def test_an_absent_generation_decodes_to_never_shown_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        msg = SceneMessage.from_dict(_wire())

    assert msg.frame_generation == FrameGeneration.never_shown()
    assert "frame_generation" in caplog.text


@pytest.mark.parametrize("raw", ["x", 3, {"boot": "b"}, {"boot": 1, "serial": "n"}])
def test_a_malformed_generation_decodes_to_never_shown_and_warns(
    caplog: pytest.LogCaptureFixture, raw: object
) -> None:
    with caplog.at_level(logging.WARNING):
        msg = SceneMessage.from_dict(_wire(frame_generation=raw))

    assert msg.frame_generation == FrameGeneration.never_shown()
    assert "frame_generation" in caplog.text


@pytest.mark.parametrize(
    "raw",
    [
        {"boot": "b", "serial": True},
        {"boot": "b", "serial": "1"},
        {"boot": 5, "serial": 1},
        {"boot": "b", "serial": 1.0},
    ],
)
def test_a_wrongly_typed_generation_is_never_coerced(
    caplog: pytest.LogCaptureFixture, raw: object
) -> None:
    with caplog.at_level(logging.WARNING):
        msg = SceneMessage.from_dict(_wire(frame_generation=raw))

    assert msg.frame_generation == FrameGeneration.never_shown()
    assert "frame_generation" in caplog.text


def test_positional_scene_fields_keep_their_meaning() -> None:
    rows = (("Client", "lux"),)

    msg = SceneMessage(
        "s",
        [],
        "f",
        "scene",
        "single",
        None,
        None,
        None,
        None,
        None,
        "hub_remove",
        rows,
        "lux",
    )

    assert (msg.frame_owner_facts, msg.frame_scope_label) == (rows, "lux")
