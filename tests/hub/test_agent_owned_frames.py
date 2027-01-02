"""A session with an inbox and no listen leg may own a frame."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from punt_lux.hub.frame_end_outcome import FrameEnded
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.inbox import drop_session, inbox_for
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.operations import OpError
from tests.hub.owned_frame_rig import Rig

if TYPE_CHECKING:
    from collections.abc import Iterator

_AGENT = ConnectionId("inbox-only-agent")


@pytest.fixture
def rig() -> Iterator[Rig]:
    """A store where ``_AGENT`` has arrived and holds an inbox, and no leg."""
    store = Rig(GracePeriod.default())
    store.factory.lifecycle.arrive(_AGENT, UNOBSERVED)
    inbox_for(_AGENT)
    yield store
    drop_session(_AGENT)


def test_a_session_with_an_inbox_may_declare_an_owned_owner_frame(rig: Rig) -> None:
    shown = rig.show(_AGENT, "s1", end_action="owner")

    assert not isinstance(shown, OpError), shown
    assert rig.holds_content(_AGENT, "s1")


def test_a_session_whose_inbox_was_dropped_is_refused(rig: Rig) -> None:
    drop_session(_AGENT)

    shown = rig.show(_AGENT, "s1", end_action="owner")

    assert isinstance(shown, OpError)
    assert shown.code == "push_required"
    assert not rig.holds_content(_AGENT, "s1")


def test_close_removes_the_window_at_once(rig: Rig) -> None:
    rig.show(_AGENT, "s1", end_action="owner")

    ended = rig.factory.display.frames.end_current(
        ConnectionScopedId.compose(_AGENT, "board")
    )

    assert isinstance(ended, FrameEnded), ended
    assert not rig.holds_content(_AGENT, "s1")


def test_the_frame_outlives_its_departed_session_by_the_grace(rig: Rig) -> None:
    rig.show(_AGENT, "s1", end_action="owner")
    rig.factory.lifecycle.depart(_AGENT)

    rig.clock.now = GracePeriod.default().seconds - 1
    rig.sweep()

    assert rig.holds_content(_AGENT, "s1")


def test_the_frame_goes_once_the_grace_after_departure_passes(rig: Rig) -> None:
    rig.show(_AGENT, "s1", end_action="owner")
    rig.factory.lifecycle.depart(_AGENT)

    rig.clock.now = GracePeriod.default().seconds
    rig.sweep()

    assert not rig.holds_content(_AGENT, "s1")


def _return_and_show_again(rig: Rig) -> None:
    """Depart, come back under the same id, subscribe, and show the window again."""
    rig.show(_AGENT, "s1", end_action="owner")
    rig.factory.lifecycle.depart(_AGENT)
    drop_session(_AGENT)
    rig.factory.lifecycle.arrive(_AGENT, UNOBSERVED)
    inbox_for(_AGENT)
    shown = rig.show(_AGENT, "s1", end_action="owner")
    assert not isinstance(shown, OpError), shown


def test_a_window_shown_again_by_a_returned_session_stays(rig: Rig) -> None:
    _return_and_show_again(rig)

    rig.clock.now = GracePeriod.default().seconds * 2
    rig.sweep()

    assert rig.holds_content(_AGENT, "s1")


def test_a_later_departure_schedules_the_reshown_window_again(rig: Rig) -> None:
    _return_and_show_again(rig)
    rig.clock.now = GracePeriod.default().seconds * 2
    rig.factory.lifecycle.depart(_AGENT)

    rig.clock.now += GracePeriod.default().seconds
    rig.sweep()

    assert not rig.holds_content(_AGENT, "s1")
