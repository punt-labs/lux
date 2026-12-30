"""A Clients menu click, all the way round: Hub → wire → display → Hub.

The unit tests hold each leg on its own. This one runs the whole thing through
production code with nothing stubbed but the ImGui module and the process
boundary: the Hub composes the menu from its live clients, the wire payload the
replicator would send is decoded by the display's own model, a user clicks a leaf
in that model, and the invocation it emits is dispatched Hub-side — to the client
that registered the command, or to the Hub itself for Details.

What it catches that the unit tests cannot: a leaf id the display cannot parse
back, a nesting the decoder drops, or a Details command that routes to a client
instead of being answered. A Details entry exists only for a connection that
registered no command (DES-099), named by its program token, never "Details".
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.display.menus import Submenu
from punt_lux.display.menus.menu_click import MenuHandlers
from punt_lux.display.menus.wire import WireMenu
from punt_lux.display.menus.wire_field import WireField
from punt_lux.hub.callback_hold import CallbackRouter
from punt_lux.hub.callback_menu import CallbackMenuReplica
from punt_lux.hub.client_lifecycle import ClientLifecycle
from punt_lux.hub.details_binding import DetailsBinding
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub import Hub
from punt_lux.hub.hub_clients import HubClientRegistry
from punt_lux.hub.hub_display import HubDisplay
from punt_lux.hub.hub_interaction_dispatch import HubInteractionDispatch
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.operations.client_details import ClientDetailsOperations
from punt_lux.operations.client_details_port import ClientDetailsPort
from punt_lux.operations.client_listing import ClientListing
from punt_lux.operations.scene_installer import SceneInstaller
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.table import TableElement
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.session_callback import SessionCallback
from tests.menu_doubles import FakeImGui, ignore

if TYPE_CHECKING:
    from punt_lux.wire.model import RemoteEventHandlerInvocation

pytestmark = pytest.mark.integration

_NOTES = ConnectionId("notes-session")
_VOXD = ConnectionId("voxd")
HOST = LocalHost.name()
_ZSPEC = ConnectionId("zspec-session")
_ETHOS = ConnectionId("ethos-session")


def _zero_inbox_depth(_connection_id: ConnectionId) -> int:
    """Report every connection's inbox empty; this test doesn't exercise it."""
    return 0


@final
class _Leg:
    """A client's listen leg, counting the clicks pushed to it."""

    _woken: int
    __slots__ = ("_woken",)

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._woken = 0
        return self

    def wake(self) -> None:
        self._woken += 1

    @property
    def woken(self) -> int:
        return self._woken


@final
class _Marks:
    """The dirty marker; the replicator is not what this test drives."""

    def mark_dirty(self, scene_id: SceneId) -> None:
        """A Details install marks its scene for the one sender."""

    def mark_menus(self) -> None:
        """A registration marks the menu for the one sender."""


@final
class _Wired:
    """A Hub with two live clients, and the display model of the menu it composes."""

    _store: HubDisplay
    _clients: HubClientRegistry
    _lifecycle: ClientLifecycle
    _details: ClientDetailsPort
    _router: CallbackRouter
    _legs: dict[ConnectionId, _Leg]
    _sent: list[RemoteEventHandlerInvocation]
    __slots__ = (
        "_clients",
        "_details",
        "_legs",
        "_lifecycle",
        "_router",
        "_sent",
        "_store",
    )

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        display = factory.display
        self._store = display
        self._clients = factory.clients
        self._lifecycle = factory.lifecycle
        marks = _Marks()
        listing = ClientListing(display, self._clients, Hub(), _zero_inbox_depth)
        self._details = ClientDetailsPort(
            ClientDetailsOperations(listing, SceneInstaller(display, marks))
        )
        self._router = CallbackRouter(self._clients)
        self._legs = {}
        self._sent = []
        return self

    def connect_without_commands(
        self, connection_id: ConnectionId, identity: ClientIdentity
    ) -> None:
        """Bring up an agent session that registered no command at all."""
        leg = _Leg()
        self._legs[connection_id] = leg
        self._lifecycle.attach(connection_id, identity, leg, UNOBSERVED)

    def connect(self, connection_id: ConnectionId, identity: ClientIdentity) -> None:
        """Bring a client up the way the listen route does, and register a command."""
        leg = _Leg()
        self._legs[connection_id] = leg
        self._lifecycle.attach(connection_id, identity, leg, UNOBSERVED)
        command = (
            SessionCallback(id="music", label="Music")
            if connection_id == _VOXD
            else SessionCallback(id="notes", label="Notes")
        )
        self._lifecycle.register_callback(connection_id, command, UNOBSERVED)

    def draw(self, *clicks: str) -> FakeImGui:
        """Decode the wire the Hub would send and draw it, clicking what is named.

        The wire goes through the display's own boundary check, so a menu the
        Hub composes but the display would refuse fails here rather than going
        missing from the bar in front of the user.
        """
        imgui = FakeImGui(clicks)
        field = WireField("callback_menus")
        for wire in CallbackMenuReplica(self._clients).callback_menu_wire():
            menu = WireMenu.of_payload(wire, field=field)
            handlers = MenuHandlers(self._sent.append, ignore, HubId.stub())
            Submenu.from_wire(menu, handlers).render(imgui)
        return imgui

    def dispatch_sent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Dispatch every emitted click Hub-side, as luxd's socket handler does."""
        binding = DetailsBinding()
        binding.bind(self._details)
        monkeypatch.setattr("punt_lux.hub.details_instance.hub_client_details", binding)
        monkeypatch.setattr(
            "punt_lux.hub.replicator_instance.hub_callback_router", self._router
        )
        for invocation in self._sent:
            HubInteractionDispatch.dispatch(invocation)

    def sweep(self, connection_id: ConnectionId) -> None:
        """Drop a client the way the lease sweep does, after the menu was drawn."""
        self._lifecycle.depart(connection_id)

    def has_details(self, connection_id: ConnectionId) -> bool:
        """Whether the Hub holds a details scene for this client."""
        return self._scene(connection_id) in self._store.live_scene_ids()

    @staticmethod
    def _scene(connection_id: ConnectionId) -> SceneId:
        # The Details scene is composed against the client it describes
        # (DES-086) — the same connection that owns it.
        return SceneId(
            ConnectionScopedId.compose(
                connection_id, f"lux.client-details.{connection_id}"
            )
        )

    def woken(self, connection_id: ConnectionId) -> int:
        return self._legs[connection_id].woken

    def scene_rows(self, connection_id: ConnectionId) -> dict[str, str]:
        """Read back the details table the Hub installed for one client."""
        root = self._store.scene_roots(self._scene(connection_id))[0]
        assert isinstance(root, TableElement)
        return {str(row[0]): str(row[1]) for row in root.rows}


def _wired_with_two_clients() -> _Wired:
    wired = _Wired()
    wired.connect(
        _NOTES,
        ClientIdentity(
            kind="applet", name="lux · lux · #4b97 · lux-notes", repo="/w/lux"
        ),
    )
    wired.connect(_VOXD, ClientIdentity(kind="app", name="voxd"))
    return wired


def _wired_with_two_agents() -> _Wired:
    """Two agent sessions of different repositories, neither with a command."""
    wired = _Wired()
    wired.connect_without_commands(
        _ZSPEC, ClientIdentity(kind="mcp-session", name="z-spec", repo="/w/lux")
    )
    wired.connect_without_commands(
        _ETHOS, ClientIdentity(kind="mcp-session", name="ethos", repo="/w/ethos")
    )
    return wired


def test_the_display_draws_what_the_hub_composed() -> None:
    imgui = _wired_with_two_clients().draw()

    assert imgui.labels_under() == ("Projects", "Services")
    assert imgui.labels_under("Projects") == ("lux",)
    assert imgui.labels_under("Projects", "lux") == ("Notes",)
    assert imgui.labels_under("Services") == (HOST,)
    assert imgui.labels_under("Services", HOST) == ("voxd",)
    assert imgui.labels_under("Services", HOST, "voxd") == ("Music",)


def test_a_client_with_commands_gets_no_details_entry() -> None:
    imgui = _wired_with_two_clients().draw()

    assert imgui.labels_under("Projects", "lux") == ("Notes",)
    assert imgui.labels_under("Services", HOST, "voxd") == ("Music",)


def test_a_client_without_commands_is_one_entry_named_by_its_program() -> None:
    imgui = _wired_with_two_agents().draw()

    assert imgui.labels_under("Projects") == ("ethos", "lux")
    assert imgui.labels_under("Projects", "lux") == ("z-spec",)
    assert imgui.labels_under("Projects", "ethos") == ("ethos",)
    assert "Details" not in imgui.labels_under("Projects", "lux")


def test_a_command_click_reaches_the_client_that_registered_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wired = _wired_with_two_clients()

    wired.draw("Music")
    wired.dispatch_sent(monkeypatch)

    assert wired.woken(_VOXD) == 1
    assert wired.woken(_NOTES) == 0


def test_a_program_entry_click_is_answered_by_the_hub_with_that_clients_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The whole point of Details: what the label stopped saying, said here."""
    wired = _wired_with_two_agents()

    wired.draw("z-spec")
    wired.dispatch_sent(monkeypatch)

    assert wired.woken(_ZSPEC) == 0  # the Hub answered; no client was woken
    assert wired.woken(_ETHOS) == 0
    zspec = wired.scene_rows(_ZSPEC)
    assert zspec["Client"] == "lux"
    assert zspec["Declared name"] == "z-spec"
    assert zspec["Kind"] == "mcp-session"
    assert zspec["Repository"] == "/w/lux"
    assert not wired.has_details(_ETHOS)  # only the clicked entry opened a frame


def test_pi_menu_title_opens_the_owning_connection_without_waking_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wired = _Wired()
    owner = ConnectionId("pi-owner")
    identity = ClientIdentity(
        kind="mcp-session",
        name="Pi 0123456789abcdef",
        friendly="Pi · Board design",
        repo="/w/lux",
        agent="pi",
    )
    wired.connect_without_commands(owner, identity)
    menu = wired.draw("Pi · Board design")
    assert menu.labels_under("Projects", "lux") == ("Pi · Board design",)
    wired.dispatch_sent(monkeypatch)
    assert wired.woken(owner) == 0
    rows = wired.scene_rows(owner)
    assert rows["Repository"] == "/w/lux"
    assert rows["Kind"] == "mcp-session"
    assert rows["Declared name"] == identity.name


def test_two_checkouts_of_one_name_are_numbered_all_the_way_to_the_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wired = _Wired()
    for connection, repo in (("first", "/w/lux"), ("second", "/forks/lux")):
        wired.connect_without_commands(
            ConnectionId(connection),
            ClientIdentity(kind="mcp-session", name=connection, repo=repo),
        )

    imgui = wired.draw("first", "second")
    wired.dispatch_sent(monkeypatch)

    assert imgui.labels_under("Projects") == ("lux", "lux (2)")
    # The frame each click opened is titled for the client the menu named.
    assert wired.scene_rows(ConnectionId("first"))["Client"] == "lux"
    assert wired.scene_rows(ConnectionId("second"))["Client"] == "lux (2)"


def test_a_details_scene_installs_no_scene_for_a_client_that_left(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A click can outlive its client; the Hub refuses rather than paint a blank.

    A refusal paints nothing, so the log is the only place it shows. The line
    names the connection, because that is what tells a reader which entry the
    user clicked when the frame they expected never opened.
    """
    wired = _wired_with_two_agents()
    wired.draw("z-spec", "ethos")
    wired.sweep(_ETHOS)  # its lease lapsed between the paint and the pointer

    with caplog.at_level(logging.INFO):
        wired.dispatch_sent(monkeypatch)

    assert not wired.has_details(_ETHOS)
    assert wired.scene_rows(_ZSPEC)["Client"] == "lux"
    assert f"Details clicked for {_ETHOS}" in caplog.text
    assert "no longer holds a session for" in caplog.text
