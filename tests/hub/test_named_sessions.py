"""NamedSessions — the live sessions and the menu name each one holds, read as one.

Built by the registry inside its lock, so what it carries was true at one instant:
the clients that were live, and what each of them is called.
"""

from __future__ import annotations

from typing import final

from punt_lux.hub.client_roster import ClientRoster
from punt_lux.hub.client_session import ClientSession
from punt_lux.hub.named_sessions import NamedSessions
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.applet_name_format import format_name
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.session_callback import SessionCallback


@final
class _SilentLeg:
    """A listen leg stand-in: a client must hold one to hold a command."""

    def wake(self) -> None:
        """No delivery here — these tests are about what a read carries."""


def _notes() -> SessionCallback:
    return SessionCallback(id="notes", label="Notes")


def _session(repo: str | None = "/Users/someone/lux", *commands: SessionCallback):
    """An identified session holding a leg and the commands it registered."""
    session = (
        ClientSession(0.0)
        .with_identity(ClientIdentity(kind="mcp-session", name="claude", repo=repo))
        .attached(_SilentLeg())
    )
    for command in commands:
        session = session.with_callback(command)
    return session


def _over(*sessions: tuple[str, ClientSession]) -> NamedSessions:
    """Name the given connections, in the order they connected."""
    live = {ConnectionId(name): session for name, session in sessions}
    return NamedSessions.over(live, ClientRoster())


def test_only_named_terminal_programs_can_override_their_service_folder() -> None:
    launch = SessionCallback(id="launcher:Git", label="Git", folder="Tools")
    shell = SessionCallback(id="terminal", label="New terminal", folder="Tools")
    plain = SessionCallback(id="launcher:Top", label="Top", folder="Terminals")
    daemon = (
        ClientSession(0.0)
        .with_identity(ClientIdentity.terminal_daemon(lease_ttl=30))
        .attached(_SilentLeg())
        .with_callback(shell)
        .with_callback(launch)
        .with_callback(plain)
    )
    named = _over(("daemon", daemon), ("project", _session("/tmp/lux", launch)))
    groups = {
        group.project: group.members[0].callbacks for group in named.commanding_groups()
    }
    assert groups == {"Terminals": (shell, plain), "Tools": (launch,), "lux": (launch,)}


def test_project_program_joins_existing_checkout_without_changing_owner() -> None:
    command = SessionCallback(id="launcher:key", label="Git", project="/work/lux")
    daemon = (
        ClientSession(0.0)
        .with_identity(ClientIdentity.terminal_daemon(lease_ttl=30))
        .attached(_SilentLeg())
        .with_callback(command)
    )
    named = _over(("daemon", daemon), ("agent", _session("/work/lux", _notes())))
    (group,) = named.commanding_groups()
    assert group.project == "lux"
    assert group.top_menu.value == "Projects"
    assert [member.connection_id for member in group.members] == ["daemon", "agent"]
    assert group.members[0].session is daemon
    assert group.members[0].callbacks == (command,)


def test_anonymous_and_idle_terminal_sessions_keep_their_original_menu_entry() -> None:
    idle = ClientSession(0.0).with_identity(
        ClientIdentity.terminal_daemon(lease_ttl=30)
    )
    named = _over(("bare", ClientSession(0.0)), ("idle", idle))
    for key in ("bare", "idle"):
        member = named.named(ConnectionId(key), "client")
        assert member is not None
        assert tuple(member.menu_parts()) == (member,)


class TestNaming:
    """Which sessions are named, and what they are called."""

    def test_an_identified_session_is_named_for_its_repository(self) -> None:
        named = _over(("a", _session()))

        assert named.name_of(ConnectionId("a"), "client") == "lux"

    def test_an_anonymous_session_takes_no_name(self) -> None:
        named = NamedSessions.over(
            {ConnectionId("bare"): ClientSession(0.0)}, ClientRoster()
        )

        assert named.name_of(ConnectionId("bare"), "client") == "client"

    def test_a_connection_that_is_not_in_the_read_falls_back(self) -> None:
        """A click can outlive the client whose entry it came from."""
        named = _over(("a", _session()))

        assert named.name_of(ConnectionId("gone"), "client") == "client"

    def test_two_checkouts_of_one_directory_name_are_numbered(self) -> None:
        named = _over(("first", _session("/a/lux")), ("second", _session("/b/lux")))

        assert named.name_of(ConnectionId("first"), "client") == "lux"
        assert named.name_of(ConnectionId("second"), "client") == "lux (2)"


class TestWhatIsCarried:
    """The sessions half of the read."""

    def test_the_sessions_are_the_ones_the_read_was_built_over(self) -> None:
        session = _session()

        named = _over(("a", session))

        assert dict(named.sessions) == {ConnectionId("a"): session}

    def test_a_later_write_to_the_store_does_not_reach_a_finished_read(self) -> None:
        """The read is a copy, so what it reports stays what was true."""
        store = {ConnectionId("a"): _session()}
        named = NamedSessions.over(store, ClientRoster())

        store[ConnectionId("b")] = _session()

        assert list(named.sessions) == [ConnectionId("a")]


class TestCommandingClients:
    """The clients a menu is composed from: named, and holding a command."""

    def test_a_named_client_with_commands_is_yielded(self) -> None:
        named = _over(("a", _session("/Users/someone/lux", _notes())))

        clients = list(named.commanding())

        assert [client.connection_id for client in clients] == [ConnectionId("a")]
        assert [client.name for client in clients] == ["lux"]
        assert [client.callbacks for client in clients] == [(_notes(),)]

    def test_a_named_non_agent_with_no_command_is_left_out(self) -> None:
        # A cli is not the display's agent, so with no command it earns nothing;
        # an agent (mcp-session) would earn a Details-only submenu (DES-098).
        cli = (
            ClientSession(0.0)
            .with_identity(ClientIdentity(kind="cli", name="lux-cli"))
            .attached(_SilentLeg())
        )

        named = _over(("a", cli))

        assert list(named.commanding()) == []

    def test_an_anonymous_client_with_a_command_is_left_out(self) -> None:
        """Nothing anonymous reaches the bar, however much it registered."""
        anonymous = ClientSession(0.0).attached(_SilentLeg()).with_callback(_notes())

        named = NamedSessions.over({ConnectionId("bare"): anonymous}, ClientRoster())

        assert list(named.commanding()) == []

    def test_clients_come_in_connection_order(self) -> None:
        """The order that decides who is the plain ``lux`` decides this too."""
        named = _over(
            ("early", _session("/a/lux", _notes())),
            ("late", _session("/b/lux", _notes())),
        )

        assert [client.name for client in named.commanding()] == ["lux", "lux (2)"]


def _applet_session(
    pid: int,
    program: str,
    *commands: SessionCallback,
    repo: str | None = "/Users/someone/lux",
) -> ClientSession:
    identity = ClientIdentity(
        kind="applet",
        name=format_name("lux", pid, program),
        repo=repo,
    )
    session = ClientSession(0.0).with_identity(identity).attached(_SilentLeg())
    for command in commands:
        session = session.with_callback(command)
    return session


class TestCommandingGroups:
    """The submenus a menu is composed from — one per project."""

    def test_a_non_applet_is_a_one_member_group(self) -> None:
        named = _over(("a", _session("/Users/someone/lux", _notes())))

        groups = list(named.commanding_groups())

        assert [group.project for group in groups] == ["lux"]
        assert [len(group.members) for group in groups] == [1]

    def test_two_applets_in_one_session_are_one_group(self) -> None:
        """DES-067: same (repo, session_pid) yields a two-member group."""
        pid = 12345
        notes = SessionCallback(id="notes", label="Notes")
        music = SessionCallback(id="music", label="Music")

        named = _over(
            ("b", _applet_session(pid, "lux-notes", notes)),
            ("v", _applet_session(pid, "vox-panel", music)),
        )

        groups = list(named.commanding_groups())

        assert [group.project for group in groups] == ["lux"]
        assert len(groups[0].members) == 2
        member_labels = {
            callback.label
            for member in groups[0].members
            for callback in member.callbacks
        }
        assert member_labels == {"Notes", "Music"}

    def test_two_applets_in_different_sessions_of_one_checkout_are_one_group(
        self,
    ) -> None:
        notes = SessionCallback(id="notes", label="Notes")

        named = _over(
            ("a", _applet_session(0xAAAA, "lux-notes", notes)),
            ("b", _applet_session(0xBBBB, "lux-notes", notes)),
        )

        (group,) = named.commanding_groups()

        assert (group.project, len(group.members)) == ("lux", 2)

    def test_two_applets_in_different_checkouts_are_two_groups(self) -> None:
        """DES-064's collision-numbering still fires between different checkouts."""
        notes = SessionCallback(id="notes", label="Notes")

        named = _over(
            ("a", _applet_session(0xAAAA, "lux-notes", notes, repo="/a/lux")),
            ("b", _applet_session(0xBBBB, "lux-notes", notes, repo="/b/lux")),
        )

        groups = list(named.commanding_groups())

        assert [group.project for group in groups] == ["lux", "lux"]
        assert [group.members[0].name for group in groups] == ["lux", "lux (2)"]

    def test_the_senior_member_of_a_group_is_first(self) -> None:
        """The first-registered applet is the senior, whom Details points at."""
        pid = 12345
        notes = SessionCallback(id="notes", label="Notes")

        named = _over(
            ("first", _applet_session(pid, "lux-notes", notes)),
            ("second", _applet_session(pid, "vox-panel", notes)),
        )

        groups = list(named.commanding_groups())

        assert groups[0].members[0].connection_id == ConnectionId("first")


class TestFindingOneConnection:
    """One live connection with its name, or nothing when it is not live."""

    def test_a_live_identified_session_comes_back_with_its_name(self) -> None:
        named = _over(("a", _session()))

        found = named.named(ConnectionId("a"), "client")

        assert found is not None
        assert found.connection_id == ConnectionId("a")
        assert found.name == "lux"

    def test_an_anonymous_live_session_takes_the_fallback_name(self) -> None:
        named = NamedSessions.over(
            {ConnectionId("bare"): ClientSession(0.0)}, ClientRoster()
        )

        found = named.named(ConnectionId("bare"), "client")

        assert found is not None
        assert found.name == "client"

    def test_a_connection_that_is_not_live_is_nobody(self) -> None:
        named = _over(("a", _session()))

        assert named.named(ConnectionId("ghost"), "client") is None


class TestScopeLabel:
    """The name a client's windows carry: its roster name, never a fallback."""

    def test_an_identified_session_labels_its_windows_with_its_name(self) -> None:
        named = _over(("first", _session("/a/lux")), ("second", _session("/b/lux")))

        found = named.named(ConnectionId("second"), "client")

        assert found is not None
        assert found.scope_label == "lux (2)"

    def test_an_anonymous_session_has_no_label_despite_its_fallback_name(self) -> None:
        named = NamedSessions.over(
            {ConnectionId("bare"): ClientSession(0.0)}, ClientRoster()
        )

        found = named.named(ConnectionId("bare"), "client")

        assert found is not None
        assert found.name == "client"
        assert found.scope_label is None


class TestHeadlessGroupName:
    """A group with no repository keeps the name its session holds in the roster."""

    def test_the_first_applet_leaving_does_not_rename_the_group(self) -> None:
        notes = SessionCallback(id="notes", label="Notes")
        music = SessionCallback(id="music", label="Music")
        pid = 0xAAAA
        roster = ClientRoster()
        live = {
            ConnectionId("b"): _applet_session(pid, "lux-notes", notes, repo=None),
            ConnectionId("v"): _applet_session(pid, "vox-panel", music, repo=None),
        }
        (before,) = NamedSessions.over(live, roster).commanding_groups()

        del live[ConnectionId("b")]
        (after,) = NamedSessions.over(live, roster).commanding_groups()

        assert after.project == before.project
