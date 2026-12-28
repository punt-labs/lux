"""A session that gets its inbox again has returned: it hears what it is owed."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Self, cast, final

import pytest

from punt_lux.hub import inbox
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_factory import hub_element_factory
from punt_lux.hub.inbox import (
    bind_inbox,
    drop_session,
    ensure_writer,
    inbox_depth_for,
)
from punt_lux.hub.menu_presence import MarkMenusSink
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.operations.ports import HubPorts
from punt_lux.operations.pubsub import PubSubOperations
from punt_lux.operations.scene_deps import SceneOperationsDeps
from punt_lux.operations.scenes import SceneOperations
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.operations import OpError, Scope, UpdateRequest
from punt_lux.wire.operations.pubsub import Received
from punt_lux.wire.operations.recv_wait import RecvWait
from tests.hub.owned_frame_rig import Leg, Rig

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from punt_lux.operations.display_port import DisplayPort

_A = ConnectionId("returning-agent")
_GRACE = GracePeriod.default().seconds


def _scene(name: str) -> SceneId:
    return SceneId(ConnectionScopedId.compose(_A, name))


@final
class _Marker:
    marked: set[SceneId]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self.marked = set()
        return self

    def mark_dirty(self, scene_id: SceneId) -> None:
        self.marked.add(scene_id)

    def mark_menus(self) -> None:
        """Ignore menu marks."""


class _CompanionLeg(Leg):
    """The socket an MCP session holds beside its inbox."""

    @property
    def accompanies_inbox(self) -> bool:
        return True


@final
class _Agent:
    """One agent session, driven through the operations production drives."""

    rig: Rig
    _bus: PubSubOperations
    _scope: Scope

    def __new__(cls, rig: Rig, hub: Hub) -> Self:
        self = super().__new__(cls)
        self.rig = rig
        ports = HubPorts(
            element_factory=hub_element_factory,
            ensure_writer=ensure_writer,
            bind_inbox=bind_inbox,
            inbox_depth=inbox_depth_for,
            display_port=cast("DisplayPort", object()),
        )
        self._bus = PubSubOperations(hub, rig.factory.lifecycle, ports)
        self._scope = Scope.in_process(_A)
        return self

    def arrives(self) -> None:
        self.rig.factory.lifecycle.arrive(_A, UNOBSERVED)
        self.subscribes("game")

    def subscribes(self, topic: str) -> None:
        self._bus.subscribe(topic, scope=self._scope)

    def leaves(self) -> None:
        self.rig.factory.lifecycle.depart(_A)

    def shows(self, scene: str = "s1") -> None:
        shown = self.rig.show(_A, scene, end_action="owner")
        assert not isinstance(shown, OpError), shown

    def updates(self, scene: str = "s1") -> None:
        deps = SceneOperationsDeps(
            self.rig.factory.display, _Marker(), hub_element_factory, Hub()
        )
        request = UpdateRequest.model_validate(
            {"patches": [{"id": "t", "set": {"content": "your move"}}]}
        )
        updated = SceneOperations(deps).update(scene, request, scope=self._scope)
        assert not isinstance(updated, OpError), updated

    def closes_the_window(self) -> None:
        frame = ConnectionScopedId.compose(_A, "board")
        self.rig.factory.display.frames.end_current(frame)

    def waits_out_the_grace(self) -> None:
        self.rig.clock.now += _GRACE + 1
        self.rig.sweep()

    def holds_window(self) -> bool:
        return self.rig.holds_content(_A, "s1")

    def scenes_owned(self) -> set[SceneId]:
        owned = self.rig.factory.display.elements_owned_by(_A)
        return {scene for scene, _element in owned}

    def recv_all(self) -> list[str]:
        """Return the topic of every event ``topic_recv`` hands the session."""

        async def drain() -> list[str]:
            topics: list[str] = []
            while True:
                received = await self._bus.receive(scope=self._scope, wait=RecvWait(0))
                assert isinstance(received, Received), received
                if received.event is None:
                    return topics
                topics.append(received.event.topic)

        return asyncio.run(drain())


@pytest.fixture
def agent(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Agent]:
    """An arrived, subscribed session whose inbox step runs on the rig's store."""
    rig = Rig(GracePeriod.default())
    hub = Hub()
    monkeypatch.setattr(inbox, "hub_lifecycle", rig.factory.lifecycle)
    monkeypatch.setattr(inbox, "hub", hub)
    session = _Agent(rig, hub)
    session.arrives()
    yield session
    drop_session(_A)


def test_a_close_left_unread_is_told_to_the_replaced_session(agent: _Agent) -> None:
    agent.shows()
    agent.closes_the_window()
    agent.leaves()

    agent.arrives()

    assert agent.recv_all() == ["lux.frame"]


def test_a_close_made_while_the_session_was_away_is_told(agent: _Agent) -> None:
    agent.shows()
    agent.leaves()
    agent.closes_the_window()

    agent.arrives()

    assert agent.recv_all() == ["lux.frame"]


def _subscribe_to_more(agent: _Agent) -> None:
    agent.subscribes("chat")


def _set_a_menu(_agent: _Agent) -> None:
    """The inbox step ``menu_set`` runs for a session."""
    ensure_writer(_A, UNOBSERVED)


@pytest.mark.parametrize("again", [_subscribe_to_more, _set_a_menu])
def test_a_live_session_gets_no_second_notice(
    agent: _Agent, again: Callable[[_Agent], None]
) -> None:
    agent.shows()
    agent.closes_the_window()

    again(agent)

    assert agent.recv_all() == ["lux.frame"]


def test_a_returned_session_keeps_its_window_without_showing_it(agent: _Agent) -> None:
    agent.shows()
    agent.leaves()

    agent.arrives()
    agent.waits_out_the_grace()

    assert agent.holds_window()


def test_a_returned_session_can_update_its_window(agent: _Agent) -> None:
    agent.shows()
    agent.leaves()

    agent.arrives()

    agent.updates()


def test_losing_the_socket_beside_the_inbox_keeps_the_window(agent: _Agent) -> None:
    leg = _CompanionLeg()
    lifecycle = agent.rig.factory.lifecycle
    lifecycle.attach(_A, Rig.identity("agent"), leg, UNOBSERVED)
    agent.shows()

    lifecycle.detach(_A, leg)
    agent.waits_out_the_grace()

    assert agent.holds_window()


def test_a_session_that_departs_after_losing_that_socket_loses_the_window(
    agent: _Agent,
) -> None:
    leg = _CompanionLeg()
    lifecycle = agent.rig.factory.lifecycle
    lifecycle.attach(_A, Rig.identity("agent"), leg, UNOBSERVED)
    agent.shows()
    lifecycle.detach(_A, leg)

    agent.leaves()
    agent.waits_out_the_grace()

    assert not agent.holds_window()


def test_a_show_calls_off_the_removal_a_lost_asking_leg_scheduled(
    agent: _Agent,
) -> None:
    # An applet that also subscribed holds an inbox and a leg that is asked.
    leg = agent.rig.connect(_A)
    agent.shows()
    agent.rig.disconnect(_A, leg)

    agent.shows()
    agent.waits_out_the_grace()

    assert agent.holds_window()


@pytest.mark.parametrize(
    "shown_again",
    [pytest.param((), id="no-show"), pytest.param(("s1",), id="one-shown-again")],
)
def test_a_returned_session_owns_and_updates_every_scene_of_a_frame(
    agent: _Agent, shown_again: tuple[str, ...]
) -> None:
    agent.shows("s1")
    agent.shows("s2")
    agent.leaves()

    agent.arrives()
    for scene in shown_again:
        agent.shows(scene)

    assert agent.scenes_owned() == {_scene("s1"), _scene("s2")}
    agent.updates("s1")
    agent.updates("s2")


def test_a_return_resends_its_scenes_so_their_titles_name_it_again(
    agent: _Agent,
) -> None:
    agent.shows()
    agent.leaves()
    marker = _Marker()
    agent.rig.factory.lifecycle.present_as(marker, MarkMenusSink(marker))

    agent.arrives()

    assert marker.marked == {_scene("s1")}
