"""A show can ask for a look: it travels to the Display once, as an event."""

from __future__ import annotations

import contextlib
from unittest.mock import Mock

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.scene_presentation import ScenePresentationRegistry
from punt_lux.hub.scene_snapshot import SceneSnapshot
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.frame_ownership import UNOWNED
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.messages.scene_codec import SceneCodec
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.operations.render import RenderRequest

_SCENE = SceneId("scene")


def _shown(*, worth_a_look: bool) -> ScenePresentation:
    return ScenePresentation(frame_id="frame", worth_a_look=worth_a_look)


def _request(**extra: object) -> RenderRequest:
    request = RenderRequest.parse({"scene_id": "s", "elements": [], **extra})
    assert isinstance(request, RenderRequest)
    return request


def test_a_show_asks_for_no_look_unless_it_says_so() -> None:
    assert _request().presentation().worth_a_look is False
    assert _request(worth_a_look=True).presentation().worth_a_look is True


def test_the_ask_crosses_the_wire_with_the_scene() -> None:
    for asked in (False, True):
        message = _shown(worth_a_look=asked).message("s", [])
        decoded = SceneCodec.decode(SceneCodec.encode(message))
        assert decoded.worth_a_look is asked


def test_a_delivered_ask_is_not_sent_again() -> None:
    registry = ScenePresentationRegistry()
    registry.record(_SCENE, _shown(worth_a_look=True))
    sent = registry.presentation_for(_SCENE)
    assert sent.worth_a_look

    registry.delivered(_SCENE, sent)

    assert not registry.presentation_for(_SCENE).worth_a_look


def test_another_scene_retitle_cannot_repeat_a_delivered_ask() -> None:
    registry = ScenePresentationRegistry()
    registry.record(_SCENE, _shown(worth_a_look=True))
    sent = registry.presentation_for(_SCENE)
    registry.record(SceneId("other"), ScenePresentation("frame", frame_title="New"))
    registry.delivered(_SCENE, sent)
    assert not registry.presentation_for(_SCENE).worth_a_look
    assert registry.presentation_for(_SCENE).frame_title == "New"


def test_an_undelivered_ask_resends_the_current_title_once() -> None:
    display = HubStoreFactory(GraceSetting(GracePeriod.default())).display
    display.frames.record(
        _SCENE, ScenePresentation("frame", frame_title="Old", worth_a_look=True)
    )
    display.frames.record(
        SceneId("other"), ScenePresentation("frame", frame_title="New")
    )
    owners = Mock()
    owners.facts_for_frame.return_value = UNOWNED
    sender = Mock()
    display.reader.snapshot(_SCENE).push(sender, owners)
    message = sender.send_scene.call_args.args[0]
    assert message.frame_title == "New"
    assert message.worth_a_look
    assert not display.frames.presentation_for(_SCENE).worth_a_look


def test_an_undelivered_ask_outlives_a_quiet_reshow() -> None:
    registry = ScenePresentationRegistry()
    registry.record(_SCENE, _shown(worth_a_look=True))
    registry.record(_SCENE, _shown(worth_a_look=False))

    assert registry.presentation_for(_SCENE).worth_a_look


@pytest.mark.parametrize("fails", [False, True])
def test_only_a_send_that_did_not_raise_counts_as_delivered(*, fails: bool) -> None:
    heard: list[ScenePresentation] = []
    owners = Mock()
    owners.facts_for_frame.return_value = UNOWNED
    sender = Mock()
    sender.send_scene.side_effect = OSError if fails else None
    generation = FrameGeneration.never_shown()
    shown = _shown(worth_a_look=True)
    snapshot = SceneSnapshot(_SCENE, (), shown, generation, heard.append)

    with contextlib.suppress(OSError):
        snapshot.push(sender, owners)

    assert heard == ([] if fails else [shown])


def test_delivering_an_older_send_keeps_a_newer_ask() -> None:
    registry = ScenePresentationRegistry()
    registry.record(_SCENE, _shown(worth_a_look=True))
    older = registry.presentation_for(_SCENE)
    registry.record(_SCENE, _shown(worth_a_look=True))

    registry.delivered(_SCENE, older)

    assert registry.presentation_for(_SCENE).worth_a_look
