"""What the Hub tells an owner about a show it stopped waiting for."""

from __future__ import annotations

from punt_lux.hub.owner_shows import OwnerShows
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.messages.kept_frame import KeptFrame
from punt_lux.wire.model.owner_counts import ShowRequestId


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _rid(number: int, nonce: str = "a") -> ShowRequestId:
    return ShowRequestId(nonce=nonce, number=number)


_GEN = FrameGeneration(boot="b", serial=2)
_KEPT = (KeptFrame(frame_id="board", generation=_GEN, scene_ids=("s1",)),)


def test_timed_out_show_is_dropped_and_never_applied_late() -> None:
    shows = OwnerShows(_Clock())
    assert shows.admit(_rid(1))

    answer = shows.resolve(_rid(1), ())

    assert answer.outcome == "dropped"
    assert not shows.still_pending(_rid(1))


def test_timed_out_show_already_applied_reports_applied_with_generation() -> None:
    shows = OwnerShows(_Clock())
    shows.admit(_rid(1))
    shows.applied(_rid(1), _GEN)

    answer = shows.resolve(_rid(1), ())

    assert (answer.outcome, answer.frame_generation) == ("applied", _GEN)


def test_an_outcome_is_read_once() -> None:
    shows = OwnerShows(_Clock())
    shows.admit(_rid(1))
    shows.applied(_rid(1), _GEN)
    shows.resolve(_rid(1), ())

    assert shows.resolve(_rid(1), ()).outcome == "unknown"


def test_restarted_owner_request_one_does_not_read_old_process_outcome() -> None:
    shows = OwnerShows(_Clock())
    shows.admit(_rid(1, nonce="old"))
    shows.applied(_rid(1, nonce="old"), _GEN)

    shows.admit(_rid(1, nonce="new"))
    answer = shows.resolve(_rid(1, nonce="new"), ())

    assert answer.outcome == "dropped"
    assert answer.frame_generation != _GEN


def test_evicted_outcome_answers_unknown_with_kept_frames_never_dropped() -> None:
    clock = _Clock()
    shows = OwnerShows(clock)
    shows.admit(_rid(1))
    shows.applied(_rid(1), _GEN)
    clock.now = OwnerShows.RETAINED_SECONDS

    answer = shows.resolve(_rid(1), _KEPT)

    assert (answer.outcome, answer.kept_frames) == ("unknown", _KEPT)


def test_the_oldest_unread_outcome_goes_past_sixty_four() -> None:
    shows = OwnerShows(_Clock())
    for number in range(1, OwnerShows.RETAINED + 2):
        shows.admit(_rid(number))
        shows.applied(_rid(number), _GEN)

    assert shows.resolve(_rid(1), ()).outcome == "unknown"
    assert shows.resolve(_rid(2), ()).outcome == "applied"


def test_a_request_answered_unknown_is_refused_when_it_arrives_late() -> None:
    shows = OwnerShows(_Clock())
    shows.resolve(_rid(7), ())

    assert not shows.admit(_rid(7))
    assert shows.admit(_rid(8))


def test_a_tombstone_outlives_the_outcome_bounds() -> None:
    clock = _Clock()
    shows = OwnerShows(clock)
    shows.resolve(_rid(7), ())
    clock.now = 10 * OwnerShows.RETAINED_SECONDS

    assert not shows.admit(_rid(7))


def test_another_process_tombstone_never_refuses_this_process() -> None:
    shows = OwnerShows(_Clock())
    shows.resolve(_rid(7, nonce="old"), ())

    assert shows.admit(_rid(7, nonce="new"))
