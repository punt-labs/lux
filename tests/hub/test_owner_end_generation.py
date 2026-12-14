"""An owner's pending end request is tied to the showing it was asked about.

Owners reuse frame ids, so an answer for an older showing of a frame can arrive
after the frame was shown again and its owner asked about the new showing. That
late answer must not free the newer showing to be asked a second time.
"""

from __future__ import annotations

from punt_lux.hub.frame_end_outcome import FrameEndRefused, FrameEndRelayed
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.scene_writer import HubSceneWriter
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations import OpError, Scope
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("agent-1")
_FRAME = ConnectionScopedId.compose(_OWNER, "board")


def _show(rig: Rig) -> None:
    shown = rig.show(_OWNER, "s1", end_action="owner")
    assert not isinstance(shown, OpError), shown


def _asked(rig: Rig) -> FrameEndRelayed:
    outcome = rig.factory.display.frames.end_current(_FRAME)
    assert isinstance(outcome, FrameEndRelayed), outcome
    return outcome


def _reshown_and_asked() -> tuple[Rig, FrameEndRelayed, FrameEndRelayed]:
    """Ask about showing one, clear and show again, ask about showing two."""
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    _show(rig)
    first = _asked(rig)
    rig.factory.display.frames.remove_frame(_FRAME)
    _show(rig)
    second = _asked(rig)
    assert second.generation != first.generation
    return rig, first, second


def _may_be_asked_again(rig: Rig) -> bool:
    outcome = rig.factory.display.frames.end_current(_FRAME)
    return isinstance(outcome, FrameEndRelayed)


def test_an_owner_lost_for_an_older_showing_keeps_the_newer_ask_pending() -> None:
    rig, first, _second = _reshown_and_asked()

    rig.factory.display.frames.owner_lost(first)

    assert not _may_be_asked_again(rig)


def test_a_second_end_of_the_same_showing_is_refused_while_pending() -> None:
    rig, _first, _second = _reshown_and_asked()

    outcome = rig.factory.display.frames.end_current(_FRAME)

    assert isinstance(outcome, FrameEndRefused)


def test_a_stale_answer_does_not_free_the_newer_showing() -> None:
    rig, first, second = _reshown_and_asked()
    frames = rig.factory.display.frames

    frames.end_answered(first)

    assert isinstance(frames.end_current(_FRAME), FrameEndRefused)
    frames.end_answered(second)
    assert _may_be_asked_again(rig)


def test_a_matching_answer_frees_the_showing_to_be_asked_again() -> None:
    rig, _first, second = _reshown_and_asked()

    rig.factory.display.frames.end_answered(second)

    assert _may_be_asked_again(rig)


def test_a_newer_showing_is_asked_although_an_older_mark_stands() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    _show(rig)
    first = _asked(rig)
    # Clear the scene's content without removing the frame, so no removal
    # forgets the mark: the next show opens a new showing under the old mark.
    HubSceneWriter(rig.factory.display).clear(Scope.in_process(_OWNER))
    _show(rig)

    second = _asked(rig)

    assert second.generation != first.generation


def test_a_lost_owner_for_the_live_showing_removes_it_and_frees_the_ask() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    _show(rig)
    request = _asked(rig)

    removed = rig.factory.display.frames.owner_lost(request)
    assert removed
    assert not rig.holds_content(_OWNER, "s1")
    _show(rig)

    assert _may_be_asked_again(rig)


def test_removing_a_frame_clears_its_pending_ask() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    _show(rig)
    _asked(rig)
    rig.factory.display.frames.remove_frame(_FRAME)
    _show(rig)

    assert _may_be_asked_again(rig)
