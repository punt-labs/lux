# Lux Target: Multi-Hub Addressing and Cross-Host Transport

**Status:** target design (DES-089, DES-090, DES-100). Start with
[target.md](./target.md) and [topology.md](./topology.md).

The addressing types in the first part are built and in use. The cross-host
transport and trust components in the second part exist in `punt_lux/trust/`,
`punt_lux/display/cross_host_listener.py` and
`punt_lux/hub/cross_host_connector.py`, and `luxd-display` and `luxd-hub` use them
when given the `--display-tls-*` settings (DES-169). Enrollment has no command
yet. `docs/architecture/system.tex` records what the code does today.

## Identity, Addressing, and Multi-Hub Topology

> DES-089. The listings are abbreviated sketches; the types live in `punt_lux/display/replica/lux_address.py`, `punt_lux/display/replica/address_book.py`, `punt_lux/wire/model/hub_scoped_store.py` and `punt_lux/wire/model/hub_id.py`.

### Problem

The Display is an aggregator: it renders content it did not produce, from producers it does not control, from Hubs that may each aggregate many agents and many users. Two failures follow when a lower layer’s identity is used, unqualified, at a higher layer that can see more than one of that lower layer.

The first is visible: Dear ImGui raises N visible items with conflicting ID” when two rendered widgets share a label, because ImGui uses the label as both display text and identity unless told otherwise. Four session panels all titled Vox” collide the moment a second one exists.

The second is silent. If `HubDisplay` stored every scene and frame under the literal string a client submitted, two connections choosing the same `scene_id` would not error; the second would evict the first’s root. `ConnectionScopedId` prevents this: the store key is composed from the writing connection’s own id, so collision is unrepresentable rather than merely checked.

The same failure exists one layer up. `ConnectionId` is computed independently by each Hub, so two Hubs can mint the same Rung-2 id. The Display’s `HubScopedStore` (`punt_lux/wire/model/hub_scoped_store.py`) adds the Hub-of-origin dimension, so a second Hub’s push cannot overwrite the first Hub’s scene.

### Identity Is a Path

Each layer that aggregates content knows only what it itself produced. Only the layer above a given aggregator can see that there might be more than one of it: an applet knows its own label and nothing else; a Hub knows its own live connections and nothing about other Hubs; the Display is the one layer that can see more than one Hub. The consequence is structural, not a style preference: **each layer must namespace what is below it, blind to what is above it.** Applied recursively down the stack, an item’s true identity is not a label — it is the path from the outermost aggregator that can see it, down to the producer’s own name for it. That is DES-089’s governing phrase.

### The Three-Rung Ladder

The Hub namespaces client-owned ids; the Display adds the Hub-of-origin dimension through `LuxAddress` and `AddressBook` (`punt_lux/display/replica/lux_address.py` and `punt_lux/display/replica/address_book.py`).

```text
Rung 1 -- Producer label            unscoped, freely reused
  "Vox", "Z-Spec", "music-player"
        |
        |  namespaced by the Hub that owns the connection (DES-058, DES-086)
        v
Rung 2 -- Hub-connection scope       unique within ONE Hub's own registry
  ConnectionScopedId / CallbackInvocation: {connection_id}\x1f{local_id}
        |
        |  namespaced by the Display, across every Hub it holds (AddressBook)
        v
Rung 3 -- Hub-of-origin scope         unique across every Hub the Display holds
  LuxAddress: {hub}\x1f{connection_id}\x1f{local_id}
```

| **Rung**                 | **Owned by**                           | **Scope of uniqueness**                                        | **Shipped mechanism**                                                                      |
|:-------------------------|:---------------------------------------|:---------------------------------------------------------------|:-------------------------------------------------------------------------------------------|
| 1\. Producer label       | The applet/agent itself                | None — every producer may reuse any string                     | `register_callback(id, label)`; a caller’s `scene_id`/`frame_id`                           |
| 2\. Hub-connection scope | The Hub, over its own live connections | Unique within one Hub process’s registry, not globally         | `ConnectionScopedId` (scenes/frames, DES-086); `CallbackInvocation` (menu leaves, DES-058) |
| 3\. Hub-of-origin scope  | The Display, over every Hub it holds   | Unique across every Hub connection the Display currently holds | `LuxAddress`, `AddressBook`, `HubScopedStore`                                              |

Rung 2’s own scope claim is the fact Rung 3 depends on: `ConnectionId` is computed independently, per Hub process, from fields the client declares to that Hub. Nothing makes it globally unique — a single Hub has no way to know about, let alone coordinate with, any other Hub. That is exactly why Rung 3 must exist: the one layer that can see more than one Hub is the one layer obligated to disambiguate them.

### Value Types

Identity is an object, not a concatenated string. Two small value classes compose into the one type that answers “what is this, uniquely and legibly”: `Rung` (one level’s key and label) and `LuxAddress` (the three rungs, composed).

```text
@final
@dataclass(frozen=True, slots=True)
class Rung:
    """One level of a LuxAddress: a stable uniqueness key and a human
    label.  “key“ is opaque and never elided from the hidden id -- two
    Rungs with the same “key“ are the same thing by construction.
    “label“ is what a human reads, shown when the title rules for
    this rung say so (the Hub rung while ambiguous, the connection
    rung on every owned item -- DES-100)."""
    key: str
    label: str

@final
@dataclass(frozen=True, slots=True)
class LuxAddress:
    """The Display's complete identity for one item it aggregates.
    Composed of the three rungs, outermost first.  Never round-tripped:
    nothing parses a LuxAddress back into its parts.  It exists only on
    the Display side of the wire, purely to answer "is this the same
    item" and "how do I show it."""
    hub: Rung          # Rung 3 -- which Hub connection produced this
    connection: Rung   # Rung 2 -- which connection on that Hub produced this
    leaf: Rung          # Rung 1 -- the producer's own name for the item

    @property
    def hidden_id(self) -> str:
        """The ImGui identity: every rung's key, joined, never elided."""
        return ID_SEPARATOR.join(
            (self.hub.key, self.connection.key, self.leaf.key)
        )

    def title(self, *, hub_ambiguous: bool, connection_shown: bool) -> str:
        """The visible title: the leaf always, higher rungs when the
        caller says.  The Hub rung is shown only while ambiguous; the
        connection rung whenever the item has a label to show (DES-100).
        Both are caller answers, not carried on the address."""
        shown = list(
            compress(
                (self.hub.label, self.connection.label),
                (hub_ambiguous, connection_shown),
            )
        )
        shown.append(self.leaf.label)
        return " :: ".join(shown)
```

**The connection rung is always shown (DES-100).** The Hub rung is elided while it is unambiguous (DES-089). The connection rung is shown on *every* frame with an owning session, one session or many: the same applet runs in many repositories by design, so a bare `Board` does not say whose board it is. There is no collision test at Rung 2. The label itself is the Hub’s roster name for the owning session (DES-064), sent with each scene as `SceneMessage.frame_scope_label`; a frame adopts a label only when one is sent, so a later push for a departed owner never blanks it, and only the empty-push eviction of the frame’s oldest scene takes the Hub’s fresh answer, absence included. When a departure renumbers the roster, the Hub marks the scenes of every survivor whose label moved for re-push in the same store-locked step as the registry write, and a session that returns from a lapsed lease has its scenes marked again (a survivor lapsed at the first push sent no label then), so titles follow by push.

`title()` joins on `" :: "` rather than `"/"`: a slash reads as a filesystem or URL segment — plausibly clickable, parseable, navigable — to the developer/agent audience this title is shown to, and no part of a `LuxAddress` title is any of those things. `"::"` is the namespace-qualification notation that audience already reads as “scope, not a route.” `hidden_id` is `connection.key` joined with `leaf.key` on `ID_SEPARATOR` — exactly the string `ConnectionScopedId.compose` or `CallbackInvocation.menu_id` already produce — with the Hub dimension prepended on top, rather than re-derived.

`HubId` is the value type a Hub’s own identity resolves to: what makes one Hub connection distinct from another, and, for cross-host (DES-090), distinct from a Hub on a different machine, not merely a different process on the same one.

The sketch below includes the lowercase ASCII hostname normalization through `Hostname`; the complete type, including `stub()`, is in `punt_lux/wire/model/hub_id.py`. `MachineName` (`punt_lux/wire/model/machine_name.py`) supplies the name: the FQDN from `socket.getfqdn()`, or the plain hostname when that is not a name a Hub can declare, such as the backwards address `1.0.0.127.in-addr.arpa`. The Hub remembers the name for its next start.

```text
@final
@dataclass(frozen=True, slots=True)
class HubId:
    """A Hub connection's own stable identity -- network host plus
    process.  Two independent uniqueness axes, kept as two fields
    because they are disambiguated by two different mechanisms:
    “hostname“ distinguishes one machine from another (the FQDN
    where there is one, from MachineName -- a bare hostname is not
    guaranteed unique across a network the way it is on one box);
    “pid“ distinguishes one process from another on the same
    machine, the same shape of fix AppletIdentity already uses for two
    applets sharing one session (DES-067's #{session_pid} token).
    “pid“ is not network-meaningful and only ever breaks a tie
    within one already-identified host.  Self-reporting its own FQDN is
    as far as this class goes, and it is trustworthy on the AF_UNIX
    leg only because the socket directory's 0700 permission already
    bounds who can open a connection to declare a HubId in the first
    place -- that argument does not carry across a network, which is
    exactly why cross-host needs mTLS (see Cross-Host Transport and
    Trust)."""
    _hostname: str
    pid: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "_hostname", Hostname(self._hostname).value
        )

    @property
    def hostname(self) -> str:
        return self._hostname

    @classmethod
    def current(cls) -> Self:
        """This process's own HubId, as declared to the Display."""
        return cls(MachineName.held(), os.getpid())

    @property
    def wire_token(self) -> str:
        """The string this identity declares on the wire -- compared
        for equality only, never parsed."""
        return f"{self.hostname}{ID_SEPARATOR}{self.pid}"
```

Same-host duplicates keep the DES-064-style `(n)` numbering: two Hubs sharing one `hostname` (the same machine) disambiguate by `pid`, then render as `pembroke`, `pembroke (2)`. Only the *source* of the `hostname` field’s trustworthiness changes, and only cross-host — see “Cross-Host Transport and Trust”.

### Hub Identity on the Wire

A Hub declares its identity in a dedicated `ConnectMessage.hub_id` field (DES-089). `name` keeps its existing, narrower meaning — “what a human calls this connection,” the string a frame title or a menu already attributes content to — and does not also carry the Hub’s own machine-and-process identity.

**`hub_id` is required, and every connecting kind populates it.** A `kind="test"` connection is a stand-in for a Hub on this leg — it runs the identical accept path, the identical `ReadyMessage`/`ConnectMessage` exchange, and the identical `AddressBook` bookkeeping a real Hub does — so it should present a `HubId` exactly as a real Hub does, not decline to. “This leg” is the same-host `AF_UNIX` leg specifically, the only leg `kind="test"` is ever sent on; “Cross-Host Transport and Trust” rejects `kind="test"` outright on the cross-host listener. A *stub* `HubId` (a synthetic localhost/test token, built the same way “Value Types” already builds a real one) satisfies the identical contract. No connection on the same-host `AF_UNIX` socket legitimately lacks one, so the field is not optional. The message is defined in `punt_lux/wire/model/messages/connect_message.py`; codecs are omitted here:

```text
@dataclass(frozen=True, slots=True)
class ConnectMessage:
    """Client identifies itself to the display server.  “name“ is
    display attribution -- unchanged, still the string frame titles
    and menu namespaces read.  “hub_id“ is a separate concern: this
    connection's own HubId.wire_token.  Every kind populates it,
    including "test" -- a test connection is a same-host-only stand-in
    for a Hub on the AF_UNIX leg and carries a stub HubId, never an
    absence of one.  The cross-host listener never accepts kind="test"."""
    name: str
    kind: Literal["hub", "test"]
    hub_id: str
    type: Literal["connect"] = "connect"
```

`kind` selects behavior only: a scene installs only from a `"hub"` connection, and `ConnectGates` (`punt_lux/display/connection/connect_gates.py`) refuses a cross-host (TLS) peer that declares `"test"`. Identity does not depend on `kind`; every connecting kind carries the same fields, so one `ConnectMessage` class serves them all and `kind` is a plain `Literal` tag.

`hub_id` is required at the type level. A sender’s dict that omits it fails at decode (`ConnectMessage.from_dict` raises), so a sender that does not send `hub_id` fails loudly at connect time rather than connecting and degrading.

### Every Aggregated Item Kind, Uniformly

The failure mode is not specific to one kind of item; the same mistake recurs at the next kind unless one mechanism owns it. The Display aggregates four kinds of item:

| **Item**                  | **Rung 1**                              | **Rung 2**                         | **Rung 3**                                                                                                                                  | **Leaf renderer**                                                                                             |
|:--------------------------|:----------------------------------------|:-----------------------------------|:--------------------------------------------------------------------------------------------------------------------------------------------|:--------------------------------------------------------------------------------------------------------------|
| **Item**                  | **Rung 1**                              | **Rung 2**                         | **Rung 3**                                                                                                                                  | **Leaf renderer**                                                                                             |
| Menus (Projects, Frames) | `register_callback`’s `label`           | `CallbackInvocation.menu_id`       | `hidden_id` on `MenuItem`                                                                                                                   | `MenuItem(label, activate)`, keyed by `hidden_id`                                                             |
| Frames/windows            | a caller-named `frame_title`/`frame_id` | `ConnectionScopedId`               | `hidden_id` on the ImGui window id                                                                                                          | `AddressRendering.frame_title` over `Frame.heading` (title plus scope label); the window id stays `hidden_id` |
| Scenes                    | a caller-named `scene_id`               | `ConnectionScopedId`               | `HubScopedKey` in a `HubScopedStore` (“Aggregated Storage”) | `SceneIndex` and `FrameBook`, keyed by `HubScopedKey`                                                         |
| Tree nodes                | none — `tree` carries no id       | none — inert per its own docstring | `hidden_id` once a node has one                                                                                                             | N/A — no selection model yet                                                                                  |

For every one of these, the same two renderings apply, from the one `LuxAddress`: the **hidden ImGui id** (`hidden_id` — never the label, never the bare Rung-2 string alone) and the **visible title** (`title(...)` — hostname-anchored; the Hub rung elided while it is unambiguous, the connection rung always shown on an owned frame, per DES-100). One Hub, one owning session: `"lux :: Vox"`. Two sessions sharing a repo, one Hub: `"lux (2) :: Vox"`. Two Hubs: `"pembroke :: lux (2) :: Vox"`. A frame with no owning session reads its bare title, `"Vox"`.

A single Display-side component, `AddressBook` — composed wherever `MenuReplica` and `SceneReplica` already live — is the one place that: tracks the live set of connected `HubId`s and, per Hub, the live set of connections; answers the **Hub rung’s ambiguity** (`hub_ambiguous()`, a pure cardinality test) once per frame or menu build, the same cadence `MenuReplica.menu_model()` already rebuilds every frame; and numbers the Hub rung’s **label** with DES-064’s collision rule (`pembroke`, `pembroke (2)`). It decides nothing about the connection rung: under DES-100 that rung is shown on every owned frame, and its label is the Hub’s own roster name for the owning session, delivered as `frame_scope_label` and passed through unchanged. `AddressBook` exposes exactly one construction path, `address_for(hub, connection: Rung, leaf: Rung) -> LuxAddress`; no leaf renderer may construct a `MenuItem`, a frame title, a scene entry, or a tree-node row directly from a bare label ever again.

### Aggregated Storage: `HubScopedStore`

An aggregated store is an object, not a dictionary passed between functions. `HubScopedKey` is the implemented key type (`punt_lux/wire/model/hub_scoped_key.py`); `HubScopedStore` owns keying, lookup, and per-Hub retirement (`punt_lux/wire/model/hub_scoped_store.py`). `FrameBook` composes it for frames (`punt_lux/display/replica/frame_book.py`). The listing below abbreviates the store’s public operations.

```text
@final
@dataclass(frozen=True, slots=True)
class HubScopedKey:
    """An aggregated store's real key -- a Hub's own HubId, paired
    with the Rung-2 id that Hub already minted
    (ConnectionScopedId.compose's result, or
    CallbackInvocation.menu_id).  Composed as a value type, never
    concatenated into one string and never a bare tuple: two
    independently-meaningful fields, kept as two fields, the same
    argument HubId itself makes for keeping hostname and pid apart.
    Carries no label -- LuxAddress carries this identical pair again
    for display, but a store's key answers "is this the same slot,"
    never "what should this be called." """
    hub: HubId
    local: str

@final
class HubScopedStore[V]:
    """The one aggregated-storage shape every Display-side collection
    that spans more than one Hub composes, in place of a bare dict.
    Owns its own keying discipline -- a caller never reaches past this
    class into a bare mapping -- and exposes only the operations an
    aggregator actually needs: assign, look up, enumerate one Hub's own
    entries, and retire one Hub's entries either wholesale (disconnect)
    or selectively (a manifest naming which of that Hub's own entries
    still exist).  What structure backs this class is this class's own
    business and nobody else's; that encapsulation -- not any specific
    backing structure -- is the design-time commitment."""

    def __init__(self) -> None:
        self._entries: dict[HubScopedKey, V] = {}

    def put(self, key: HubScopedKey, value: V) -> None:
        """Assign one entry.  Two entries collide only when they share
        the identical (hub, local) pair -- never across Hubs, by
        construction of the key type."""
        self._entries[key] = value

    def get(self, key: HubScopedKey) -> V | None:
        """Look up one entry.  None answers a genuine "not present" --
        there is no discriminated state hiding behind it."""
        return self._entries.get(key)

    def for_hub(self, hub: HubId) -> Iterator[tuple[str, V]]:
        """Every entry a given Hub currently owns, local id and value
        -- the routing primitive a scene-less interaction or a menu
        click resolves its one target Hub through."""
        for key, value in self._entries.items():
            if key.hub == hub:
                yield key.local, value

    def drop_hub(self, hub: HubId) -> list[V]:
        """Retire every entry a Hub owned, on disconnect."""
        stale = [key for key in self._entries if key.hub == hub]
        return [self._entries.pop(key) for key in stale]
```

`FrameBook` composes two `HubScopedStore` instances in place of `_scene_to_frame` and `_scene_to_owner`; `MenuReplica` composes one in place of `_callback_menus`; the eventual `TreeSelectionModel` (`lux-kob7`) composes its own from the start, Rung-3-ready. No aggregator keeps a bare `dict[str, ...]` alongside its `HubScopedStore` as a second, competing source of truth for the same collection.

### Multi-Hub Topology

**Cross-host is in scope (DES-090).** One Display aggregates Hubs across multiple machines, not only multiple `luxd` processes on one host. The addressing model above — rungs, `LuxAddress`, `AddressBook`, per-store keying — is transport-agnostic and applies identically whether a Hub reaches the Display over a Unix socket or a network socket. How a remote Hub establishes that connection in the first place is a separate transport-and-trust design, “Cross-Host Transport and Trust”.

#### Per-Connection Mechanisms the Model Reuses

The same-host Hub-to-Display leg is a Unix domain socket (mode `0700`), and the Display is a multi-connection server accepting any number of client fds. These mechanisms are written against “a connection” in the abstract, so they carry over to multi-Hub and to a network transport:

- **Per-connection scene ownership.** `FrameBook.scene_to_owner` maps `scene_id` to an fd, and interaction delivery routes a scene-bearing interaction to its owning fd, not to whichever connection happens to be “the” Hub. It is per-connection because of DES-068’s reconnect and purge rules.

**Preemption keys on `HubId`, never on `name`.** `ConnectMessage.name` means “what a human calls this connection,” and several Hub processes may share one. Name-keyed preemption would let two legitimate Hubs that share a declared `name` preempt each other, and a reconnecting Hub evict an unrelated live one.

#### Requirements of the Multi-Hub Model

1. **A Hub declares a real `HubId`.** The Hub sends `HubId.current().wire_token` (a test connection sends `HubId.stub()`) on the dedicated `hub_id` field; `HandshakeConnector` (`punt_lux/hub/handshake_connector.py`) builds it.

2. **Every Display-side store that more than one Hub can write is a `HubScopedStore`.** `FrameBook`’s scene and frame maps and `MenuReplica`’s callback and agent-menu entries are `HubScopedStore` instances (“Aggregated Storage”), keyed by `HubScopedKey` rather than a bare Rung-2 string. The commitment is stated as a type: no aggregated store may be a raw dict keyed by a bare Rung-2 string, or by anything less than a `HubScopedKey`, once more than one Hub can write to it.

3. **Scene-less interaction dispatch names one target.** A menu-bar or World-panel click carries no `scene_id`. A broadcast to every connected client assumes exactly one Hub is listening. With more than one Hub connected, a broadcast delivers every Hub’s menu click to every Hub, and because `CallbackInvocation`’s connection id is only unique within the originating Hub, a stray click is a live misrouting risk, not merely wasted work. Once callback menus are stored per-`HubId` (point 2), the Display already knows which Hub contributed a given `CallbackInvocation` at menu-composition time; that `HubId` threads through to interaction delivery so it names its one target fd, and menu-sourced events have no broadcast fallback.

4. **Manifest purge is scoped by the sending Hub.** A purge rule that disowns any scene that is neither owned by the identifying fd nor named in the sending manifest sweeps an orphan left by a *prior* connection’s death, but under multi-Hub the same predicate also disowns a *second, live* Hub’s own scenes: Hub B’s manifest names only Hub B’s scenes, so every scene Hub A owns is, from Hub B’s manifest handling’s point of view, “neither owned by the identifying fd nor named in the manifest” — a cross-Hub data-loss hazard. **The purge predicate is scoped by the sending Hub’s own `HubId`: a manifest disowns only scenes that Hub owned and does not name, never another live Hub’s.** `ManifestPurge` (`punt_lux/display/replica/manifest_purge.py`) computes the candidates — the sending Hub’s scenes its manifest omits, plus every scene owned by a Hub that is no longer live — and `PurgeSweep` (`punt_lux/display/replica/purge_sweep.py`) removes each one from the frame that still holds it.

5. **Connect, same-host: no new logic.** A new same-host Hub process opens a new socket connection and sends its own `ConnectMessage`; the accept loop requires no change. Connect, cross-host, is out of this section’s scope — “Cross-Host Transport and Trust”. Once a remote Hub’s connection is established and authenticated there, points 1–3 and the per-kind treatment above apply identically; there is no second version of the addressing model for the cross-host case.

6. **Disconnect** needs no new logic beyond dropping the departed `HubId` from `AddressBook`’s live set, so a solo survivor’s rung re-elides. Every other disconnect concern — per-fd scene reaping, lease sweep — is already fd-scoped.

7. **Elision churn under connect/disconnect is an accepted trade-off**, not a defect: because ambiguity is recomputed live, a title that was bare a moment ago can gain a `hub ::` prefix the instant an unrelated second Hub connects, and lose it again the instant that Hub disconnects. `LuxAddress.title()` is always accurate for the Hubs connected at that moment; a mitigation (a sticky prefix, a transient highlight) would add complexity for a rare case.

#### Discovery, Same-Host

There is no Hub registry, no discovery protocol, no broadcast, and no new authentication handshake for the same-host case. A Hub connects to the Display’s published Unix socket path. “Discovery” is opening a door that is already open: a second `luxd` process finds and connects to the identical socket the first one did, because nothing about the socket path is Hub-specific. Discovery and connection establishment for the cross-host case are delegated to “Cross-Host Transport and Trust”.

### Governing Invariant

> For any item the Display renders as part of a collection it aggregates — a menu entry, a frame or window, a scene, a tree node — that item’s storage key and its ImGui widget id both derive from the item’s full `LuxAddress` (hub, connection, leaf). Neither may derive from a bare human label, nor from a Rung-2-or-lower id alone, once more than one Hub can contribute to that collection.

This is checkable and structural rather than behavioral: it becomes a type discipline once `HubScopedKey` is the actual key type of every aggregated store, composed inside a `HubScopedStore` (“Aggregated Storage”) rather than passed around as a bare `dict`. A store typed `dict[str, Frame]` for something more than one Hub can populate is the violation, visible at the type signature — not merely at review time. Concretely, one regression test is the deciding check: two synthetic Hub connections independently producing colliding Rung-2 strings must produce two distinct entries in the Display’s storage, never one clobbering the other.

**Not a z-spec candidate.** This invariant is a naming/keying discipline, not a concurrency property: there is no shared mutable resource two threads race over here, since each Hub’s fd is handled by the existing single-threaded socket-callback dispatch, serially. A structural test plus a code-level check that every aggregated store’s key type carries `HubId` is the right-sized verification.

### Reconciliation with Existing Design

DES-088 (visibility is the Display’s own axis) is orthogonal: `LuxAddress` answers “which storage slot, which widget id”; `FrameVisibility` answers “is it painted.” DES-064/DES-067 (Projects-menu grouping and `(n)` numbering) are reused for labeling, not for elision — the two are different jobs, kept distinct above. DES-086 (scenes and frames cannot alias across connections) is unchanged at Rung 2; this design extends the identical discipline one layer up. DES-058 (`CallbackInvocation`) is unchanged and wrapped, not altered — a click still resolves against the originating Hub’s own registry, which is exactly why misrouting a stray broadcast to the wrong Hub is a real risk this design closes.

## Cross-Host Transport and Trust

> DES-090. Companion to “Identity, Addressing, and Multi-Hub Topology” (DES-089), which states the five-point contract this design satisfies.

The same-host Hub-to-Display leg is a single mechanism doing two jobs at once: `AF_UNIX`, mode `0700`, one well-known path per user. The socket’s filesystem permission *is* the entire trust model — anything that can open the path is, by construction, a process the same OS user already controls. the loopback policy in `system.tex` (Transport and Process)’s loopback policy states the analogous refusal explicitly for luxd’s other leg (MCP/REST); the same-host Hub-to-Display leg needs no equivalent policy. Cross-host does: a single user’s Display may aggregate Hubs running on other machines (DES-090), which breaks the one assumption the whole trust model rests on. A network socket has no equivalent free lunch — anyone who can route a packet to the Display’s port can attempt to speak the Hub protocol to it.

**Scope boundary.** This design owns the network transport, who initiates a connection and how the endpoint is known, the authentication and trust mechanism, and how connect/reconnect/disconnect map onto the Display’s existing fd-scoped ownership and preemption machinery. It does *not* own the addressing model (“Identity, Addressing, and Multi-Hub Topology”), and it does not own DES-086’s connection-scoped read/write security boundary — it extends that boundary to a new transport, it does not alter it.

**One direction only.** The Hub is, in both the same-host and cross-host cases, the connecting party — it dials the Display, never the reverse.

The discovery and listener rules here apply to Hub-to-Display traffic.
For [Room peering](room-mesh.md) the Display introduces consenting Hubs,
each with its own private listener (DES-182).

### Threat Model

**Adversary.** Lux’s cross-host case is a single user’s own multiple machines — a laptop, a desktop, a home server — not a multi-tenant service with mutually distrusting principals. The realistic adversary is someone or something on the network path who is *not* that user: another device on the same LAN or Wi-Fi, a compromised machine elsewhere on the network, or an opportunistic scanner. It is explicitly *not* a threat model against the user’s own other machines — if the user’s own laptop is compromised, no transport policy protects the Display from it, because the laptop already holds legitimate credentials. This is device-pairing for one person’s own hardware, closer to SSH `known_hosts` or a personal CA than to a public PKI or an OAuth tenant model.

| **\#** | **Can the adversary...**                                                                   | **Without valid credentials**                                                                                                                            | **With a stolen/leaked credential**                                 |
|:-------|:-------------------------------------------------------------------------------------------|:---------------------------------------------------------------------------------------------------------------------------------------------------------|:--------------------------------------------------------------------|
| **\#** | **Can the adversary...**                                                                   | **Without valid credentials**                                                                                                                            | **With a stolen/leaked credential**                                 |
| T1     | Connect and speak the Hub protocol at all                                                  | **No** — TLS handshake fails closed before any application byte is read                                                                                  | Yes — the credential is the authorization                           |
| T2     | Read another Hub’s or the user’s scene/menu content over the wire                          | No — TLS provides confidentiality; a passive eavesdropper sees ciphertext only                                                                           | N/A — this axis is about eavesdropping, not impersonation           |
| T3     | Inject content attributed to a real, already-connected Hub                                 | No — cannot present that Hub’s private key                                                                                                               | No — a stolen credential impersonates only the credential’s own Hub |
| T4     | Cause a collision in the Display’s per-`HubId` stores by claiming an already-live hostname | No — hostname is cert-verified, not self-reported (“Resolving the Trust Fork”) | Only the same machine the credential was issued to                  |
| T5     | Bypass DES-086’s per-connection read/write scoping once connected as a legitimate Hub      | No — DES-086 is transport-agnostic                                                                                                                       | No — credential theft grants that Hub’s own scope only              |
| T6     | Downgrade the connection to an unauthenticated or unencrypted one                          | No — the cross-host listener never accepts `kind="test"` and never falls back to plaintext                                                               | N/A                                                                 |

**Consequences of credential loss.** A stolen private key for one enrolled machine lets the attacker act as that machine’s Hub — read and write exactly the content the real Hub would have, until the credential is revoked. This is symmetric with SSH: a stolen host key compromises that host’s identity, not the whole fleet’s. This design accepts coarse, whole-CA revocation as a proportionate trade-off for a personal, small-N deployment (“Rejected Alternatives”).

**Out of scope, explicitly.** Denial of service beyond what TCP/TLS already provide; a malicious already-enrolled Hub process beyond DES-086’s scoping (it never gains cross-Hub reach, but is fully trusted for its own scope, as on the same-host leg); and physical or OS-level compromise of an enrolled machine.

### Resolving the Trust Fork: `HubId.hostname` Is Transport-Verified

“Value Types” flags, without resolving, whether `HubId.hostname` stays a transport-verified network name (option **a**) or becomes a cosmetic label beside a new opaque, transport-assigned uniqueness key — a certificate identity, an mTLS SPIFFE-style id, a connection-scoped token (option **b**). **Decision: option (a).** `HubId` keeps exactly the two fields already specified — no third field.

The real question is not which option is more defensive, it is what “verified” means if the transport authenticates the connection but not the field. If the transport authenticates the TLS session and then passes through whatever `hostname` string the Hub self-reports in `hub_id` unchecked, `HubId` is not actually verified — it is merely carried over a verified pipe. A misconfigured Hub (no malice required) could self-report a `hostname` colliding with a different, legitimately distinct Hub’s already-live entry, reintroducing the silent-collision failure mode “Identity, Addressing, and Multi-Hub Topology” exists to close, just moved past the transport boundary.

Option (a) closes the gap directly: the transport does not trust the self-reported `hostname` half of `hub_id` at all. It derives the verified hostname from the mTLS peer certificate’s own Subject Alternative Name (bound to that certificate at enrollment, “Authentication and Enrollment”) and **rejects the connection outright if the self-reported hostname does not match the certificate’s SAN.** `pid` is passed through as self-reported, unverified, exactly as `HubId`’s own docstring already treats it — it only ever breaks a tie within one already-identified host.

Option (b)’s own case for itself — “this hostname string is unique and genuine” is a harder claim to verify than “this credential is unique and genuine” — collapses once the hostname is derived from the certificate’s SAN: verifying the credential *is* verifying the hostname, because enrollment is what attached the name to the credential in the first place. Option (b)’s cost — a third `HubId` field and a real/cosmetic split — buys nothing option (a) does not already deliver. **Consequence for `HubId`:** none beyond what “Value Types” already specifies. **Consequence for the wire protocol:** none — `hub_id` still carries the full `HubId.wire_token`; cross-host adds a rejection rule at the transport boundary, not a new field.

### Client Host: Observed on the Transport

The same principle covers the other host a person reads in the frame `i` popup and the Projects-menu Details window (the DES-099 amendment). **Client host** is the address the Hub *observed* on the connection’s transport, never a value the client declares: `ClientIdentity` carries no host field and refuses unknown fields, so a declaration has nowhere to go. The host is one immutable `ClientHost` value, captured once at each front door by `ClientHost.of_connection` from Starlette’s socket peer (`client.host`) — REST, the WebSocket listen leg, and MCP streamable HTTP (bound beside the session key on each request and released with it; the session’s task inherits the binding of the request that opened it, so an MCP session reports the host it connected from) — and the address reaches `ClientSession` on every contact the Hub records, identified or not. The host is a required argument on every lifecycle and registry write, carried by the caller’s `Scope`; a Hub-internal or in-process write says so with `Scope.in_process`, whose host is `UNOBSERVED` and records nothing. `ClientHosts` keeps a session’s hosts deduplicated in first-seen order. luxd builds its uvicorn config with `proxy_headers=False`: uvicorn otherwise rewrites the client address from an `X-Forwarded-For` header sent by any loopback caller, turning a declaration into the “observed” host. A local client reads `127.0.0.1` or `::1`; a client seen from several hosts under one identity (DES-057) lists them in first-seen order; a host the Hub did not observe reads `unknown`, never a defaulted loopback. **Hub host** is the Hub’s own `HubId.hostname`, resolved once on first use and kept, so it is the same name the Display verified. Both ride the existing owner facts and the Details scene; no new message and no reverse DNS.

### Transport Specification

| **Option**                                   | **Confidentiality + integrity** | **Authentication**                                        | **New moving parts**                                                                                                                                           | **Verdict**     |
|:---------------------------------------------|:--------------------------------|:----------------------------------------------------------|:---------------------------------------------------------------------------------------------------------------------------------------------------------------|:----------------|
| TLS 1.3, mutual auth (client + server certs) | Built in                        | Built in — one handshake does both                        | One cert/key pair per machine; a trust anchor (“Trust Anchor Providers”) | **Recommended** |
| Plain TCP + application-level HMAC/token     | None on the wire                | Authenticates only after content already crossed the wire | Token issuance/rotation, plus still need TLS for confidentiality                                                                                               | Rejected        |
| Server-only TLS + bearer token               | Built in, one direction         | Server authenticated; Hub authenticated only by the token | Token issuance/rotation, TOFU cert pinning                                                                                                                     | Rejected        |
| SSH port-forward/tunnel                      | Built in                        | Built in                                                  | A dependency on the system SSH client/agent and a supervised tunnel process                                                                                    | Rejected        |
| Public CA (Let’s Encrypt-style)              | Built in                        | Built in                                                  | Requires public DNS + inbound internet exposure for domain validation                                                                                          | Rejected        |

**Recommendation: TLS 1.3, mutual authentication, against a trusted certificate authority.** One mechanism supplies both confidentiality/integrity (T2) and authentication (T1, T3, T4) from a single, already-hardened protocol — Lux does not implement its own cryptography; it configures `ssl.SSLContext` with `verify_mode=ssl.CERT_REQUIRED` on both ends and `minimum_version=ssl.TLSVersion.TLSv1_3`, and everything else is the standard library’s and OpenSSL’s problem. **Who operates that certificate authority is a separate, pluggable decision, not a property of the mTLS mechanism itself** — “Trust Anchor Providers”, below, defines the two supported trust-anchor providers. The new code this design adds is a certificate-issuance/enrollment path and a socket-listener change, not a hand-rolled auth protocol.

**Session resumption** is left enabled on both sides, deliberately not hardened away: under TLS 1.3 a resumption ticket is cryptographically bound to the original full handshake — including the mutual certificate exchange — so a resumed connection carries the same verified identity, not a fresh or weaker claim. Python’s `ssl` module exposes no public API for 0-RTT/early data, the one property of session resumption with a known replay weakness, so that risk does not arise here.

**Why the rejected options lose.** Plain TCP plus a token authenticates the holder but does nothing for the wire itself, and once TLS is added back for confidentiality the token becomes pure overhead — a second mechanism doing a job TLS already does more completely. Server-only TLS plus a bearer token is ordinary HTTPS-with-an-API-key and fails T3 more subtly: the token is a single shared secret, so revoking one compromised machine means rotating the token everywhere, and `HubId.hostname` would have nothing cryptographic to derive from — reopening the trust fork “Resolving the Trust Fork” just closed. SSH tunneling solves the problem well but makes the transport depend on an external program lux does not control, trading a library-level TLS configuration for a process-management problem; nothing prevents an operator from running Lux over an SSH tunnel or a VPN mesh instead, since the underlying wire protocol is transport-agnostic, but lux does not build that integration itself. A public CA needs public DNS and inbound internet exposure for domain validation, the wrong shape for a LAN/VPN-scoped personal tool — this row means a publicly-trusted, domain-validated web-PKI CA specifically, not a managed *private* CA an adopter operates for itself; “Trust Anchor Providers” and “Rejected Alternatives” keep the two distinct.

### Trust Anchor Providers: Pluggable, Not Fixed

**The mTLS mechanism does not care who signs the certificate.** It authenticates a Hub from its client certificate and derives the verified `HubId.hostname` from that certificate’s own Subject Alternative Name (“Resolving the Trust Fork”). Nothing in that verification rule, in the four invariants (“Invariants”), or in the T1–T6 threat model above depends on whose private key signed the leaf — an AWS-issued leaf is trusted by the identical SAN-verification rule as a personally-signed one. Only two things vary by provider: the trust anchor the Display verifies a leaf certificate’s chain against, and the enrollment path by which a Hub obtains a correctly-SAN’d leaf in the first place.

**The provider interface, stated minimally, is two obligations:**

1. **Trust anchor.** The root (and any intermediate) certificate(s) the Display loads into its `ssl.SSLContext` as the verification set for an incoming client certificate. Swapping providers means swapping what this set contains; nothing else in “Resolving the Trust Fork”’s verification path changes.

2. **Enrollment path.** The procedure that, given a CSR whose SAN already names the requesting machine’s hostname, signs it into a leaf certificate whose chain terminates at the trust anchor above. “Authentication and Enrollment” specifies the enrollment mechanics for each provider; only the identity of the signer and the issuance channel differ.

**Implementation (`punt_lux/trust/`):** the private-key/CSR half of enrollment is provider-*independent* and lives outside the protocol above it — generating a keypair and a self-signed CSR naming a hostname (`EnrollmentRequest.generate`) needs nothing from whichever CA will eventually sign it, and AWS Private CA’s own `IssueCertificate` call takes a CSR exactly the same way. The `TrustAnchorProvider` protocol (a structural `Protocol`, no base class) therefore narrows to exactly the two obligations above, expressed as two methods — `trust_anchor() -> TrustAnchor` and `issue_leaf_certificate(csr) -> LeafCertificate` — and never a private key: `CertificateAuthority.sign_csr` rejects a CSR whose self-signature does not verify before issuing, and `EnrollmentRequest.complete` confirms the returned leaf’s public key matches the request’s own before accepting it as an `EnrolledIdentity`. `PersonalCaProvider` (Provider 1, below) and the AWS Private CA provider (Provider 2) both satisfy the identical two methods. A leaf’s `AuthorityKeyIdentifier` must chain to its issuer’s `SubjectKeyIdentifier` for OpenSSL 3.x’s default verification policy to accept it (RFC 5280 §4.2.1.1) — both CA creation and leaf issuance set these extensions; their absence shows up as *"Missing Authority Key Identifier"* at handshake time, not at signing time, so it is easy to omit and only discover under a real `ssl.SSLContext` handshake, which is why the trust test suite drives one over TCP loopback rather than asserting on the `cryptography` objects alone.

Any implementation satisfying both obligations is a valid trust-anchor provider. The mTLS transport code itself never branches on which one is configured — it loads `ssl.SSLContext`’s verification set and serves whatever leaf the active provider issued, and the handshake, the SAN check, and every T1–T6 row hold identically past that point. Which provider is active is a per-Display configuration choice made once, at cross-host-enable time, not a per-connection or per-Hub choice — every Hub a given Display enrolls trusts the same anchor.

**Two providers ship with this design:**

- **Provider 1 (default): self-managed personal CA.** Exactly what “Authentication and Enrollment” specifies: free, the CA’s private key never leaves the Display’s own machine, enrollment is a manual offline CSR exchange, and revocation is coarse — whole-CA regeneration and re-enrollment (“Rejected Alternatives”). Zero external dependency, single-machine key custody: the correct default for the deployment this design targets, a handful of machines one person owns.

- **Provider 2 (optional): AWS Private CA (managed).** The Display trusts the AWS Private CA root, or an intermediate issued under it, instead of a locally-generated root. A Hub obtains its leaf certificate through ACM Private CA issuance — an API call the operator can gate with IAM policy — rather than an offline CSR exchange, and revocation is proper CRL/OCSP rather than whole-CA regeneration. The trade-off is explicit, not hidden: paid and managed, with an AWS account and IAM as a new external dependency, in exchange for issuance and revocation that scale cleanly to an organization with many machines and users. This suits an enterprise adopter, not the single-user default this design otherwise targets; consult AWS Private CA’s current pricing before adopting it — it is an enterprise-tier, monthly-per-CA-plus-per-certificate cost, and this design pins no specific figure that would go stale.

**This is not the rejected public CA.** “Rejected Alternatives” and the Transport Specification table above reject a *public*, domain-validated web-PKI CA (Let’s Encrypt-style) for needing public DNS and inbound internet exposure. AWS Private CA is a managed *private* CA — its root is never in any browser or OS trust store, exactly like Provider 1’s self-signed root, and it requires no public DNS or inbound exposure. The two are different animals answering different questions; “Rejected Alternatives” keeps them distinct explicitly.

### Coexistence with the Local Fast Path

The `AF_UNIX` leg is unchanged and stays the default. Cross-host is additive and opt-in: the Display gains a second listening socket, bound only when the operator explicitly enables it, mirroring the loopback policy’s fail-closed default — no network listener exists until asked for, and an unconfigured bind stays loopback-only, so “enabled but misconfigured” degrades to “still local,” never to “silently reachable from the network.”

Both legs feed the same socket-listener machinery: `ssl.SSLSocket` is a subtype of `socket.socket`, so `select`, `recv`, and `send` behave identically once the TLS handshake has completed, and every fd-keyed dict in the socket server needs no change. The one change is in the accept path: it must poll a second listening socket and must not hand a freshly-accepted TLS connection to the ordinary accept path until the handshake — including client-certificate verification — has fully completed.

**The handshake itself must never block the render thread.** Accept and poll both already run synchronously inline on the single render thread, once per frame — the reason the socket listener already carries a per-frame deadline bounding every other network wait it performs. A blocking `do_handshake()` call has no such bound: a peer that completes the TCP handshake and then stalls or trickles its `ClientHello` would hang that call for as long as it likes, freezing rendering *and* the same-host `AF_UNIX` leg for every Hub, with no credential required — exactly T1’s opportunistic scanner, and exactly the render-loop-freezing denial of service this threat model rules out. Fail closed, not hung.

The implementation must instead drive the TLS handshake **non-blocking, pumped through the existing accept/poll cadence, under a bounded per-connection deadline**, mirroring the existing per-frame deadline pattern rather than inventing a new one:

1. Wrap each newly-accepted `AF_INET`/`AF_INET6` socket in the server’s `ssl.SSLContext` with `do_handshake_on_connect=False`, set it non-blocking, and hold it in a new pending-handshake set keyed by fd — kept separate from the client/reader dicts, so no fd reaches either before its handshake is verified complete. Record a deadline (a small constant, on the order of a few seconds) alongside the pending entry.

2. Each frame, the accept path calls `do_handshake()` once per pending connection. `ssl.SSLWantReadError`/`ssl.SSLWantWriteError` are the expected non-blocking retry signals; any other `ssl.SSLError` (untrusted CA, bad cert, protocol failure) closes the socket and drops it immediately.

3. A pending connection whose deadline has passed is closed and dropped unconditionally, mid-handshake if need be — the fail-closed backstop.

4. **Two distinct gates, not one.** *Gate 1:* once `do_handshake()` returns successfully, the fd leaves the pending-handshake set and enters the ordinary reader set, where it can exchange `ConnectMessage`/`ReadyMessage` like any other connection — TLS-verified, but not `HubId`-verified. *Gate 2:* only once the SAN/`hub_id` cross-check (“Resolving the Trust Fork”) passes, after `ConnectMessage` has arrived, is the connection’s content accepted and its `HubId` entered into `AddressBook`’s live set. A connection sits between the two gates — readable, but not content-trusted — for exactly the span of the connect sequence below; no `SceneMessage` or other content-bearing message is honored from it until Gate 2 passes (Invariant 1, “Invariants”).

This keeps the entire cross-host listener on the same single render thread as everything else in the socket layer — no new thread, no lock, no cross-thread handoff of any render-thread-owned state. A bounded background thread performing accept-plus-handshake off-thread was considered and rejected: it would be the first thread ever introduced into the socket listener’s otherwise single-threaded, lock-free design, and the queue handoff becomes a second interleaving point needing its own correctness argument, for a problem the existing per-frame-budget pattern already solves without one. Minimizing new concurrent machinery is the security argument here, not a style preference: fewer interleavings means less to reason about, model, and get wrong.

The wire protocol itself does not change. A Hub process’s own connection code differs only in which socket family and `ssl` wrapping it uses to reach the Display, not in what it sends once connected.

### Discovery and Connection Lifecycle

**Endpoint discovery is pragmatic, with no registry.** The Hub is the connecting party, and the instruction is not to over-engineer discovery. There is no Hub registry, no broadcast, no service-discovery protocol, and no rendezvous server. A remote Hub’s machine holds a small, per-user config file naming the Display’s `host:port` and the fingerprint of the trust anchor it should trust (“Trust Anchor Providers”) — the network equivalent of the Display’s socket path being one well-known filesystem location per user. Populating that file is part of enrollment (“Authentication and Enrollment”), a one-time, explicit, user-driven step, not a live discovery protocol. If the Display’s reachable address changes (a DHCP lease renews, a public IP rotates), the remote Hub’s config goes stale until updated, or until superseded by whatever stable-addressing mechanism the user already relies on (a static LAN reservation, a VPN mesh, dynamic DNS) — Lux does not attempt to solve address stability itself.

**Who initiates, and why that direction is kept.** The Hub dials the Display in both cases, the same direction the `AF_UNIX` leg already uses. If the Display initiated connections to Hubs instead, it would need to discover Hub endpoints itself — reintroducing the registry excluded above — and it would need Hub-side listeners bound and reachable, multiplying the number of network-facing accept loops from one to one per Hub. Keeping the Display as the sole listener keeps network exposure to exactly one opt-in, authenticated port, everywhere.

**Connect, cross-host:**

1. The Hub opens a TCP connection to the Display’s configured `host:port`.

2. Both sides perform the TLS 1.3 handshake with mutual certificate verification. A connection whose peer cannot present a certificate signed by the trusted CA is rejected at this step — no application byte is ever read from it (T1).

3. Once the handshake completes, the Display sends `ReadyMessage` — the identical first frame the `AF_UNIX` leg sends.

4. The Hub responds with `ConnectMessage(kind="hub", hub_id=...)`, the identical second frame, unchanged.

5. The Display extracts the verified hostname from the peer certificate’s SAN, compares it against the `hostname` half of the self-reported `hub_id`, and rejects (closes the connection, logs server-side) on any mismatch. On a match, `HubId` is verified and enters `AddressBook`’s live set exactly as the same-host case does.

6. From this point forward, everything in “Identity, Addressing, and Multi-Hub Topology”’s model applies identically to this connection and to a same-host one.

**A cross-host connection never declares `kind="test"`.** The test-kind backdoor exists for local development, and its safety rests on the same `0700`-socket trust the rest of the `AF_UNIX` leg relies on. The cross-host listener refuses `kind="test"` outright — closing the connection rather than accepting a read-only backdoor whose entire safety argument does not carry across a network (T6).

**Reconnect.** A dropped TCP connection (network blip, process restart) reconnects through the identical connect sequence above. `hostname` is stable across any reconnect, including a full process restart, because the enrolled certificate lives on disk on the Hub’s machine and does not change between runs. `pid` does not survive a genuine OS process restart — a crash-respawn gets a new pid, a property of `HubId`’s own field choice (“Value Types”), not a defect this design introduces. The same-host-duplicate path already handles it correctly (`pembroke`, `pembroke (2)`, re-eliding once the stale entry is reaped).

**Preemption.** “Identity, Addressing, and Multi-Hub Topology” (Per-Connection Mechanisms the Model Reuses) states the rule: single-owner preemption must key on `HubId` — the value this design guarantees is both verified and hostname-stable across reconnects — never on `ConnectMessage.name`, which stays a human label that several Hub processes may legitimately share. With a single same-host Hub there is only one Hub to preempt; once cross-host makes two independently-legitimate, simultaneously live Hubs possible, name-keyed preemption risks a reconnecting Hub on one machine evicting a live, unrelated Hub on a different machine that happens to share the same declared name. The rule is shared by the addressing model’s per-Hub storage and this design’s connection lifecycle.

**Disconnect.** No new mechanism. A dropped cross-host connection is, from the socket listener’s point of view, an ordinary fd closing — the existing per-fd scene reaping, `AddressBook` live-set removal, and lease sweep apply exactly as “Identity, Addressing, and Multi-Hub Topology” already specifies for the same-host case. Nothing about the TLS layer needs its own teardown path beyond closing the underlying socket, which tears down the TLS session with it.

### Authentication and Enrollment

**The trust anchor is pluggable; the verification rule it feeds is not.** Both providers below produce the identical material “Resolving the Trust Fork” needs: a leaf certificate whose SAN is the enrolled machine’s hostname, chaining to one trust anchor the Display verifies against. What differs is only where that anchor lives and how a Hub gets its leaf. **Provider 1 is the default** for every deployment this design targets, and the rest of this design (the threat model, the invariants, the connect sequence) is specified against it without further qualification. Provider 2 is an optional alternative, detailed in its own subsection below, for an adopter who already operates AWS infrastructure and wants managed issuance and revocation instead of self-managed key custody.

#### Provider 1 (Default): Self-Managed Personal CA

**The trust root is the user, not a service.** The person enrolling a second machine already has authenticated access to both machines — they are not proving their identity to Lux, they are telling Lux “these two machines are both mine.” Enrollment is a manual, explicit, out-of-band act, not a live network protocol Lux implements and must then defend on its own. This mirrors SSH’s own `known_hosts` model more than a corporate PKI’s.

**Mechanism.**

1. **CA creation (once, on the Display’s machine).** The first time cross-host is enabled, the Display generates a small personal Certificate Authority — a private key and self-signed root certificate — stored under `~/.punt-labs/lux/ca/` with the same discipline the socket directory already uses (`0700` directory, `0600` private key). This CA signs only Lux’s own leaf certificates; it is never installed into the OS or browser trust store. The private key should additionally be passphrase-protected at rest, and the CA directory kept out of any dotfile-sync or cloud-backup tool the operator runs elsewhere.

2. **The Display’s own leaf certificate.** The Display issues itself a leaf certificate (SAN = the hostname it will present as) signed by that CA, for the server side of the mTLS handshake.

3. **Per-machine enrollment (once per additional Hub machine).** On the machine that will run a Hub, the operator generates a local keypair and a certificate signing request naming that machine’s own hostname as the SAN. The CSR is signed by the Display’s CA — **the CA’s private key never leaves the Display’s machine.** The signing step is a manual, offline exchange: the operator copies the CSR to the Display however they already move files between their own machines, and copies the signed certificate back.

4. **Result.** Each enrolled machine holds its own private key and a certificate binding it to its own hostname, signed by one shared CA both sides already trust — exactly the material “Resolving the Trust Fork” needs.

**Implementation.** `CertificateAuthority` (`punt_lux/trust/`) implements steps 1–2 above (`create`/`save`/`load`, `issue_leaf` for the same-machine case); `EnrollmentRequest` and `EnrolledIdentity` (`punt_lux/trust/`) implement step 3’s two-machine round trip. Keys are ECDSA P-256 (`cryptography.hazmat.primitives.asymmetric.ec.SECP256R1`), the default curve for TLS leaf and CA material. **Key passphrases.** `KeyPair.to_pem` serializes with `serialization.NoEncryption()`, relying on the `0600` file permission stated above. The target adds passphrase protection in the enrollment command, which collects operator input; the `punt_lux/trust/` value classes have no prompt to collect one from.

A friendlier enrollment flow — a short-lived pairing code exchanged over the LAN, closer to a device-pairing UX — is a real usability improvement over copy/paste CSR signing, but it is its own protocol with its own threat model (a pairing code is a bearer credential with a race between generation and use) and is deliberately out of scope for this design, noted as a rejected alternative rather than a gap.

**Certificate lifetime, expiry, and rotation.** The CA’s self-signed root is issued with a long validity (10 years), regenerated only on a full re-enrollment event, not on a schedule. Each leaf certificate is issued with a much shorter validity (1 year), bounding the damage window of a leaked leaf key without adding the operational cost of a leaked CA key. An expired leaf fails the TLS handshake with a certificate-verification error on both sides — correct, fail-closed behavior, no different in kind from any other handshake rejection. Diagnosis matters: a reconnect loop that treats every connection failure alike makes an expired leaf look identical to “Display unreachable” or “wrong endpoint configured.” The target closes that gap: the Display’s server-side log must record the specific rejection reason (never shown to an unauthenticated peer, to avoid an oracle), and the Hub-side client, which does hold a legitimate identity, should show a distinct, actionable message (“certificate expired — re-enroll this machine”) rather than a generic connection-failure retry loop.

There is no automatic renewal in this design. A leaf’s expiry is a fully manual event — the operator re-runs the enrollment flow for the one affected machine. For a handful of personally-owned machines, a yearly manual touch per machine is a proportionate cost; an automatic-renewal protocol would be new standing machinery to save an operation this design already keeps deliberately rare and manual for every other lifecycle event.

#### Provider 2 (Optional): AWS Private CA (Managed)

**What AWS Private CA is, at design level.** AWS Private CA is a managed private-certificate-authority service: it operates a root and, optionally, subordinate CAs on the operator’s behalf, issues private X.509 certificates, supports CRL and OCSP for revocation, and gates issuance with IAM policy. It is mTLS-compatible in the ordinary sense — a leaf it issues is an X.509 certificate like any other and needs nothing special from Lux’s `ssl.SSLContext` configuration beyond pointing the verification set at its root. This design states AWS Private CA’s capabilities at this level deliberately; it does not pin a specific feature claim beyond what is stated here without independent verification against AWS’s own current documentation before implementation.

**Mechanism.**

1. **CA creation (once, in the operator’s AWS account).** The operator provisions a root, and optionally a subordinate, CA in AWS Private CA under their own AWS account and billing. Lux does not create or manage this AWS resource itself — provisioning is an out-of-band AWS console/CLI/infrastructure-as-code step the operator performs once, the same way Provider 1’s CA creation is a local script the operator runs once, just against a different substrate.

2. **The Display’s own leaf certificate.** The Display requests a leaf certificate from AWS Private CA (SAN = the hostname it presents as) via ACM Private CA issuance, and installs the issued certificate for the server side of the mTLS handshake. The code path that loads a server-side leaf into `ssl.SSLContext` does not change between providers — only where the leaf came from does.

3. **Per-machine enrollment (once per additional Hub machine).** On each machine that will run a Hub, the operator requests a leaf certificate from AWS Private CA naming that machine’s own hostname as the SAN — an ACM Private CA issuance API call, gated by whatever IAM policy the operator attaches to the calling principal, rather than Provider 1’s offline CSR exchange with the Display.

4. **Result.** Identical in shape to Provider 1’s: each enrolled machine holds a private key and a SAN-bound leaf, chaining to one trust anchor — here, AWS Private CA’s root or intermediate — both sides already trust, exactly the material “Resolving the Trust Fork” needs.

**Revocation is the concrete capability difference.** Provider 1 accepts coarse, whole-CA revocation as a proportionate trade-off for a personal, small-N deployment (“Rejected Alternatives”). AWS Private CA supports proper per-certificate revocation via CRL and OCSP: revoking one compromised machine’s leaf does not require regenerating the CA or re-enrolling every other machine. This is not a contradiction of “Rejected Alternatives”’s rejection of “a live CRL/OCSP responder” — that entry rejects *Lux running its own* CRL/OCSP infrastructure as disproportionate for a personal deployment. Provider 2 does not ask Lux to run one; it uses AWS’s already-running one. That is exactly why Provider 2 is scoped to an adopter who already carries an AWS/IAM dependency rather than being the default.

**Cost and dependency, stated plainly.** AWS Private CA is enterprise-tier pricing — see AWS Private CA’s current pricing for figures this design deliberately does not pin, since they are AWS’s to change; at the time of writing the shape is a monthly per-CA charge plus a per-certificate-issued charge. It also adds an AWS account and IAM as a new external dependency Provider 1 has none of. The trade this design states without hedging: Provider 2 buys IAM-gated issuance, proper revocation, and a path that scales cleanly to an organization with many machines and users, at the cost of money and an AWS dependency. It suits an enterprise adopter, not a single user running Lux on a laptop and a home server — which is why Provider 1 stays the default and Provider 2 stays opt-in.

### Rejected Alternatives

- **Distribute the CA’s private key to every machine.** Simpler than CSR signing, but multiplies the number of places the single most sensitive secret in this design lives — every enrolled machine becomes capable of impersonating any Hub, not just itself, failing T3 and T4 more broadly than a leaked leaf key does.

- **A pre-shared/derived token instead of mTLS.** Rejected because it needs TLS added back for confidentiality regardless, at which point mutual TLS supplies both properties from one mechanism, and because a shared token cannot give `HubId.hostname` anything cryptographic to anchor to.

- **Leveraging the org’s ethos/GPG identity infrastructure.** Rejected for a mismatch of what is being identified: ethos identities are bound to a person or agent, while `HubId` needs to identify a machine — the same person’s two laptops need two distinct, independently-revocable identities, not one shared identity authenticating both. Reusing ethos’s GPG keys would either issue one key per machine anyway (a parallel, second PKI with none of this design’s tooling) or authenticate by person and leave machine disambiguation to the unverified `hostname` field again.

- **Revocation via a live CRL/OCSP responder.** Rejected for this deployment’s scale: running a CRL/OCSP responder is heavy infrastructure, for a threat this design already scopes to a handful of machines one person owns. The accepted trade-off instead: revoking one compromised machine means regenerating the CA and re-enrolling every machine, an explicit, bounded, rare, fully manual operator action — not a hidden footgun, because nothing silently trusts a revoked key in the meantime.

**Reconciliation: a managed private CA is not the rejected public CA.** The Transport Specification table, above, rejects a *public*, domain-validated web-PKI CA (Let’s Encrypt-style) for needing public DNS and inbound internet exposure for domain validation — a mismatch with a LAN/VPN-scoped personal tool, not a judgment against managed CAs in general. AWS Private CA (“Provider 2”) is a managed *private* CA: its root is never installed into any browser or OS trust store, it needs no public DNS record and no inbound internet exposure, and it is trusted by Lux the same way Provider 1’s self-signed root is — as an explicitly-configured, non-public trust anchor. It is listed here as a distinction, not a contradiction: this design still rejects the public/web-PKI option; it separately *accepts* a managed private CA as an optional, non-default provider (“Trust Anchor Providers”).

### Invariants

Stated precisely, so the implementation and its tests have a checkable target:

1. **No content before verification.** No `SceneMessage`, callback-menu message, or manifest message is processed from a connection until that connection’s `HubId` has been both transport-verified (TLS handshake with client-cert verification complete) and cross-checked (self-reported `hub_id` hostname matches the certificate SAN).

2. **At most one live connection per `HubId`.** With preemption keyed on `HubId` (above), a second connection presenting the identical verified `HubId` evicts the first, never coexists with it — the same single-owner guarantee DES-068 already established for a single same-host Hub, generalized to N verified Hubs.

3. **Hostname verification is fail-closed.** A SAN/`hub_id` mismatch, an untrusted or expired certificate, or a `kind="test"` declaration on the cross-host listener all result in connection rejection, never a degraded-trust fallback.

4. **The `AF_UNIX` leg’s trust argument is untouched.** Nothing in this design weakens, bypasses, or shares state with the local socket’s `0700`-permission trust boundary.

**All four invariants hold identically under either trust-anchor provider** (“Trust Anchor Providers”). None of the four is stated in terms of who signed a certificate — they are stated in terms of the TLS handshake, the SAN/`hub_id` cross-check, and connection state, all of which are provider-agnostic by construction. An AWS-issued leaf satisfies Invariant 1 and Invariant 3 by the identical verification code path a self-signed leaf does; Invariant 2’s `HubId`-keyed preemption and Invariant 4’s untouched `AF_UNIX` boundary do not reference the certificate provider at all. Only certificate *provenance* and the *enrollment* flow that produced the leaf differ between providers — never the mechanism these invariants govern.

### z-spec Assessment

Invariants 1 and 2 above require z-spec models. They are modeled in `docs/specs/crosshost_connection_lifecycle.tex` and `docs/specs/crosshost_hubid_preemption.tex`, with the coverage audit in `docs/specs/crosshost_transport_coverage.md`:

- **Invariant 1** is a stateful-protocol safety property with a real interleaving. The connection’s own state — TCP connected, TLS handshaking, TLS verified awaiting `ConnectMessage`, identified with `HubId` verified, receiving content — is exactly the shape a z-spec trigger names. The concrete race a model-check should exhibit and then exclude: a non-blocking accept path that adds a socket to the client set before its TLS handshake or its `ConnectMessage` has actually completed, letting a `SceneMessage` arrive against an unverified or not-yet-identified connection.

- **Invariant 2** is a lock/ownership discipline across a reconnect race, with multiple remote Hubs interleaving — the same shape DES-068’s own single-owner preemption already needed a careful sequential argument for, generalized from one Hub to N concurrently-reconnecting Hubs. This is precisely the recurrence signal that calls for a formalized state machine rather than another empirical round.

Invariants 3 and 4 are boundary checks and a non-interference statement, not concurrency properties, and are verified by a rejection-path regression test per threat-model row with a “No” answer under “Without valid credentials” (T1, T3, T4, T6 — T2 and T5 are not rejection tests) and a code-level audit instead. The fidelity requirement: the model for invariant 1 must reproduce the defect when the handshake-before-accept ordering is removed, and the model for invariant 2 must reproduce a double-owner state when preemption is re-keyed incorrectly (kept on `name`, with two same-named-but-different-`HubId` connections both live).

### Reconciliation with Existing Design

DES-086 (scene inspection is a per-connection security boundary) is preserved verbatim, not weakened: it operates on Rung 2 (`ConnectionId`) — a connection reads and writes only content composed on its own `ConnectionId`. This design operates one layer below that: it decides whether a connection is allowed to exist and speak at all, and what `HubId` it is bound to once it does. An authenticated, verified remote Hub gains exactly the same DES-086 scoping a same-host Hub already has.

This design satisfies, point for point, the five requirements “Identity, Addressing, and Multi-Hub Topology” states for the cross-host transport layer: authenticate before content (Invariants, above, and the connect sequence); the addressing layer performs no authentication of its own and trusts `HubId` once delivered; `HubId` stability across reconnects (the hostname-stable/pid-unstable distinction, stated precisely); the transport owns endpoint resolution and connection initiation; and `hub_id` frame ordering (step 4 of the connect sequence).

**Unidentified connections carry no content.** An fd that has sent no `ConnectMessage` has no `HubId`, so a store keyed by `HubId` has nowhere to put its content. On the `AF_UNIX` leg the `0700` permission bounds such an fd to a same-user process; across a network nothing does. **Cross-host requires it**: every content-bearing message handler must reject a message from any fd where `kind_of(fd) is None`, not only one where `kind_of(fd) == "test"`, uniformly across both transports.
