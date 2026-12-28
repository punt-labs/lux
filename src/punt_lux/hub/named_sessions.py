"""NamedSessions — the live sessions and the menu name each one holds, read as one.

Who is live and what each is called are two halves of one answer, and this is the
value that keeps them together. The registry builds it inside its own critical
section, so both were true at one instant. Reading them separately can show a
client the other read has already retired, which is how a menu entry and a
details frame come to disagree about which client is ``lux (2)``.

Only identified sessions are named: an anonymous session contributes nothing to
the bar and takes no place in the numbering.

Sessions in one checkout (or applet siblings of one session) belong to one
submenu (DES-067, DES-103); :meth:`~NamedSessions.commanding_groups` yields them
together, each session still holding its own roster name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.project_key import ProjectKey
from punt_lux.hub.roster_name import RosterName
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.top_menu import TopMenu
from punt_lux.wire.stream.launcher_callback import LauncherCallback

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from punt_lux.hub.client_roster import RosterNames
    from punt_lux.hub.client_session import ClientSession
    from punt_lux.kernel.connection_id import ConnectionId
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.session_callback import SessionCallback

__all__ = ["NamedGroup", "NamedSession", "NamedSessions"]


@final
class NamedSession:
    """One live session and the name the menu calls the client that holds it."""

    _connection_id: ConnectionId
    _name: RosterName
    _session: ClientSession
    _folder: str
    _menu_identity: ClientIdentity | None
    _callbacks: tuple[SessionCallback, ...]
    __slots__ = (
        "_callbacks",
        "_connection_id",
        "_folder",
        "_menu_identity",
        "_name",
        "_session",
    )

    def __new__(
        cls,
        connection_id: ConnectionId,
        name: RosterName,
        session: ClientSession,
    ) -> Self:
        self = super().__new__(cls)
        self._connection_id = connection_id
        self._name = name
        self._session = session
        self._menu_identity = session.identity
        self._folder = ""
        self._callbacks = session.callbacks
        return self

    def menu_parts(self) -> Iterator[NamedSession]:
        """Split launcher placement without changing the connection that owns clicks."""
        identity = self._session.identity
        if identity is None or not identity.is_terminal_daemon or not self.callbacks:
            yield self
            return
        for (folder, project), callbacks in self._destinations().items():
            part = NamedSession(self._connection_id, self._name, self._session)
            if project:
                part._menu_identity = identity.model_copy(update={"repo": project})
            part._folder = folder if folder != self.project else ""
            part._callbacks = tuple(callbacks)
            yield part

    def _destinations(self) -> dict[tuple[str, str], list[SessionCallback]]:
        parts: dict[tuple[str, str], list[SessionCallback]] = {}
        for callback in self.callbacks:
            location = (self.project, "")
            if LauncherCallback.is_named(callback.id):
                location = (callback.folder or self.project, callback.project)
            parts.setdefault(location, []).append(callback)
        return parts

    @property
    def connection_id(self) -> ConnectionId:
        """The connection this session holds, which a click round-trips back to."""
        return self._connection_id

    @property
    def name(self) -> str:
        """What the menu calls this client."""
        return self._name.label

    @property
    def scope_label(self) -> str | None:
        """The name a window of this client's carries, or ``None`` if anonymous.

        An anonymous session is listed under a fallback name but declared none, so
        it has no scope to show: its windows keep their plain titles (DES-100).
        """
        # None = the session declared no identity, hence no scope to label.
        return None if self._session.identity is None else self._name.label

    @property
    def host(self) -> str:
        """The machine this client runs on, loopback resolved to this machine's name.

        An anonymous session declared none, so it is read as this machine.
        """
        identity = self._session.identity
        return (
            LocalHost.name() if identity is None else LocalHost.canonical(identity.host)
        )

    @property
    def project(self) -> str:
        """What this client is called before any number tells it from another.

        A checkout names its project. A client with none is listed under the name
        it declares for Services, else the roster's base name for its session,
        without the number the roster added across machines: every applet of that
        session shares it, it does not change when one of them leaves, and the
        per-machine numbering is left to number it.
        """
        identity = self._menu_identity
        if identity is None:
            return self._name.base
        if identity.checkout is None:
            return self._folder or identity.listed_as(self._name.base)
        return identity.project_name

    @property
    def project_key(self) -> ProjectKey:
        """The submenu this client's commands go under, apart from its name."""
        identity = self._menu_identity
        if identity is None:
            return ProjectKey(("anonymous", str(self._connection_id)))
        if self._folder:
            return ProjectKey(
                ("session", "folder", str(self._connection_id), self._folder)
            )
        return ProjectKey.of(self._connection_id, identity)

    @property
    def top_menu(self) -> TopMenu:
        """The top-level menu this client is listed under.

        An anonymous session declared no repository, so it is read as a service.
        """
        identity = self._menu_identity
        return TopMenu.SERVICES if identity is None else TopMenu.of(identity)

    @property
    def program(self) -> str:
        """What this one connection is called beneath its submenu, not its group."""
        identity = self._session.identity
        return self._name.label if identity is None else identity.program

    @property
    def callbacks(self) -> tuple[SessionCallback, ...]:
        """The commands this client registered, in registration order."""
        return self._callbacks

    @property
    def session(self) -> ClientSession:
        """The session as it stood at this read — what the Details facts come from."""
        return self._session


@final
class NamedSessions:
    """The sessions live at one instant, and the name each identified one holds."""

    _sessions: Mapping[ConnectionId, ClientSession]
    _names: Mapping[ConnectionId, RosterName]
    __slots__ = ("_names", "_sessions")

    def __new__(
        cls,
        sessions: Mapping[ConnectionId, ClientSession],
        names: Mapping[ConnectionId, RosterName],
    ) -> Self:
        self = super().__new__(cls)
        self._sessions = sessions
        self._names = names
        return self

    @classmethod
    def over(
        cls, sessions: Mapping[ConnectionId, ClientSession], roster: RosterNames
    ) -> Self:
        """Name every identified session in *sessions* and hold the two together.

        The caller holds the registry's lock, so *sessions* is the store itself
        rather than a copy of it that some other reader has already moved past.
        """
        identities = {
            cid: s.identity for cid, s in sessions.items() if s.identity is not None
        }
        names = RosterName.paired(
            roster.names_for(identities), roster.bases_for(identities)
        )
        return cls(dict(sessions), names)

    @property
    def sessions(self) -> Mapping[ConnectionId, ClientSession]:
        """The sessions that were live when this was read."""
        return self._sessions

    def name_of(self, connection_id: ConnectionId, fallback: str) -> str:
        """Return the connection's menu label, using the fallback if unnamed."""
        return self._names.get(connection_id, RosterName.unnumbered(fallback)).label

    def named(self, connection_id: ConnectionId, fallback: str) -> NamedSession | None:
        """Return the live session for *connection_id* with its name, or ``None``."""
        session = self._sessions.get(connection_id)
        if session is None:
            return None
        name = self._names.get(connection_id, RosterName.unnumbered(fallback))
        return NamedSession(connection_id, name, session)

    def commanding(self) -> Iterator[NamedSession]:
        """Yield each named client that earns a submenu, in connection order.

        A client earns one per :meth:`ClientSession.earns_menu_presence`. A
        non-agent with no command is named but contributes no submenu, keeping
        its number so a later registration does not renumber the bar.
        """
        for connection_id, name in self._names.items():
            session = self._sessions[connection_id]
            if session.earns_menu_presence():
                yield NamedSession(connection_id, name, session)

    def commanding_groups(self) -> Iterator[NamedGroup]:
        """Yield each project's members together, in the order they registered.

        Sessions sharing a :class:`ProjectKey` land in one group (DES-103): every
        session in one checkout on one host, so two sessions in ``~/work/lux``
        and the applets they spawn render as one submenu with the callbacks of
        all. A client with no repository is a group of its own, or of the
        applet siblings of its session (DES-067). Each member keeps its own
        roster name for frame titles.
        """
        groups: dict[ProjectKey, list[NamedSession]] = {}
        for named in self.commanding():
            for part in named.menu_parts():
                groups.setdefault(part.project_key, []).append(part)
        for members in groups.values():
            yield NamedGroup(tuple(members))


@final
class NamedGroup:
    """One submenu's members: everyone whose commands share one project key."""

    _members: tuple[NamedSession, ...]
    __slots__ = ("_members",)

    def __new__(cls, members: tuple[NamedSession, ...]) -> Self:
        self = super().__new__(cls)
        self._members = members
        return self

    @property
    def members(self) -> tuple[NamedSession, ...]:
        """Every named session in this submenu, in the order they registered."""
        return self._members

    @property
    def key(self) -> ProjectKey:
        """The project every member of this group shares."""
        return self._members[0].project_key

    @property
    def top_menu(self) -> TopMenu:
        """The top-level menu every member is listed under, as its first one is."""
        return self._members[0].top_menu

    @property
    def host(self) -> str:
        """The machine this submenu's first member runs on."""
        return self._members[0].host

    @property
    def project(self) -> str:
        """The submenu's name before any number, which its first member gives."""
        return self._members[0].project
