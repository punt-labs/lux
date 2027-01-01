"""Exercise the transient view of one authenticated source session."""

from dataclasses import replace
from itertools import permutations

import pytest

from punt_lux.hub.mesh.presence import PeerPresence, PresenceSource
from punt_lux.wire.mesh.presence import PresenceMessage, PresenceSession

SESSION = PresenceSession("layout", "store", "a" * 64)
MANY = {str(i): "blue" for i in range(129)}


def test_capacity_refusal_preserves_sequence_and_never_truncates() -> None:
    source = PresenceSource(PresenceSession.from_hello(SESSION))
    peer = PeerPresence(SESSION)
    limit = PresenceMessage.PAGE_SIZE * PresenceMessage.MAX_PAGES
    full = {str(i): "blue" for i in range(limit)}
    with pytest.raises(ValueError, match="capacity"):
        source.snapshot(full | {"more": "red"}, now=0)
    with pytest.raises(ValueError):
        source.move("x", "")
    for page in source.due(full, now=1):
        assert page.sequence == 1
        peer.receive(PresenceMessage.decode(page.encode()), now=1)
    assert peer.members(now=1) == full
    assert peer.receive(source.move("0", "green"), now=2) == "applied"
    assert peer.receive(source.move("more", "red"), now=3) == "resnapshot"
    assert peer.members(now=3) == {}


def test_periodic_snapshot_and_immediate_changes_share_sequence() -> None:
    source = PresenceSource(SESSION)
    peer = PeerPresence(SESSION)
    first, second = source.due(MANY, now=0)
    assert first.sequence == second.sequence == 1
    assert source.due({}, now=9) == ()
    assert peer.receive(PresenceMessage.decode(first.encode()), now=0) == "pending"
    assert peer.receive(first, now=1) == "ignored"
    assert peer.members(now=1) == {}
    assert peer.receive(second, now=2) == "applied"
    assert peer.members(now=2) == MANY
    assert peer.receive(source.move("1", "red"), now=3) == "applied"
    assert peer.members(now=3)["1"] == "red"
    assert peer.receive(source.withdraw("1"), now=4) == "applied"
    assert "1" not in peer.members(now=4)
    (empty,) = source.due({}, now=10)
    assert empty.sequence == 4
    assert peer.receive(empty, now=10) == "applied"
    assert peer.members(now=10) == {}


def test_loss_requires_new_cut_even_if_missing_change_arrives_late() -> None:
    source = PresenceSource(SESSION)
    peer = PeerPresence(SESSION)
    (initial,) = source.snapshot({"x": "red"}, now=0)
    peer.receive(initial, now=0)
    lost = source.move("x", "green")
    later = source.withdraw("x")
    assert peer.receive(later, now=1) == "resnapshot"
    assert peer.receive(later, now=1) == "ignored"
    assert peer.receive(lost, now=2) == "ignored"
    assert peer.receive(source.move("y", "red"), now=3) == "resnapshot"
    assert peer.members(now=3) == {}
    (fresh,) = source.snapshot({"y": "red"}, now=4)
    assert peer.receive(fresh, now=4) == "applied"
    assert peer.members(now=4) == {"y": "red"}


def test_incomplete_snapshot_cannot_restore_withdrawal() -> None:
    source = PresenceSource(SESSION)
    peer = PeerPresence(SESSION)
    first, second = source.snapshot(MANY, now=0)
    peer.receive(first, now=0)
    assert peer.receive(source.withdraw("1"), now=1) == "resnapshot"
    assert peer.receive(second, now=2) == "ignored"
    assert peer.members(now=2) == {}
    _, orphan = source.snapshot(MANY, now=3)
    assert peer.receive(orphan, now=3) == "resnapshot"


def test_reordered_pages_and_withdrawal_never_resurrect_a_lifetime() -> None:
    source = PresenceSource(SESSION)
    pages = source.snapshot(MANY, now=0)
    withdrawal = source.withdraw("1")
    (empty,) = source.snapshot({}, now=1)
    for stream in permutations((*pages, withdrawal, empty)):
        peer = PeerPresence(SESSION)
        departed = False
        for message in stream:
            peer.receive(message, now=2)
            departed |= message in (withdrawal, empty)
            if departed:
                assert "1" not in peer.members(now=2)
        assert peer.members(now=2) == {}


def test_duplicate_across_pages_and_inconsistent_counts_abort_staging() -> None:
    source = PresenceSource(SESSION)
    first, second = source.snapshot(MANY, now=0)
    for bad in (
        replace(second, participants=first.participants[:1]),
        replace(first, pages=3),
    ):
        peer = PeerPresence(SESSION)
        peer.receive(first, now=0)
        assert peer.receive(bad, now=1) == "resnapshot"
        assert peer.receive(second, now=2) == "ignored"
        assert peer.members(now=2) == {}


def test_complete_snapshot_replaces_previous_view_only_at_last_page() -> None:
    source = PresenceSource(SESSION)
    peer = PeerPresence(SESSION)
    (prior,) = source.snapshot({"old": "red"}, now=0)
    peer.receive(prior, now=0)
    first, second = source.snapshot(MANY, now=10)
    peer.receive(first, now=10)
    assert peer.members(now=11) == {"old": "red"}
    peer.receive(second, now=12)
    shown = peer.members(now=12)
    assert shown == MANY
    shown.clear()
    assert peer.members(now=12) == MANY
    assert peer.members(now=40) == {}


def test_repeats_do_not_refresh_other_lifetimes_or_revive_expired_pages() -> None:
    source = PresenceSource(SESSION)
    peer = PeerPresence(SESSION)
    (first,) = source.snapshot({"x": "red", "y": "red"}, now=0)
    peer.receive(first, now=0)
    change = source.move("x", "green")
    peer.receive(change, now=10)
    assert peer.receive(first, now=25) == "ignored"
    assert peer.receive(change, now=29) == "ignored"
    assert peer.members(now=30) == {"x": "green"}
    assert peer.members(now=40) == {}
    start, end = source.snapshot(MANY, now=40)
    peer.receive(start, now=40)
    assert peer.receive(end, now=70) == "resnapshot"
    assert peer.members(now=70) == {}


@pytest.mark.parametrize("field", ["layout_id", "instance_id", "nonce"])
def test_session_isolation_and_permanent_disconnect(field: str) -> None:
    peer = PeerPresence(SESSION)
    other = PresenceSource(replace(SESSION, **{field: "b" * 64}))
    assert peer.receive(other.move("x", "red"), now=0) == "ignored"
    source = PresenceSource(SESSION)
    (initial,) = source.snapshot({"x": "red"}, now=1)
    peer.receive(initial, now=1)
    assert peer.members(now=1) == {"x": "red"}
    start, end = source.snapshot(MANY, now=2)
    peer.receive(start, now=2)
    peer.disconnect()
    assert peer.receive(end, now=3) == "ignored"
    assert peer.receive(source.move("x", "blue"), now=3) == "ignored"
    assert peer.members(now=3) == {}
