"""``FrameLifecycle.end_current`` ends a frame's current showing for a door (DES-109).

A door caller (``lux frame end``, ``frame_end``, REST, the library) never holds a
generation, so the Hub ends whatever showing is live. The Display's close still
names the showing it was drawn for, and a stale one is still refused.
"""

from __future__ import annotations

from punt_lux.hub.frame_end_outcome import (
    FrameEnded,
    FrameEndRefused,
    FrameEndRelayed,
)
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Rig

_OWNER = ConnectionId("agent-1")


def _board() -> str:
    return ConnectionScopedId.compose(_OWNER, "board")


def _scene() -> SceneId:
    return SceneId(ConnectionScopedId.compose(_OWNER, "s1"))


def _shown(
    rig: Rig, *, lifetime: str = "owned", end_action: str = "hub_remove"
) -> None:
    shown = rig.show(_OWNER, "s1", lifetime=lifetime, end_action=end_action)
    assert not isinstance(shown, OpError), shown


def test_a_hub_remove_frame_is_removed() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    _shown(rig)

    outcome = rig.factory.display.frames.end_current(_board())

    assert outcome == FrameEnded(_board(), frozenset({_scene()}))
    assert not rig.holds_content(_OWNER, "s1")


def test_an_owner_frame_is_relayed_at_the_live_generation() -> None:
    rig = Rig(GracePeriod.default())
    rig.connect(_OWNER)
    _shown(rig, end_action="owner")
    live = rig.factory.display.frames.generation_of(_board())

    outcome = rig.factory.display.frames.end_current(_board())

    assert outcome == FrameEndRelayed(_board(), _OWNER, "board", live)
    assert rig.holds_content(_OWNER, "s1")


def test_a_none_frame_is_refused_as_not_allowed() -> None:
    rig = Rig(GracePeriod.default())
    _shown_detached = rig.show(_OWNER, "s1", lifetime="detached", end_action="none")
    assert not isinstance(_shown_detached, OpError)

    outcome = rig.factory.display.frames.end_current(_board())

    assert isinstance(outcome, FrameEndRefused)
    assert outcome.cause == "not_allowed"
    assert rig.holds_content(_OWNER, "s1")


def test_an_unknown_frame_is_refused_as_no_such_frame() -> None:
    rig = Rig(GracePeriod.default())

    outcome = rig.factory.display.frames.end_current(_board())

    assert isinstance(outcome, FrameEndRefused)
    assert outcome.cause == "no_such_frame"


def test_a_door_end_after_a_reshow_ends_the_replacement() -> None:
    rig = Rig(GracePeriod.default())
    _shown(rig, lifetime="detached")
    frames = rig.factory.display.frames
    frames.remove_frame(_board())
    _shown(rig, lifetime="detached")

    outcome = frames.end_current(_board())

    assert isinstance(outcome, FrameEnded)
    assert not rig.holds_content(_OWNER, "s1")


def test_a_stale_display_close_is_still_refused_after_a_reshow() -> None:
    rig = Rig(GracePeriod.default())
    _shown(rig, lifetime="detached")
    frames = rig.factory.display.frames
    drawn_for = frames.generation_of(_board())
    frames.remove_frame(_board())
    _shown(rig, lifetime="detached")
    assert frames.generation_of(_board()) != drawn_for

    outcome = frames.end_frame(_board(), _scene(), drawn_for)

    assert isinstance(outcome, FrameEndRefused)
    assert rig.holds_content(_OWNER, "s1")


def test_a_display_close_of_a_never_drawn_showing_is_still_refused() -> None:
    rig = Rig(GracePeriod.default())
    _shown(rig, lifetime="detached")

    outcome = rig.factory.display.frames.end_frame(
        _board(), _scene(), FrameGeneration.never_shown()
    )

    assert isinstance(outcome, FrameEndRefused)
    assert rig.holds_content(_OWNER, "s1")
