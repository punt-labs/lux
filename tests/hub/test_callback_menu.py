"""CallbackMenu — the uniform ``Clients ▸ <client> ▸ <command>`` menu build.

One ``Clients`` menu holds one submenu per identified live client that earns a
place, named by the roster, that client's commands as the leaves. A client
earns a submenu by registering a command, or by being the agent (an
mcp-session) that drives the display; the agent registers none, so it shows one
Hub-answered entry named for itself. Unidentified clients, and non-agent clients
with no callbacks, contribute nothing; each leaf id round-trips a click to
whoever owns it.
"""

from __future__ import annotations

from typing import final

from punt_lux.hub.callback_menu import CallbackMenu, CallbackMenuReplica
from punt_lux.hub.client_roster import ClientRoster
from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.grace_period import GracePeriod
from punt_lux.hub.grace_setting import GraceSetting
from punt_lux.hub.hub_store_factory import HubStoreFactory
from punt_lux.hub.named_sessions import NamedSessions
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.applet_name_format import format_name
from punt_lux.wire.model.client_identity import ClientIdentity, ClientKind
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.menu_models import Menu, MenuAction, MenuSeparator
from punt_lux.wire.model.session_callback import CallbackInvocation, SessionCallback
from tests.roster_access import release_of


@final
class _SilentLeg:
    """A listen leg stand-in: the menu needs a client to hold one, not to push."""

    def wake(self) -> None:
        """No delivery here — these tests are about what the bar shows."""


def _session(
    name: str,
    repo: str | None,
    *callbacks: SessionCallback,
    kind: ClientKind = "mcp-session",
) -> ClientSession:
    """Build an identified session holding a leg and the callbacks it registered.

    The leg comes first because taking the slot clears what its last occupant
    owned, and because an entry with no leg to push a click to cannot be held.
    """
    session = (
        ClientSession(0.0)
        .with_identity(ClientIdentity(kind=kind, name=name, repo=repo))
        .attached(_SilentLeg())
    )
    for callback in callbacks:
        session = session.with_callback(callback)
    return session


def test_project_conversations_number_equal_titles_and_keep_distinct_actions() -> None:
    def agent(name: str) -> ClientSession:
        identity = ClientIdentity(
            kind="mcp-session", name=name, repo="/w/lux", friendly="OpenCode · Tests"
        )
        return _session(name, "/w/lux").with_identity(identity)

    projects = _clients_menu(_menus(("a", agent("owner1")), ("b", agent("owner2"))))
    project = projects.items[0]
    assert isinstance(project, Menu)
    assert project.label == "lux"
    assert _labels_under(project) == ["OpenCode · Tests", "OpenCode · Tests (2)"]
    assert len({a.id for a in project.items if isinstance(a, MenuAction)}) == 2


def _alerts() -> SessionCallback:
    return SessionCallback(id="alerts", label="Alerts")


def _menus(
    *sessions: tuple[str, ClientSession], roster: ClientRoster | None = None
) -> list[Menu]:
    """Compose the menu for the given connections, in the order they connected.

    One read of the live clients, named — what the registry hands over from inside
    its lock. Passing a roster across calls makes several reads of one Hub.
    """
    live = {ConnectionId(name): session for name, session in sessions}
    return CallbackMenu().read(NamedSessions.over(live, roster or ClientRoster()))


def _top_menu(menus: list[Menu], label: str) -> Menu:
    """Return the one top-level menu named *label*, failing loudly otherwise."""
    found = [menu for menu in menus if menu.label == label]
    assert len(found) == 1, f"expected one {label!r} menu in {[m.label for m in menus]}"
    return found[0]


def _clients_menu(menus: list[Menu]) -> Menu:
    """Return the ``Projects`` menu, failing loudly when there is not one."""
    return _top_menu(menus, "Projects")


def _labels_under(menu: Menu) -> list[str]:
    """Return the labels directly under *menu*, skipping the rule."""
    return [entry.label for entry in menu.items if not isinstance(entry, MenuSeparator)]


def _service_names(menus: list[Menu]) -> list[str]:
    """Return the names listed under every host of the ``Services`` menu."""
    return [
        name
        for host in _top_menu(menus, "Services").items
        if isinstance(host, Menu)
        for name in _labels_under(host)
    ]


def _submenu(menus: list[Menu], label: str, top: str = "Projects") -> Menu:
    """Return one client's submenu from under the top-level menu *top*."""
    found = [
        entry
        for entry in _top_menu(menus, top).items
        if isinstance(entry, Menu) and entry.label == label
    ]
    assert len(found) == 1, f"expected one {label!r} submenu, got {len(found)}"
    return found[0]


class TestTheClientsMenu:
    """Every client's commands sit under the one ``Clients`` menu."""

    def test_a_one_command_client_is_a_submenu_under_clients(self) -> None:
        conn = ConnectionId("lux")

        menus = _menus(("lux", _session("claude", "/w/lux", _alerts())))

        client = _submenu(menus, "lux")
        assert _labels_under(client) == ["Alerts"]
        assert client.items[0] == MenuAction(
            id=CallbackInvocation(conn, "alerts").menu_id, label="Alerts"
        )

    def test_a_callbacks_frame_id_threads_onto_its_leaf_scoped_to_its_connection(
        self,
    ) -> None:
        # The leaf's frame_id must be the connection-scoped id -- the same
        # composition FrameBook keys frames by (DES-086) -- never the raw
        # local name, or a Display-local raise finds nothing to restore.
        conn = ConnectionId("lux")
        callback = SessionCallback(id="alerts", label="Alerts", frame_id="alerts-lux")

        menus = _menus(("lux", _session("claude", "/w/lux", callback)))

        client = _submenu(menus, "lux")
        assert client.items[0] == MenuAction(
            id=CallbackInvocation(conn, "alerts").menu_id,
            label="Alerts",
            frame_id=ConnectionScopedId.compose(conn, "alerts-lux"),
        )

    def test_a_many_command_client_has_the_same_shape(self) -> None:
        session = _session(
            "claude",
            "/w/lux",
            SessionCallback(id="alerts", label="Alerts"),
            SessionCallback(id="build", label="Build"),
        )

        menus = _menus(("lux", session))

        # One Clients menu, one submenu in it, several leaves — no flattening
        # and no count-dependent shape.
        assert len(_clients_menu(menus).items) == 1
        assert _labels_under(_submenu(menus, "lux")) == ["Alerts", "Build"]

    def test_a_leaf_is_named_for_the_command_alone(self) -> None:
        """The hierarchy disambiguates, so the leaf label carries nothing else."""
        menus = _menus(
            ("s", _session("lux · lux · #4b97 · lux-alerts", "/w/lux", _alerts()))
        )

        assert _labels_under(_submenu(menus, "lux")) == ["Alerts"]

    def test_two_clients_are_two_submenus_under_the_one_menu(self) -> None:
        vox, lux = ConnectionId("vox"), ConnectionId("lux")

        menus = _menus(
            ("vox", _session("claude", "/w/vox", _alerts())),
            ("lux", _session("claude", "/w/lux", _alerts())),
        )

        assert _labels_under(_clients_menu(menus)) == ["lux", "vox"]
        # The leaf ids carry their own connection, so a click routes correctly.
        assert _submenu(menus, "lux").items[0] == MenuAction(
            id=CallbackInvocation(lux, "alerts").menu_id, label="Alerts"
        )
        assert _submenu(menus, "vox").items[0] == MenuAction(
            id=CallbackInvocation(vox, "alerts").menu_id, label="Alerts"
        )

    def test_submenus_are_ordered_by_label(self) -> None:
        menus = _menus(
            ("q", _session("claude", "/w/quarry", _alerts())),
            ("l", _session("claude", "/w/lux", _alerts())),
        )

        assert _labels_under(_clients_menu(menus)) == ["lux", "quarry"]

    def test_no_client_means_no_clients_menu(self) -> None:
        assert _menus() == []


class TestEveryKindIsAClient:
    """A daemon and a session are both clients and read the same way."""

    def test_a_machine_wide_daemon_is_a_service_not_a_project(self) -> None:
        voxd = _session(
            "voxd", None, SessionCallback(id="music", label="Music"), kind="app"
        )

        menus = _menus(("vox", voxd))

        assert [menu.label for menu in menus] == ["Services"]
        assert _service_names(menus) == ["voxd"]
        (host,) = _top_menu(menus, "Services").items
        assert isinstance(host, Menu)
        (voxd_menu,) = host.items
        assert isinstance(voxd_menu, Menu)
        assert _labels_under(voxd_menu) == ["Music"]

    def test_a_daemon_and_a_session_are_listed_under_their_own_menus(self) -> None:
        """A repository is a project; a machine-wide daemon is a service."""
        voxd = _session(
            "voxd", None, SessionCallback(id="music", label="Music"), kind="app"
        )

        menus = _menus(
            ("vox", voxd),
            (
                "lux",
                _session(
                    "lux · lux · #4b97 · lux-alerts", "/w/lux", _alerts(), kind="applet"
                ),
            ),
        )

        assert [menu.label for menu in menus] == ["Projects", "Services"]
        assert _labels_under(_clients_menu(menus)) == ["lux"]
        assert _service_names(menus) == ["voxd"]


class TestWhatANameIs:
    """A client is called after the place it works, numbered when two collide."""

    def test_a_client_is_named_for_its_repository(self) -> None:
        """Not for its declared name, which carries a distinctness token."""
        menus = _menus(
            (
                "s",
                _session(
                    "lux · lux · #4b97 · lux-alerts",
                    "/Users/someone/lux",
                    _alerts(),
                    kind="applet",
                ),
            )
        )

        assert _labels_under(_clients_menu(menus)) == ["lux"]

    def test_a_client_with_no_repository_is_called_what_it_calls_itself(self) -> None:
        session = _session("lux-cli", None, _alerts(), kind="cli")

        menus = _menus(("cli", session))

        assert _service_names(menus) == ["lux-cli"]

    def test_a_client_working_at_the_root_is_the_project_slash(self) -> None:
        """``/`` is absolute, so it is an accepted repo — and it has no basename.

        A blank label is one the Menu model refuses, so composing this client's
        submenu raised where the bar is built.
        """
        menus = _menus(("root", _session("lux-cli", "/", _alerts(), kind="cli")))

        assert _labels_under(_submenu(menus, "/")) == ["Alerts"]

    def test_a_client_at_the_root_does_not_take_the_bar_down_with_it(self) -> None:
        """The whole menu is composed at once, so one bad label cost everyone."""
        menus = _menus(
            ("root", _session("lux-cli", "/", _alerts(), kind="cli")),
            ("lux", _session("claude", "/w/lux", _alerts())),
        )

        assert _labels_under(_clients_menu(menus)) == ["/", "lux"]

    def test_two_clients_on_one_repository_are_numbered(self) -> None:
        menus = _menus(
            ("first", _session("claude", "/w/lux", _alerts())),
            ("second", _session("lux · lux · #4b97 · lux-alerts", "/x/lux", _alerts())),
        )

        assert _labels_under(_clients_menu(menus)) == ["lux", "lux (2)"]

    def test_a_menu_read_that_omits_a_client_does_not_rename_the_rest(self) -> None:
        """A departure is stated by the registry, never inferred from a read.

        This read shows only the second client, but nobody told the roster the
        first had gone, so the second still holds its number as a session name
        (frame titles). Its submenu is titled for the projects the read shows,
        so it reads ``lux``. A name moves when a session is removed — see
        :meth:`test_the_client_left_alone_by_a_departure_loses_its_number`.
        """
        roster = ClientRoster()
        first = ("first", _session("claude", "/w/lux", _alerts()))
        second = ("second", _session("claude", "/x/lux", _alerts()))
        assert _labels_under(_clients_menu(_menus(first, second, roster=roster))) == [
            "lux",
            "lux (2)",
        ]

        menus = _menus(second, roster=roster)

        assert _labels_under(_clients_menu(menus)) == ["lux"]
        assert roster.held()[ConnectionId("second")] == "lux (2)"

    def test_the_client_left_alone_by_a_departure_loses_its_number(self) -> None:
        """A number is for telling two clients apart; alone, there is nobody to tell."""
        roster = ClientRoster()
        first = ("first", _session("claude", "/w/lux", _alerts()))
        second = ("second", _session("claude", "/x/lux", _alerts()))
        _menus(first, second, roster=roster)

        release_of(roster).release([ConnectionId("first")])
        menus = _menus(second, roster=roster)

        assert _labels_under(_clients_menu(menus)) == ["lux"]

    def test_a_client_keeps_its_name_across_a_leg_that_re_attaches(self) -> None:
        """The window between an attach and its re-registration must not rename.

        Taking the listen slot clears the callbacks the last occupant owned, so
        for that moment the client holds none. Its name is not the menu's to
        release — it belongs to the connection, which never went away.
        """
        roster = ClientRoster()
        first = ("first", _session("claude", "/w/lux", _alerts()))
        second = ("second", _session("claude", "/x/lux", _alerts()))
        _menus(first, second, roster=roster)
        assert roster.held()[ConnectionId("second")] == "lux (2)"

        # The first client re-attaches its leg: identity and connection intact,
        # callbacks cleared until it registers again.
        reattached = ("first", _session("claude", "/w/lux"))
        _menus(reattached, second, roster=roster)  # the menu read in that window
        menus = _menus(first, second, roster=roster)  # and after re-registering

        assert _labels_under(_clients_menu(menus)) == ["lux", "lux (2)"]
        assert roster.held()[ConnectionId("first")] == "lux"
        assert roster.held()[ConnectionId("second")] == "lux (2)"

    def test_the_name_the_departed_client_held_goes_to_the_next(self) -> None:
        roster = ClientRoster()
        first = ("first", _session("claude", "/w/lux", _alerts()))
        second = ("second", _session("claude", "/x/lux", _alerts()))
        _menus(first, second, roster=roster)

        # The first goes — the registry says so as it removes the session — and a
        # newcomer arrives on the repository it named. The survivor keeps its number
        # and the newcomer takes the freed plain name.
        release_of(roster).release([ConnectionId("first")])
        third = ("third", _session("claude", "/w/lux", _alerts()))
        menus = _menus(second, third, roster=roster)

        assert _labels_under(_clients_menu(menus)) == ["lux", "lux (2)"]
        assert roster.held()[ConnectionId("second")] == "lux (2)"
        assert roster.held()[ConnectionId("third")] == "lux"


class TestTheDetailsEntry:
    """A connection with no callbacks gets one entry, named for itself."""

    def test_a_callbackless_connection_gets_one_entry_named_for_it(self) -> None:
        conn = ConnectionId("mcp")
        menus = _menus(("mcp", _session("claude", "/w/lux")))

        (entry,) = _submenu(menus, "lux").items
        assert isinstance(entry, MenuAction)
        assert entry.label == "claude"
        assert CallbackInvocation.from_menu_id(entry.id).connection_id == conn
        assert CallbackInvocation.from_menu_id(entry.id).is_details

    def test_the_entry_carries_the_frame_the_scene_installer_keys_it_by(self) -> None:
        conn = ConnectionId("mcp")
        menus = _menus(("mcp", _session("claude", "/w/lux")))

        (entry,) = _submenu(menus, "lux").items
        assert isinstance(entry, MenuAction)
        assert entry.frame_id == ConnectionScopedId.compose(
            conn, f"lux.client-details.{conn}"
        )

    def test_a_connection_with_a_callback_gets_no_entry(self) -> None:
        menus = _menus(("lux", _session("claude", "/w/lux", _alerts())))

        assert _labels_under(_submenu(menus, "lux")) == ["Alerts"]

    def test_two_callbackless_connections_in_one_repo_get_two_entries(self) -> None:
        menus = _menus(
            ("a", _session("claude-a", "/w/lux")),
            ("b", _session("claude-b", "/w/lux")),
        )

        entries = [
            label
            for submenu in _clients_menu(menus).items
            if isinstance(submenu, Menu)
            for label in _labels_under(submenu)
        ]
        assert sorted(entries) == ["claude-a", "claude-b"]

    def test_two_sessions_with_the_same_program_are_told_apart_by_their_submenus(
        self,
    ) -> None:
        menus = _menus(
            ("a", _session("claude", "/w/lux")),
            ("b", _session("claude", "/x/lux")),
        )

        assert _labels_under(_clients_menu(menus)) == ["lux", "lux (2)"]
        assert [_labels_under(_submenu(menus, n)) for n in ("lux", "lux (2)")] == [
            ["claude"],
            ["claude"],
        ]

    def test_a_clients_own_command_is_not_the_details_command(self) -> None:
        menus = _menus(("lux", _session("claude", "/w/lux", _alerts())))

        alerts = _submenu(menus, "lux").items[0]
        assert isinstance(alerts, MenuAction)
        assert not CallbackInvocation.from_menu_id(alerts.id).is_details


class TestWhatContributesNothing:
    """Only a live, named client that registered something reaches the menu."""

    def test_an_unidentified_client_contributes_no_submenu(self) -> None:
        # Reachable by push and holding an entry, but it never said who it is.
        bare = ClientSession(0.0).attached(_SilentLeg()).with_callback(_alerts())

        assert _menus(("bare", bare)) == []

    def test_a_non_agent_client_with_no_callbacks_contributes_nothing(self) -> None:
        # A cli is not the display's agent, so with no command it earns no submenu.
        session = _session("lux-cli", "/w/lux", kind="cli")

        assert _menus(("lux", session)) == []

    def test_a_non_agent_client_with_no_entry_is_still_named(self) -> None:
        """Naming is presence; membership is registration. They are not the same.

        A non-agent client that holds no command has no submenu, but it is on the
        roster, so the moment it registers one it appears under the name it had.
        """
        roster = ClientRoster()
        cli = _session("lux-cli", "/w/lux", kind="cli")

        menus = _menus(("lux", cli), roster=roster)

        assert menus == []
        assert roster.held() == {ConnectionId("lux"): "lux"}

    def test_an_unidentified_client_takes_no_name(self) -> None:
        """Nothing anonymous is on the roster."""
        roster = ClientRoster()
        bare = ClientSession(0.0).attached(_SilentLeg()).with_callback(_alerts())

        _menus(("bare", bare), roster=roster)

        assert roster.held() == {}


class TestTheAgentSession:
    """The mcp-session that drives the display earns a place with only its own entry.

    DES-098: the agent registers no menu callback of its own, yet the user must
    be able to reach it — so it is grouped under Clients like any client, with an
    entry named for itself, even before it registers anything.
    """

    def test_an_identified_agent_with_no_callbacks_shows_only_its_entry(self) -> None:
        # A bare mcp-session, no command registered — the acting agent's shape.
        menus = _menus(("mcp", _session("claude", "/w/lux")))

        assert _labels_under(_clients_menu(menus)) == ["lux"]
        (only,) = _submenu(menus, "lux").items  # exactly one entry, no separator
        assert isinstance(only, MenuAction)
        assert only.label == "claude"

    def test_an_unidentified_session_does_not_appear(self) -> None:
        # No identity means no kind to earn presence on — nothing is shown.
        bare = ClientSession(0.0).attached(_SilentLeg())

        assert _menus(("bare", bare)) == []


def _applet_identity(pid: int, program: str, *, repo: str = "/w/lux") -> ClientIdentity:
    return ClientIdentity(
        kind="applet", name=format_name("lux", pid, program), repo=repo
    )


def _applet_session(
    pid: int, program: str, *callbacks: SessionCallback, repo: str = "/w/lux"
) -> ClientSession:
    session = (
        ClientSession(0.0)
        .with_identity(_applet_identity(pid, program, repo=repo))
        .attached(_SilentLeg())
    )
    for callback in callbacks:
        session = session.with_callback(callback)
    return session


class TestAppletGrouping:
    """DES-067: two applets in one session render as one submenu.

    The user reads them as one entity; the composed menu says so, with each
    applet's callbacks under the shared label.
    """

    def test_two_applets_in_one_session_share_one_submenu(self) -> None:
        pid = 12345
        alerts = SessionCallback(id="alerts", label="Alerts")
        vox = SessionCallback(id="music", label="Music")

        menus = _menus(
            ("alerts", _applet_session(pid, "lux-alerts", alerts)),
            ("vox", _applet_session(pid, "vox-panel", vox)),
        )

        # One submenu, both applets' callbacks together.
        assert _labels_under(_clients_menu(menus)) == ["lux"]
        assert _labels_under(_submenu(menus, "lux")) == ["Alerts", "Music"]

    def test_two_applets_in_one_session_route_clicks_to_their_own_connection(
        self,
    ) -> None:
        """A leaf carries the connection of the applet that registered it."""
        pid = 12345
        alerts_conn, vox_conn = ConnectionId("alerts"), ConnectionId("vox")

        menus = _menus(
            (
                "alerts",
                _applet_session(
                    pid, "lux-alerts", SessionCallback(id="alerts", label="Alerts")
                ),
            ),
            (
                "vox",
                _applet_session(
                    pid, "vox-panel", SessionCallback(id="music", label="Music")
                ),
            ),
        )

        items = _submenu(menus, "lux").items
        by_label = {item.label: item for item in items if isinstance(item, MenuAction)}
        assert (
            by_label["Alerts"].id == CallbackInvocation(alerts_conn, "alerts").menu_id
        )
        assert by_label["Music"].id == CallbackInvocation(vox_conn, "music").menu_id

    def test_two_sessions_in_one_checkout_are_one_submenu(self) -> None:
        alerts = SessionCallback(id="b", label="B")

        menus = _menus(
            ("a", _applet_session(0xAAAA, "lux-alerts", alerts)),
            ("b", _applet_session(0xBBBB, "lux-alerts", alerts)),
        )

        assert _labels_under(_clients_menu(menus)) == ["lux"]
        assert _labels_under(_submenu(menus, "lux")) == ["B", "B (2)"]


class TestTheReplica:
    """What the replicator sends is the composed menu, as wire."""

    def test_replica_nests_a_client_under_clients(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        registry = factory.clients
        conn = ConnectionId("lux")
        leg = _SilentLeg()
        identity = ClientIdentity(
            kind="applet", name="lux · lux · #4b97 · lux-alerts", repo="/w/lux"
        )
        factory.lifecycle.attach(conn, identity, leg, UNOBSERVED)
        factory.lifecycle.register_callback(
            conn, SessionCallback(id="alerts", label="Alerts"), UNOBSERVED
        )

        wire = CallbackMenuReplica(registry).callback_menu_wire()

        assert wire == [
            {
                "label": "Projects",
                "items": [
                    {
                        "label": "lux",
                        "host": LocalHost.name(),
                        "project": f"checkout\x1f{LocalHost.name()}\x1f/w/lux",
                        "base": "lux",
                        "items": [
                            {
                                "label": "Alerts",
                                "id": CallbackInvocation(conn, "alerts").menu_id,
                            },
                        ],
                    }
                ],
            }
        ]

    def test_the_replica_and_the_hub_read_name_a_client_the_same(self) -> None:
        """One roster: what the display shows and what list_menus reports agree."""

        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        registry = factory.clients
        alerts = SessionCallback(id="alerts", label="Alerts")
        for name in ("first", "second"):
            conn, leg = ConnectionId(name), _SilentLeg()
            factory.lifecycle.attach(
                conn,
                ClientIdentity(kind="mcp-session", name=name, repo=f"/{name}/lux"),
                leg,
                UNOBSERVED,
            )
            factory.lifecycle.register_callback(conn, alerts, UNOBSERVED)

        wire = CallbackMenuReplica(registry).callback_menu_wire()
        read = CallbackMenu().read(registry.named_sessions())

        clients = wire[0]["items"]
        assert isinstance(clients, list)
        assert [client["label"] for client in clients] == ["lux", "lux (2)"]
        assert _labels_under(read[0]) == ["lux", "lux (2)"]

    def test_the_bar_stops_naming_a_lone_client_after_a_ghost_when_it_goes(
        self,
    ) -> None:
        """The live defect, end to end: what the display is sent after a restart.

        The outgoing session's applet still holds ``lux`` while owning no menu
        entry, so as a session name the newcomer is ``lux (2)``. Its submenu is
        titled over the projects on the bar, so it reads ``lux`` before and after
        the ghost is let go.
        """

        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        registry = factory.clients
        ghost, arriving = ConnectionId("outgoing"), ConnectionId("incoming")
        factory.lifecycle.identify(
            ghost,
            ClientIdentity(
                kind="applet", name="lux · lux · #4b97 · lux-alerts", repo="/old/lux"
            ),
            UNOBSERVED,
        )
        leg = _SilentLeg()
        factory.lifecycle.attach(
            arriving,
            ClientIdentity(
                kind="applet", name="lux · lux · #f00d · lux-alerts", repo="/w/lux"
            ),
            leg,
            UNOBSERVED,
        )
        factory.lifecycle.register_callback(
            arriving, SessionCallback(id="alerts", label="Alerts"), UNOBSERVED
        )
        replica = CallbackMenuReplica(registry)
        assert _labels_under(
            _clients_menu(CallbackMenu().read(registry.named_sessions()))
        ) == ["lux"]

        factory.lifecycle.depart(ghost)

        clients = replica.callback_menu_wire()[0]["items"]
        assert isinstance(clients, list)
        assert [client["label"] for client in clients] == ["lux"]

    def test_replica_is_empty_when_only_a_non_agent_holds_no_callback(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        registry = factory.clients
        # A cli is not the agent, so with no callback it earns no submenu.
        factory.lifecycle.identify(
            ConnectionId("cli"), ClientIdentity(kind="cli", name="lux-cli"), UNOBSERVED
        )

        assert CallbackMenuReplica(registry).callback_menu_wire() == []


class TestTheReplicasMenuRead:
    """The replica composes the same menu twice over: as menus and as wire."""

    def test_the_menus_and_the_wire_agree(self) -> None:
        factory = HubStoreFactory(GraceSetting(GracePeriod.default()))
        clients = factory.clients
        conn = ConnectionId("a")
        identity = ClientIdentity(kind="mcp-session", name="claude", repo="/w/lux")
        factory.lifecycle.identify(conn, identity, UNOBSERVED)
        replica = CallbackMenuReplica(clients)

        menus = replica.callback_menus()

        assert [menu.label for menu in menus] == ["Projects"]
        assert replica.callback_menu_wire() == [menu.to_wire() for menu in menus]
