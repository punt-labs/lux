"""A frame's generation names one showing, and stays unique across Hub restarts."""

from __future__ import annotations

from punt_lux.hub.frame_generations import FrameGenerations
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Rig


def test_generations_of_one_boot_increase() -> None:
    boot = FrameGenerations()
    first, second = boot.next("terminal"), boot.next("terminal")

    assert second.supersedes(first)
    assert not first.supersedes(second)


def test_a_restarted_hub_never_repeats_a_generation_an_owner_may_hold() -> None:
    before_restart = FrameGenerations().next("terminal")
    after_restart = FrameGenerations().next("terminal")

    assert before_restart != after_restart


def test_a_later_serial_from_another_boot_does_not_supersede() -> None:
    held = FrameGenerations().next("terminal")
    restarted = FrameGenerations()
    restarted.next("terminal")
    after_restart = restarted.next("terminal")

    assert not held.supersedes(after_restart)
    assert not after_restart.supersedes(held)


def test_next_counts_per_frame_id() -> None:
    generations = FrameGenerations()
    first, again = generations.next("a"), generations.next("a")
    other = generations.next("b")

    assert (first.serial, again.serial, other.serial) == (1, 2, 1)


def test_generation_of_reports_the_showing_without_starting_one() -> None:
    generations = FrameGenerations()
    first = generations.next("a")

    assert generations.generation_of("a") == first
    assert generations.generation_of("a") == first


def test_never_shown_equals_no_live_generation() -> None:
    generations = FrameGenerations()
    never = FrameGeneration.never_shown()

    assert generations.generation_of("a") != never
    assert generations.next("a") != never


def test_generation_never_lowered_after_frame_removal() -> None:
    owner = ConnectionId("agent-1")
    rig = Rig(GracePeriod.default())
    rig.connect(owner)
    frames = rig.factory.display.frames
    frame = ConnectionScopedId.compose(owner, "board")
    shown = rig.show(owner, "s1")
    assert not isinstance(shown, OpError), shown
    first = frames.generation_of(frame)

    frames.remove_frame(frame)
    reshown = rig.show(owner, "s1")
    assert not isinstance(reshown, OpError), reshown

    assert frames.generation_of(frame).supersedes(first)
