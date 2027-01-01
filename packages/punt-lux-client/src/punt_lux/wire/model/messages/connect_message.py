"""ConnectMessage — a connection's declared identity, Hub identity included."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal, Self

from punt_lux.wire.mesh.roster import MeshPeer, MeshRoster
from punt_lux.wire.model.messages.lifecycle import PROTOCOL_VERSION

__all__ = ["ConnectMessage", "MeshDeclaration", "MeshRosterMessage"]

_Register = Callable[
    [str, type, Callable[..., dict[str, Any]], Callable[[dict[str, Any]], Any]],
    None,
]


@dataclass(frozen=True, slots=True)
class MeshDeclaration:
    """The explicit choice of one Hub; silence leaves its registration intact."""

    action: Literal["join", "withdraw"]
    peer: MeshPeer

    def to_dict(self) -> dict[str, object]:
        """Encode the mesh protocol version independently of the Display wire."""
        return {"version": 1, "action": self.action, "peer": self.peer.to_dict()}

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Reject unknown actions and incompatible mesh protocols."""
        match raw:
            case {
                "version": int(version),
                "action": ("join" | "withdraw") as action,
                "peer": peer,
            } if type(version) is int and version == 1:
                return cls(action, MeshPeer.from_dict(peer))
            case _:
                raise ValueError("invalid mesh declaration")


@dataclass(frozen=True, slots=True)
class MeshRosterMessage:
    """A full introduction from the authenticated Display."""

    roster: MeshRoster
    type: Literal["mesh_roster"] = "mesh_roster"

    def to_dict(self) -> dict[str, object]:
        """Encode the complete roster."""
        return {"type": self.type, "roster": self.roster.to_dict()}

    @classmethod
    def from_dict(cls, raw: dict[str, object]) -> Self:
        """Validate a replacement roster before routing."""
        return cls(MeshRoster.from_dict(raw.get("roster")))


@dataclass(frozen=True, slots=True)
class ConnectMessage:
    """Client identifies itself to the display server.

    Sent after receiving ``ReadyMessage``.  The *name* field is used for
    display attribution (e.g. frame titles, menu namespaces).  Sending
    again updates the name (idempotent).  ``hub_id`` is a separate concern:
    this connection's own ``HubId.wire_token``.  Every connecting kind
    populates it, including ``"test"`` — a test connection is a same-host-
    only stand-in for a Hub on the ``AF_UNIX`` leg and carries a stub
    ``HubId``, never an absence of one.

    ``kind`` is required, with no default — every caller must declare it
    explicitly.  ``"hub"`` is the one legitimate production writer: luxd's
    ``ClientRegistry``, whose identify triggers single-owner preemption and
    expects a ``HubManifestMessage`` immediately after (DES-068). ``"test"``
    is a deliberately-named test-only backdoor for inspecting a running
    Display without a Hub in the loop — the name reads as wrong at a
    production call site on purpose. A ``"test"`` connection may query and
    observe; a ``SceneMessage`` from one is rejected, not installed (a lux
    client never talks to the Display directly, per target.md).  The
    cross-host listener never accepts ``kind="test"``.

    ``hub_instance_id`` is what a Hub keeps across restarts, ``""`` when it declares
    none. It is not a credential and proves no ownership.

    ``protocol`` is the wire version the sender speaks. A Display that speaks
    another version refuses the connection, and a sender that predates the field
    decodes as ``""``, which no version equals.
    """

    name: str
    kind: Literal["hub", "test", "terminal"]
    hub_id: str
    protocol: str = PROTOCOL_VERSION
    hub_instance_id: str = ""
    type: Literal["connect"] = "connect"
    mesh: MeshDeclaration | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the wire dict."""
        return {
            "type": self.type,
            "name": self.name,
            "kind": self.kind,
            "hub_id": self.hub_id,
            "protocol": self.protocol,
            **({"mesh": self.mesh.to_dict()} if self.mesh else {}),
            **(
                {"hub_instance_id": self.hub_instance_id}
                if self.hub_instance_id
                else {}
            ),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Self:
        """Rebuild from a wire dict.

        Raises on a missing/blank name, a missing/blank hub_id, or a bad kind.
        """
        return cls(
            name=cls._require_nonblank_str(d, "name"),
            kind=cls._require_kind(d),
            hub_id=cls._require_nonblank_str(d, "hub_id"),
            protocol=str(d.get("protocol", "")),
            hub_instance_id=str(d.get("hub_instance_id", "")),
            mesh=MeshDeclaration.from_dict(d["mesh"]) if "mesh" in d else None,
        )

    @staticmethod
    def _require_nonblank_str(d: dict[str, Any], field: str) -> str:
        """Return ``d[field]`` as a non-blank string, or raise ``ValueError``.

        Shared by every ``ConnectMessage`` string field with the identical
        contract -- present, and not merely whitespace.
        """
        value = d.get(field)
        if not isinstance(value, str) or not value.strip():
            err = f"ConnectMessage missing or invalid {field!r} field"
            raise ValueError(err)
        return value

    @staticmethod
    def _require_kind(d: dict[str, Any]) -> Literal["hub", "test", "terminal"]:
        kind = d.get("kind")
        if kind == "hub":
            return "hub"
        if kind == "terminal":
            return "terminal"
        if kind == "test":
            return "test"
        err = f"ConnectMessage missing or invalid 'kind' field: {kind!r}"
        raise ValueError(err)

    @staticmethod
    def register_codecs(register: _Register) -> None:
        """Register the connect codec into a MessageRegistry."""
        register(
            "connect", ConnectMessage, ConnectMessage.to_dict, ConnectMessage.from_dict
        )
        register(
            "mesh_roster",
            MeshRosterMessage,
            MeshRosterMessage.to_dict,
            MeshRosterMessage.from_dict,
        )
