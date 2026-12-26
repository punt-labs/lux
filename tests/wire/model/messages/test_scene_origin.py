"""The terminal a frame was sent from crosses the wire with its scene."""

from __future__ import annotations

import pytest

from punt_lux.wire.model import SceneMessage, TextElement
from punt_lux.wire.model.messages.scene_codec import SceneCodec
from punt_lux.wire.model.terminal_origin import TerminalOrigin


def _scene(origin: str) -> SceneMessage:
    return SceneMessage(
        id="s",
        elements=[TextElement(id="t", content="x")],
        frame_id="f",
        frame_origin=TerminalOrigin.parse(origin),
    )


def test_an_origin_survives_the_wire() -> None:
    wire = SceneCodec.encode(_scene("0a1b2c3d.7"))
    assert SceneCodec.decode(wire).frame_origin == TerminalOrigin("0a1b2c3d.7")


def test_a_scene_without_one_sends_no_key_and_decodes_to_none() -> None:
    wire = SceneCodec.encode(_scene(""))
    assert "frame_origin" not in wire
    assert not SceneCodec.decode(wire).frame_origin.session


@pytest.mark.parametrize("raw", ["not a session", "a" * 4096, 7, ["0a1b2c3d.7"]])
def test_a_malformed_one_decodes_to_none(raw: object) -> None:
    wire = SceneCodec.encode(_scene("")) | {"frame_origin": raw}
    assert not SceneCodec.decode(wire).frame_origin.session
