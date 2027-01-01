# Lux Target Topology

**Status:** process and deployment model.

Start with [target.md](./target.md). This document goes deeper on process
roles, connectivity, and replication.

## What This Document Covers

This document answers:

- what the major runtime roles are
- how clients, Hub, and Display talk to each other
- what gets replicated
- what may run on one machine versus different machines

It does not define the UI class hierarchy. That lives in
[ui-model.md](./ui-model.md).

## Topology

```text
clients
  - MCP agents
  - direct apps via client API
  - other front doors
          |
          v
Hub
  - authoritative UI store
  - aggregation point
  - handler execution
  - app-level pub-sub
          |
          | full UI replicas
          v
Display
  - rendering replica
  - input capture
  - remote dispatch back to the Hub
```

The diagram above draws one Hub for clarity. A Display may aggregate
replicas from more than one Hub at once — see
[crosshost.md](./crosshost.md) (DES-089) for how the Display keeps each Hub's content distinct
once more than one is connected.

### Hub-local peripheral composition

Each Hub registers one Display endpoint under the typed
`display/ui-replica` key in `hub/peripherals.py`. `PeripheralRegistry` selects
endpoints and starts/stops their bound workers; it does not route wire messages.
Operations and the replicator resolve the same Display endpoint. Display workers
start replication before liveness and stop liveness before replication,
after expiry and lease sweeps have finished.

There is one endpoint per kind, with no discovery or multi-Display selector.
An audio kind can register a separate contract and lifecycle without
receiving UI scenes or menus. Audio availability cannot make the Display appear
connected or satisfy the exact Display PID/dial restart proof. No audio protocol
or playback daemon is part of this design; vox owns its own playback.

## Clients

The architecture allows multiple front doors into the Hub.

- MCP is one front door.
- A direct application API is another.
- The important thing is the Hub-facing model, not the transport a client used
  to reach it.

Clients do not talk to the Display directly in the canonical model. They talk
to the Hub.

## Agent Or App To Hub

The client-facing leg carries application intent, not rendering commands.

Typical operations on this leg include:

- submit or replace UI
- publish or subscribe to app-level topics
- inspect the live system
- invoke control operations

MCP is one gateway on this leg. A direct client API is another. The Hub-facing
model matters more than which gateway was used.

## Hub

The Hub is the authoritative runtime.

At minimum it aggregates many app/agent UIs for one user. At maximum it can
aggregate many app/agent UIs for many users.

The Hub owns:

- authoritative UI state
- UI ownership
- handler execution
- application-level publish/subscribe
- scene/app aggregation
  - the connection to its configured Display

The Hub may host UIs from:

- long-lived headless applications
- ad hoc agent output
- mixed environments where many independent clients contribute UI

## Display

The Display is a rendering replica.

It holds a full copy of the UI it is rendering. It does not own the real
behavior of that UI. Its job is to:

- render the current copy
- wrap handlers for remote dispatch
- forward interactions to the owning Hub

The Display only needs enough routing information to send interaction messages
back to the Hub that owns the replicated UI.

## Hub To Display

The Hub-to-Display leg carries replicated UI state and inbound user
interactions.

Hub to Display:

- full scene trees
- full-tree replacements
- other replicated UI payloads that preserve Lux element semantics

Display to Hub:

- remote interaction invocations
- user-originated events that the Hub must interpret against authoritative UI

Render calls do **not** cross this boundary. The Hub does not stream ImGui
operations or pixel commands to the Display. Instead, it sends UI state or
serialized Lux element objects; the Display turns that replicated state into
local render calls.

## Replication Model

The Hub sends full UI state to the Display.

The default rule is intentionally simple:

- when a rendered UI changes, the Hub may resend the whole UI for that
  app/scene/display
- the Display replaces its old copy
- the Display renders the new copy on the next frame

There is no requirement for a retained diff protocol between Hub and Display.
That can be added later only if needed.

## Interaction Flow

### Outbound

1. A client submits UI to the Hub.
2. The Hub decodes the UI and every element self-validates. If any element
   reports an error, the Hub returns the collected errors to the client and
   stops — the tree is not installed and nothing is sent to the Display (see
   [element-contract.md](./element-contract.md), [DES-039](../../../DESIGN.md)).
3. The Hub installs the validated UI into `HubDisplay`.
4. The Hub sends a full replica to the Display.
5. The Display stores that replica and wraps handlers for remote dispatch.

### Inbound

1. The user interacts with the Display copy.
2. The wrapped handler emits a remote invocation back to the owning Hub.
3. The Hub resolves the authoritative element.
4. The Hub runs the real handler.
5. If the UI changed, the Hub re-sends the full updated UI.

## Deployment

### C4 container and deployment view

```text
Host A (screen and optionally shells)         Host B (agents and shells)
  Agent / app / CLI                             Agent / app / CLI
     | MCP / REST / WebSocket                      | MCP / REST / WebSocket
  luxd-hub A --- local Unix --- luxd-pty A       luxd-hub B --- local Unix --- luxd-pty B
     |                                             |
     | loopback mTLS: content + terminal           | LAN / private network mTLS:
     v                                             | content + terminal
  luxd-display <-----------------------------------+
```

Each Hub dials the Display on two separate connections: one for content and
interactions, one for terminal bytes. Both use the same mutual TLS path, on
loopback or across hosts. Co-location does not erase the trust boundary.
The Hub's connection to its own `luxd-pty` can be a same-user Unix socket.
Many client processes can use one Hub, and one Display can aggregate many
Hubs, including Hubs on the same host. The service lifecycle guide shows how
to run [a second, isolated foreground Lux](../../service-lifecycle.md#a-second-lux-under-one-account)
with its own home, Display socket, and Hub port. That setup does not add a
second set of managed services under the account; full multi-instance support
remains open ([PL-2858](https://linear.app/punt-labs/issue/PL-2858)).

| Setup | How the Display and Hub meet |
| --- | --- |
| [One host](../../setup-one-host.md) | A matching installer provisions loopback trust with `lux-trust local`. The legacy published installer uses the Unix socket. |
| [LAN with SSH](../../setup-lan-ssh.md) | Pair with `lux-trust accept` and `join`. SSH can run the setup command or explicitly install Lux on a clean host; Lux traffic then goes directly over mTLS. The guide also covers the published SSH socket tunnel, a separate legacy path. |
| [Tailscale with SSH or console](../../setup-tailscale.md) | Pair the same way over a reachable private address. Tailscale provides reachability, not Lux enrollment. |

A Room is a logical Display workspace, not a host, endpoint, or trust
boundary. It can show local and remote terminals side by side. The Display
owns Room names, layout and frame placement (DES-144 through DES-147,
[ADR-0010](../../adr/0010-rooms-and-terminal-names.md)); the Hub does not
track Rooms in the current implementation. The separate
[Room placement and access specification](../../specs/room_access.tex)
defines the target behavior for client membership, window placement, and
the shared blackboard. The [Room mesh design](room-mesh.md) defines how
consenting Hubs discover and communicate with peers. Neither describes
shipped Room sharing.

## Design Constraints

- The Hub is authoritative.
- Clients target the Hub, not the Display.
- The Display is a full replica, not an incremental state owner.
- Full-tree resend is acceptable until proven otherwise.
- A single Hub may aggregate many independent clients.
- A Display may aggregate many Hubs; see [crosshost.md](./crosshost.md)
  for how content from each stays distinct.

## Related Target Docs

- [target.md](./target.md)
- [ui-model.md](./ui-model.md)
- [element-contract.md](./element-contract.md)
- [introspection-api.md](./introspection-api.md)
- [crosshost.md](./crosshost.md) — identity ladder, multi-Hub aggregation,
  and cross-host transport and trust (DES-089, DES-090, DES-100); what is
  built today is in [system.tex](../system.tex)
- Malformed UI is rejected at the Hub, before install and before replication;
  an invalid tree never becomes authoritative and never crosses to the Display.
