"""The identity a Hub client declares — what a connection attributes its UI to.

A client of Lux carries a *connection*, not an identity, until it declares one.
:class:`ClientIdentity` is that declaration: what kind of client it is, the name
the Hub shows for it, the repository it works in, and — for an agent — its
persona handle. A daemon may also declare the friendly name Services lists it
under. Under the same-user-localhost trust model the Hub records the
declaration and verifies nothing; identity here is for attribution, not access
control.

The identity is metadata bound to a connection, never a replacement for it. The
wire ``ConnectionId`` stays the key that scopes a session's subscriptions, inbox,
and cleanup; :class:`~punt_lux.hub.client_session.ClientSession` pairs that
connection's connect time with the identity it later declares.
"""

from __future__ import annotations

from pathlib import PurePath
from typing import TYPE_CHECKING, Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from punt_lux.kernel.connection_identity import ConnectionSeed
from punt_lux.kernel.local_host import LocalHost
from punt_lux.wire.model.applet_name_format import APPLET_NAME_RE

if TYPE_CHECKING:
    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["ClientIdentity", "ClientKind"]

# The four kinds of client that reach the Hub. ``mcp-session`` is a Claude Code
# agent's live MCP connection, ``cli`` a ``lux`` command invocation, ``applet`` a
# session-bound program that owns menu entries and services their clicks, and
# ``app`` luxd itself declaring the built-in capabilities it owns.
ClientKind = Literal["mcp-session", "cli", "applet", "app"]

# What the terminal daemon calls itself on the wire.
_TERMINAL_DAEMON_NAME = "luxd-pty"
# What the terminal daemon asks Services to list it as.
_TERMINAL_DAEMON_FRIENDLY = "Terminals"

# A real, displayable label: whitespace is stripped and the result must be
# non-empty, so a blank or whitespace-only name is rejected declaratively rather
# than by a hand-written validator.
_Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# A machine name: a displayable label no longer than a DNS name (253 characters).
# The characters are checked separately (``_validate_host``), because a header
# decodes percent-escapes into whatever the sender spelled.
_HOST_MAX_LENGTH = 253
_Host = Annotated[
    str,
    StringConstraints(min_length=1, max_length=_HOST_MAX_LENGTH),
]

# The bounds a declared lease TTL must fall within, in seconds. The floor keeps a
# session alive across its own contact round-trip — a lease shorter than a few
# seconds could sweep a client between two of its own beats — and the cap keeps a
# declared lease from defeating the sweep: a client claiming hours is
# indistinguishable from a leak, and an hour covers any real polling cadence (a
# cron client's twenty minutes sits well inside it). luxd's own built-ins declare
# no TTL and fall to the permanent ``app`` default, so the cap never binds them.
_LEASE_TTL_FLOOR_SECONDS = 5.0
_LEASE_TTL_CAP_SECONDS = 3600.0

# A cadence a session originator declared. One outside the bounds is rejected
# rather than clamped, so a caller learns its declaration was unusable instead of
# getting a length it did not ask for — stated declaratively, like ``_Label``, so
# the bound it violated names itself in the error.
_LeaseTtl = Annotated[
    float, Field(ge=_LEASE_TTL_FLOOR_SECONDS, le=_LEASE_TTL_CAP_SECONDS)
]


class ClientIdentity(BaseModel):
    """Declare the client identity the Hub uses to attribute UI ownership.

    ``kind`` is the discriminator; ``name`` is the human-readable label
    introspection prints; ``host`` is the machine the client runs on, which may
    differ from the Hub's (DES-103). ``repo`` and ``agent`` are genuine absences, not
    give-ups: a headless CLI and the app own no repository, and only an agent
    carries a persona handle. Each is validated when present and left ``None``
    when the caller legitimately has neither.

    ``lease_ttl`` lets a session originator set how long it may idle between
    contacts — a cron client declares its cadence's length, a live daemon a short
    one so its menu entries leave when it dies. Absent is the documented default:
    the session falls to its kind's length, which is how luxd's built-ins stay
    permanent without declaring anything.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ClientKind
    name: _Label  # a real, stripped, non-empty attribution label
    # The machine the client runs on, always known: a client that does not name
    # its host runs on this one. The Hub keys provider registrations by it.
    host: _Host = Field(default_factory=LocalHost.name)
    repo: str | None = None  # absent for a headless CLI and the app; genuine
    # A non-blank handle when present; absent unless the caller is an agent.
    agent: str | None = Field(default=None, min_length=1)
    # Absent is not a give-up: it is the documented "use my kind's default" state,
    # which keeps luxd's built-ins permanent. A present value is bounded.
    lease_ttl: _LeaseTtl | None = None
    # The name the daemon asks to be listed under in Services. Absence is the
    # documented contract: a daemon that declares none is listed under its own name.
    friendly: _Label | None = None

    @field_validator("repo")
    @classmethod
    def _validate_repo(cls, value: str | None) -> str | None:
        """Accept an absent repo or an absolute path; reject a relative or blank one.

        A repository owner is an absolute path by definition, so a relative or
        blank string — ``PurePath("").is_absolute()`` is false — is
        a malformed declaration, not a headless client.
        """
        if value is not None and not PurePath(value).is_absolute():
            msg = f"repo must be an absolute path when present; got {value!r}"
            raise ValueError(msg)
        return value

    @field_validator("host", mode="before")
    @classmethod
    def _trim_host(cls, value: object) -> object:
        """Trim spaces and tabs around a host, but never a newline.

        Only padding is trimmed: a newline at the edge of a decoded header is a
        control character the next check must see, not whitespace to drop.
        """
        return value.strip(" \t") if isinstance(value, str) else value

    @field_validator("host")
    @classmethod
    def _validate_host(cls, value: str) -> str:
        """Reject a host with a control character or an undecodable byte.

        A header percent-decodes ``%0A`` into a newline, which would reach logs and
        the menu label; ``%FF`` decodes to U+FFFD, a printable stand-in for bytes
        that were never text; NUL also breaks the connection-id seed's field join.
        """
        if not value.isprintable() or "\ufffd" in value:
            msg = (
                "host must be printable text with no control characters or "
                f"undecodable bytes; got {value!r}"
            )
            raise ValueError(msg)
        return value

    @field_validator("name", "repo", "agent", "friendly")
    @classmethod
    def _reject_nul(cls, value: str | None) -> str | None:
        """Reject a NUL in any field, wherever the declaration came from.

        :class:`~punt_lux.kernel.connection_identity.ConnectionSeed` joins these fields
        on a NUL to derive a connection id; a field carrying one breaks that
        join's distinctness guarantee, so every source is caught here.
        """
        if value is not None and "\x00" in value:
            msg = (
                "identity fields must not contain NUL (breaks the "
                "ConnectionSeed concatenation invariant)"
            )
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _validate_applet_shape(self) -> Self:
        """Require an applet name in the four-part form used to group menus.

        The menu-grouping composer reads the session pid off an applet's
        ``name`` to fold sibling applets into one submenu (DES-067). A name
        that cannot yield a pid is rejected at construction rather than
        silently degrading to per-connection grouping. Applets are
        legitimately headless (``repo=None``), so the repo alone is not enough.
        """
        if self.kind == "applet" and APPLET_NAME_RE.match(self.name) is None:
            msg = (
                "an applet name must match "
                "'lux · <repo> · #<pid> · <program>'; got "
                f"{self.name!r}"
            )
            raise ValueError(msg)
        return self

    @property
    def connection_id(self) -> ConnectionId:
        """This identity's stable connection id (DES-086), derived deterministically."""
        return ConnectionSeed(self.model_dump()).connection_id

    @classmethod
    def terminal_daemon(cls, lease_ttl: float, socket: str = "") -> Self:
        """Return the identity ``luxd-pty`` declares to the Hub.

        Each service is its own Hub client, so one never takes another's windows
        for its own. ``socket`` names where a service listens apart from the
        default; blank is the default one, whose connection id must not change.
        """
        return cls(
            kind="app",
            name=f"{_TERMINAL_DAEMON_NAME} {socket}".rstrip(),
            lease_ttl=lease_ttl,
            friendly=_TERMINAL_DAEMON_FRIENDLY,
        )

    @property
    def is_terminal_daemon(self) -> bool:
        """Whether this is the terminal service's declared menu identity."""
        return (
            self.kind == "app"
            and self.name.partition(" ")[0] == _TERMINAL_DAEMON_NAME
            and self.checkout is None
        )

    def listed_as(self, fallback: str) -> str:
        """Return the name Services lists this client under.

        That is its friendly name, else *fallback*. A daemon states its own friendly
        name; Lux holds no table of other tools' names, so one that declares none is
        listed under the name its caller holds for it, which is the name it connects
        as.
        """
        return self.friendly or fallback

    @property
    def is_agent(self) -> bool:
        """True for the Claude Code MCP session that drives the display (DES-098)."""
        return self.kind == "mcp-session"

    @property
    def program(self) -> str:
        """What this connection is called beneath its submenu: its program."""
        if self.kind == "applet":
            # The applet validator already requires the four-part name.
            return APPLET_NAME_RE.sub(r"\g<program>", self.name)
        return self.listed_as(self.name)

    @property
    def menu_label(self) -> str:
        """The name a human calls this client where a menu or a frame names it.

        A repo-declared client is named by its repository's directory; a
        headless one by what :meth:`listed_as` answers, so a daemon has one
        name in Services and in its frame names.
        """
        return self._repo_name or self.listed_as(self.name)

    @property
    def checkout(self) -> str | None:
        """The declared repository path, or ``None`` when it names no directory.

        What the Projects menu groups by (DES-103): the full path, not its last
        directory, so two checkouts that share a directory name stay apart. A root
        path (``/``, ``//``, ``/.``) is the checkout ``/``, so sessions there group
        like any other; its label still falls back as ``menu_label`` does with no
        repository.
        """
        # None = headless client: it declared no repository.
        if self.repo is None:
            return None
        # A path with no final component at all (not merely a blank one) is the root.
        return self.repo if PurePath(self.repo).name else "/"

    @property
    def project_name(self) -> str:
        """What the Projects menu calls this client's project, before any number.

        The checkout's directory; ``/`` for a root checkout, so it does not change
        with whichever client declared it; the client's own name with no repository.
        """
        return self._repo_name or self.checkout or self.name

    @property
    def _repo_name(self) -> str:
        """The directory the declared repository ends in, blank when it ends in none.

        A path can be absolute and still name no directory — ``/``, and the
        ``/.`` and ``//`` that resolve to it. Such a repository contributes no
        name, as an absent one does not, so both fall back to the declared
        ``name``: stripped and non-empty on every accepted identity, which is
        what makes the label total. A root cwd is labelled, never refused.
        """
        return PurePath(self.repo).name.strip() if self.repo is not None else ""
