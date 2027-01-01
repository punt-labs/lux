"""A session's menu callback, and the invocation a click on it fires.

:class:`SessionCallback` is a session's callback registration: an id it chose
plus a label. A click fires a :class:`CallbackInvocation` naming the owning
session and the callback, because the display can't infer which session a
leaf id belongs to. Both the leaf-id rendering and
its parse live on ``CallbackInvocation`` so the encoding has one home.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Self, final

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.id_separator import ID_SEPARATOR, NONBLANK_FRAME_ID
from punt_lux.wire.stream.launcher_callback import LauncherCallback
from punt_lux.wire.stream.menu_name import MenuName

__all__ = ["CallbackInvocation", "MenuLeaf", "MenuLeafKind", "SessionCallback"]

# The callback id luxd's own Details command carries. It opens with the
# separator, which ``SessionCallback`` refuses, so no client can register a
# callback that collides with the Hub's own — and the leaf still round-trips
# through the one leaf-id encoding, because the split takes the tag and
# connection off the front and this id is the remainder.
_DETAILS_CALLBACK_ID = f"{ID_SEPARATOR}details"

# A clicked menu leaf is one of two KINDS, and dispatch must route by the kind,
# not by guessing from whether a callback exists: an applet callback (held listen
# leg) versus an agent ``menu_set`` item (inbox notification). The two share one
# ``owner<US>local_id`` body, so a session owning both under the same local id
# (e.g. a callback "run" and a menu item "run") would be indistinguishable
# without this tag.
type MenuLeafKind = Literal["callback", "menu"]

# The wire tag each kind carries at the front of its leaf id. Kept short and
# separator-free so the tag splits cleanly off the front.
_KIND_TAG: dict[MenuLeafKind, str] = {"callback": "cb", "menu": "mi"}
_TAG_KIND: dict[str, MenuLeafKind] = {tag: kind for kind, tag in _KIND_TAG.items()}


@final
@dataclass(frozen=True, slots=True)
class MenuLeaf:
    """The kind-tagged wire id every clicked menu leaf round-trips through.

    A leaf id names its kind first, then the owning connection and the owner's
    own local id: ``<tag><US><connection><US><local_id>``. The tag is what makes
    an applet-callback leaf and an agent ``menu_set`` item leaf unambiguous even
    when a session owns both under the same local id, so dispatch routes by the
    parsed :attr:`kind` rather than by inferring it from callback existence.
    """

    kind: MenuLeafKind
    connection_id: ConnectionId
    local_id: str

    @property
    def wire_id(self) -> str:
        """Render the kind-tagged wire id a rendered leaf carries."""
        tag = _KIND_TAG[self.kind]
        return f"{tag}{ID_SEPARATOR}{self.connection_id}{ID_SEPARATOR}{self.local_id}"

    @classmethod
    def parse(cls, wire_id: str) -> Self:
        """Parse a clicked leaf id into its kind, session, and local id, or reject.

        Splits the tag and connection off the front; the local id keeps any
        remaining separators (the Hub's own Details id opens with one). An unknown
        tag, or a missing segment, never named a real stamped leaf.
        """
        tag, _, rest = wire_id.partition(ID_SEPARATOR)
        connection, _, local_id = rest.partition(ID_SEPARATOR)
        kind = _TAG_KIND.get(tag)
        if kind is None or not connection or not local_id:
            msg = f"not a menu leaf id: {wire_id!r}"
            raise ValueError(msg)
        return cls(kind, ConnectionId(connection), local_id)

    @classmethod
    def callback_id(cls, wire_id: str) -> str:
        """Return the id a session registered the callback ``wire_id`` names under.

        Whichever connection owns it. Any other id comes back whole: an agent
        menu item's leaf id, which is another kind even when its local id is the
        same, and an id that names no leaf. A whole leaf id carries the
        separator, which no registered callback id may, so it equals none.
        """
        tag, _, rest = wire_id.partition(ID_SEPARATOR)
        connection, _, local_id = rest.partition(ID_SEPARATOR)
        is_callback = _TAG_KIND.get(tag) == "callback" and bool(connection)
        return local_id if is_callback and local_id else wire_id


class SessionCallback(BaseModel):
    """A named action a session registers so a click fires back to that session."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(min_length=1)  # an id-less callback is not a real state
    label: str = Field(min_length=1)  # a label-less callback is not a real state
    # absent = no owned frame; present must be non-blank and separator-free,
    # same as ConnectionScopedId.compose.
    frame_id: str | None = Field(default=None, pattern=NONBLANK_FRAME_ID)
    # The chord that fires this command, as a menu item spells it ("Mod+Return").
    shortcut: str = ""
    # Listed before every command that is not leading, whatever its label.
    leading: bool = False
    folder: str = ""
    project: str = ""

    @model_validator(mode="after")
    def _location(self) -> Self:
        if self.project:
            if not LauncherCallback.is_named(self.id):
                raise ValueError("project requires a named terminal launcher")
            if self.folder:
                raise ValueError("choose either a folder or a project")
            if MenuName.project(self.project) != self.project:
                raise ValueError("project must be normalized")
        return self

    @field_validator("folder")
    @classmethod
    def _folder(cls, value: str) -> str:
        return MenuName.folder(value) if value else ""

    @property
    def menu_shortcut(self) -> str | None:  # PY-TS-14 OK: a menu item may have none
        """The shortcut as a menu item carries it: absent, not empty."""
        return self.shortcut or None

    @field_validator("id")
    @classmethod
    def _reject_separator(cls, value: str) -> str:
        """Reject an id carrying the leaf-id separator.

        It would split ambiguously in the composite leaf id at dispatch.
        """
        if ID_SEPARATOR in value:
            msg = "callback id must not contain the unit separator"
            raise ValueError(msg)
        return value


@final
@dataclass(frozen=True, slots=True)
class CallbackInvocation:
    """The session-and-callback a menu click fires, and the leaf id it round-trips.

    The Hub routes by ``connection_id``; the display never infers the session
    from who clicked, since there is no "who" at the screen.
    """

    connection_id: ConnectionId
    callback_id: str
    launch: str = field(default="", repr=False, compare=False)

    @classmethod
    def details(cls, connection_id: ConnectionId) -> Self:
        """Build the Hub's Details callback for this connection.

        The entry a connection with no registered command contributes. The Hub
        answers it itself, reporting that connection's own state rather than
        routing the click to a session.
        """
        return cls(connection_id, _DETAILS_CALLBACK_ID)

    @property
    def is_details(self) -> bool:
        """Whether this invocation is the Hub's own Details command."""
        return self.callback_id == _DETAILS_CALLBACK_ID

    @property
    def menu_id(self) -> str:
        """Render the callback-kind wire id a rendered leaf carries."""
        return MenuLeaf("callback", self.connection_id, self.callback_id).wire_id

    @classmethod
    def from_menu_id(cls, menu_id: str) -> Self:
        """Parse a clicked CALLBACK leaf id back into its session and callback.

        Rejects an agent menu-item leaf (a different kind) or a malformed id, so
        the callback path never answers an agent ``menu_set`` item.
        """
        leaf = MenuLeaf.parse(menu_id)
        if leaf.kind != "callback":
            msg = f"not a callback leaf id: {menu_id!r}"
            raise ValueError(msg)
        return cls(leaf.connection_id, leaf.local_id)
