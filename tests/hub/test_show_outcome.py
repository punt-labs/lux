"""What the Hub tells an owner about a show it stopped waiting for."""

from __future__ import annotations

import pytest

from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.owner_shows import OwnerShows
from punt_lux.hub.show_answered_error import ShowAnsweredError
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.owner_counts import ShowRequestId
from punt_lux.wire.operations.common import OpError
from punt_lux.wire.operations.scene_results import SceneShown
from tests.hub.owned_frame_rig import Rig


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _rid(number: int, nonce: str = "a") -> ShowRequestId:
    return ShowRequestId(nonce=nonce, number=number)


_GEN = FrameGeneration(boot="b", serial=2)
_KEPT = (KeptFrame(frame_id="board", generation=_GEN, scene_ids=("s1",)),)


def _apply(shows: OwnerShows, request: ShowRequestId) -> None:
    shows.recording(request, lambda: _GEN)


def _fails() -> FrameGeneration:
    msg = "the Hub refused the show"
    raise ValueError(msg)


def test_timed_out_show_is_dropped_and_never_applied_late() -> None:
    shows = OwnerShows(_Clock())
    with pytest.raises(ValueError, match="refused"):
        shows.recording(_rid(1), _fails)

    answer = shows.resolve(_rid(1), ())

    assert answer.outcome == "dropped"


def test_timed_out_show_already_applied_reports_applied_with_generation() -> None:
    shows = OwnerShows(_Clock())
    _apply(shows, _rid(1))

    answer = shows.resolve(_rid(1), ())

    assert (answer.outcome, answer.frame_generation) == ("applied", _GEN)


def test_an_outcome_is_read_once() -> None:
    shows = OwnerShows(_Clock())
    _apply(shows, _rid(1))
    shows.resolve(_rid(1), ())

    assert shows.resolve(_rid(1), ()).outcome == "unknown"


def test_restarted_owner_request_one_does_not_read_old_process_outcome() -> None:
    shows = OwnerShows(_Clock())
    _apply(shows, _rid(1, nonce="old"))

    answer = shows.resolve(_rid(1, nonce="new"), ())

    assert answer.outcome == "unknown"
    assert answer.frame_generation != _GEN


def test_evicted_outcome_answers_unknown_with_kept_frames_never_dropped() -> None:
    clock = _Clock()
    shows = OwnerShows(clock)
    _apply(shows, _rid(1))
    clock.now = OwnerShows.RETAINED_SECONDS

    answer = shows.resolve(_rid(1), _KEPT)

    assert (answer.outcome, answer.kept_frames) == ("unknown", _KEPT)


def test_the_oldest_unread_outcome_goes_past_sixty_four() -> None:
    shows = OwnerShows(_Clock())
    for number in range(1, OwnerShows.RETAINED + 2):
        _apply(shows, _rid(number))

    assert shows.resolve(_rid(1), ()).outcome == "unknown"
    assert shows.resolve(_rid(2), ()).outcome == "applied"


def test_a_request_answered_unknown_is_refused_when_it_arrives_late() -> None:
    shows = OwnerShows(_Clock())
    shows.resolve(_rid(7), ())

    with pytest.raises(ShowAnsweredError):
        _apply(shows, _rid(7))
    _apply(shows, _rid(8))


def test_a_tombstone_outlives_the_outcome_bounds() -> None:
    clock = _Clock()
    shows = OwnerShows(clock)
    shows.resolve(_rid(7), ())
    clock.now = 10 * OwnerShows.RETAINED_SECONDS

    with pytest.raises(ShowAnsweredError):
        _apply(shows, _rid(7))


def test_another_process_tombstone_never_refuses_this_process() -> None:
    shows = OwnerShows(_Clock())
    shows.resolve(_rid(7, nonce="old"), ())

    _apply(shows, _rid(7, nonce="new"))


def _rig() -> Rig:
    return Rig(GracePeriod.default())


def test_a_show_with_a_request_id_reads_applied_with_the_generation() -> None:
    rig = _rig()
    owner = ConnectionId("c1")
    rig.connect(owner)
    shown = rig.show(owner, "s1", request_id=_rid(1))

    answer = rig.show_outcome(owner, _rid(1))

    assert isinstance(shown, SceneShown)
    assert (answer.outcome, answer.frame_generation) == (
        "applied",
        shown.frame_generation,
    )


def test_a_show_asked_about_before_it_arrives_is_refused_and_applies_nothing() -> None:
    rig = _rig()
    owner = ConnectionId("c1")
    rig.connect(owner)
    rig.show_outcome(owner, _rid(1))

    refused = rig.show(owner, "s1", request_id=_rid(1))

    assert isinstance(refused, OpError)
    assert not rig.holds_content(owner, "s1")


def test_a_show_from_an_owner_with_no_leg_is_refused_at_once_and_reads_dropped() -> (
    None
):
    rig = _rig()
    owner = ConnectionId("c1")

    refused = rig.show(owner, "s1", request_id=_rid(1))
    answer = rig.show_outcome(owner, _rid(1))

    assert isinstance(refused, OpError)
    assert refused.code == "push_required"
    assert answer.outcome == "dropped"


def test_a_show_refused_before_it_reaches_the_store_reads_dropped() -> None:
    rig = _rig()
    owner = ConnectionId("c1")
    rig.connect(owner)

    refused = rig.show(
        owner,
        "s1",
        lifetime="detached",
        request_id=_rid(1),
        elements=[{"kind": "no-such-kind", "id": "x"}],
    )

    assert isinstance(refused, OpError)
    assert rig.show_outcome(owner, _rid(1)).outcome == "dropped"


def test_grace_expiry_forgets_the_owners_show_records() -> None:
    rig = _rig()
    owner = ConnectionId("c1")
    leg = rig.connect(owner)
    rig.show(owner, "s1", request_id=_rid(1))
    rig.disconnect(owner, leg)

    rig.clock.now = 300.0
    rig.sweep()

    assert rig.show_outcome(owner, _rid(1)).outcome == "unknown"


def test_an_owner_inside_its_grace_keeps_its_show_records() -> None:
    rig = _rig()
    owner = ConnectionId("c1")
    leg = rig.connect(owner)
    rig.show(owner, "s1", request_id=_rid(1))
    rig.disconnect(owner, leg)

    rig.clock.now = 299.0
    rig.sweep()

    assert rig.show_outcome(owner, _rid(1)).outcome == "applied"
