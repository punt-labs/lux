"""Which terminals a fresh Display starts paused."""

from __future__ import annotations

import pytest

from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.terminal.snapshot import encode_binary, snapshot_version, tracked_terminal
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.identity import HubId

_HUB = HubId("hub.example.com", 1)
_OTHER = HubId("other.example.com", 2)
_HERE = HubScopedKey(_HUB, "t1.1")


class _Clock:
    now = 500.0

    def __call__(self) -> float:
        return self.now


def test_only_a_terminal_at_least_as_old_as_the_display_is_paused() -> None:
    for age, is_held in ((10.0, True), (99.0, True), (9.9, False), (0.0, False)):
        pauses = InputPauses(_Clock())

        pauses.judge(_HERE, age, asked_s=10.0)

        assert pauses.hold_for(_HERE).is_held is is_held, age


def test_a_terminal_of_unknown_age_is_paused() -> None:
    pauses = InputPauses(_Clock())

    pauses.judge(_HERE, None, asked_s=10.0)

    assert pauses.hold_for(_HERE).is_held


def test_only_the_first_attach_judges_a_terminal() -> None:
    pauses = InputPauses(_Clock())
    pauses.judge(_HERE, 1.0, asked_s=10.0)

    pauses.judge(_HERE, 900.0, asked_s=20.0)  # a reconnect, much later

    assert not pauses.hold_for(_HERE).is_held


def test_one_session_id_under_two_hubs_is_two_terminals() -> None:
    pauses = InputPauses(_Clock())
    neighbour = HubScopedKey(_OTHER, "t1.1")

    pauses.judge(_HERE, 900.0, asked_s=10.0)
    pauses.judge(neighbour, 1.0, asked_s=10.0)

    assert pauses.hold_for(_HERE).is_held
    assert not pauses.hold_for(neighbour).is_held


def test_a_restarted_hub_instance_keeps_its_terminals_pauses() -> None:
    pauses = InputPauses(_Clock())
    later = HubId(_HUB.hostname, _HUB.pid + 1)
    pauses.identified(_HUB, "here-id")
    pauses.identified(later, "here-id")
    lost = HubScopedKey(_HUB, "t1.2")
    pauses.judge(_HERE, 1.0, asked_s=10.0)
    pauses.judge(lost, 1.0, asked_s=10.0)
    pauses.hold_for(lost).lose()

    after, lost_after = (HubScopedKey(later, s) for s in ("t1.1", "t1.2"))
    pauses.judge(after, 900.0, asked_s=20.0)
    pauses.judge(lost_after, 900.0, asked_s=20.0)

    assert not pauses.hold_for(after).is_held
    assert pauses.hold_for(lost_after).is_held


@pytest.mark.parametrize(
    ("hub", "instance_id"),
    [
        (HubId(_HUB.hostname, 9), "another-id"),  # another Hub on the host
        (HubId(_OTHER.hostname, 9), "here-id"),  # the same ID claimed elsewhere
        (HubId(_HUB.hostname, 9), ""),  # no ID declared
    ],
)
def test_only_the_same_instance_on_the_same_host_shares_a_pause(
    hub: HubId, instance_id: str
) -> None:
    pauses = InputPauses(_Clock())
    pauses.identified(_HUB, "here-id")
    pauses.identified(hub, instance_id)
    pauses.judge(_HERE, 1.0, asked_s=10.0)

    elsewhere = HubScopedKey(hub, "t1.1")
    pauses.judge(elsewhere, 900.0, asked_s=20.0)

    assert pauses.hold_for(elsewhere).is_held
    assert not pauses.hold_for(_HERE).is_held


def test_running_time_counts_from_when_the_display_started() -> None:
    clock = _Clock()
    pauses = InputPauses(clock)

    clock.now += 3.0

    assert pauses.running_s == 3.0


def test_the_pools_judge_each_hubs_replica_by_its_daemons_answer() -> None:
    clock = _Clock()
    pauses = InputPauses(clock)
    pools = RemotePools(Handoff.detached(), pauses)
    clock.now += 10.0
    data = encode_binary(tracked_terminal(20, 4))
    answers: tuple[tuple[HubId, dict[str, object], bool], ...] = (
        (_HUB, {"age_s": 1.0}, False),
        (_OTHER, {"age_s": 60.0}, True),
        (HubId("old.example.com", 3), {}, True),  # a daemon that tells no age
        (HubId("bad.example.com", 4), {"age_s": "1"}, True),
        (HubId("odd.example.com", 5), {"age_s": -1.0}, True),
    )

    for hub, age, _ in answers:
        session = pools.of(hub).get("t1.1")
        session.request(1)
        session.attached(
            {
                "session": "t1.1",
                "snapshot_version": snapshot_version(),
                "size": len(data),
                "channel": 1,
                **age,
            }
        )
    pools.close()

    for hub, age, is_held in answers:
        assert pauses.hold_for(HubScopedKey(hub, "t1.1")).is_held is is_held, age


@pytest.mark.parametrize("cause", [InputPauses.RESTARTED, InputPauses.DISCARDED])
def test_a_paused_terminals_notice_is_two_short_lines(cause: str) -> None:
    lines = (cause, InputPauses.RESUME)

    assert all(len(line) <= 55 for line in lines), lines  # one row of a split screen
    assert "may have" in cause and "keys" in cause
    assert "Check the line, focus here" in InputPauses.RESUME
    assert "Ctrl+Shift+Space" in InputPauses.RESUME
