"""FrameEnding: a frame's declared lifetime and what the close button does (DES-109)."""

from __future__ import annotations

import logging

import pytest

from punt_lux.wire.model.frame_ending import FrameEnding
from punt_lux.wire.model.messages.scene import SceneMessage
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.operations import OpError, RenderRequest


def _request(frame: dict[str, object]) -> RenderRequest | OpError:
    return RenderRequest.parse({"scene_id": "s", "elements": [], "frame": frame})


def test_defaults_are_detached_and_hub_remove() -> None:
    ending = FrameEnding()
    assert ending.lifetime == "detached"
    assert ending.end_action == "hub_remove"
    assert ending.endable


def test_none_end_action_is_not_endable() -> None:
    assert not FrameEnding(end_action="none").endable


def test_owner_action_on_a_detached_frame_is_refused() -> None:
    with pytest.raises(ValueError, match="owned"):
        FrameEnding(lifetime="detached", end_action="owner")


def test_owner_action_on_an_owned_frame_is_accepted() -> None:
    ending = FrameEnding(lifetime="owned", end_action="owner")
    assert ending.endable


def test_render_request_defaults_the_ending() -> None:
    request = _request({})
    assert isinstance(request, RenderRequest)
    assert request.presentation().ending == FrameEnding()


def test_render_request_carries_a_declared_ending() -> None:
    request = _request({"lifetime": "owned", "end_action": "none"})
    assert isinstance(request, RenderRequest)
    assert request.presentation().ending == FrameEnding(
        lifetime="owned", end_action="none"
    )


def test_render_request_refuses_owner_without_owned() -> None:
    result = _request({"end_action": "owner"})
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"
    assert result.reason == (
        "frame_end_action 'owner' requires frame_lifetime 'owned', "
        "got frame_lifetime='detached'"
    )


def test_render_request_refuses_an_unknown_end_action() -> None:
    result = _request({"end_action": "explode"})
    assert isinstance(result, OpError)
    assert result.code == "invalid_request"


def test_presentation_message_carries_the_end_action() -> None:
    presentation = ScenePresentation(
        frame_id="f", ending=FrameEnding(end_action="none")
    )
    assert presentation.message("s", []).frame_end_action == "none"


def test_scene_message_end_action_round_trips() -> None:
    msg = SceneMessage(id="s", elements=[], frame_id="f", frame_end_action="none")
    assert SceneMessage.from_dict(msg.to_dict()).frame_end_action == "none"


def test_scene_message_end_action_defaults_when_absent() -> None:
    wire = SceneMessage(id="s", elements=[], frame_id="f").to_dict()
    del wire["frame_end_action"]
    assert SceneMessage.from_dict(wire).frame_end_action == "hub_remove"


def test_unknown_end_action_decodes_to_none_and_warns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    wire = SceneMessage(id="s", elements=[], frame_id="f").to_dict()
    wire["frame_end_action"] = "explode"

    with caplog.at_level(logging.WARNING):
        decoded = SceneMessage.from_dict(wire)

    assert decoded.frame_end_action == "none"
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "explode" in warnings[0].getMessage()
