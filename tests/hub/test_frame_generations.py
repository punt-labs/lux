"""A frame's generation names one showing, and stays unique across Hub restarts."""

from __future__ import annotations

from punt_lux.hub.frame_generations import FrameGenerations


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
