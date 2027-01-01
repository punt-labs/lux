# Room sharing between Hubs

[DES-182](../../../DESIGN.md#des-182-hubs-share-room-notes-directly-after-the-display-introduces-them)
records Jim's decision and the discovery suggestion. This is the target
protocol for Room transport (PL-2882). The limits below are initial design
choices, pending measurements with isolated Hubs.

## Introductions survive Display closure

Peering defaults off. Opting in for a layout permits **every participating
Hub to store every Room's notes in that layout**, including historical
notes. Rooms organize collaboration within one user's trusted machines.
Each Hub enforces Room access for its clients. No additional prompts.

1. The Display persists a unique layout ID and stable Room IDs. Reusing a
   number or name never reuses history. Keep empty Rooms with notes. Scope
   every store, roster, session, request and message to its layout. Reject
   mismatches before looking up data. Never combine layouts, even when
   Room IDs match. Changing layouts retires all work for the previous one.
2. Each participating Hub advertises its consent, persistent store ID,
   certified hostname and reachable private endpoint over its authenticated
   Display connection. The Display verifies enrollment, hostname and layout.
   Pin each store to its enrolled host. Reject conflicting registrations.
   Each Hub instance serves exactly one persistent mesh store. Give each
   instance its own roster entry, state directory and listening endpoint.
   The certificate authenticates the host, which vouches for each instance's
   pinned store ID. Sharing a DNS name never combines roster entries.
3. In versioned responses, the authenticated Display returns the complete
   consenting roster for that layout, including offline members. Send changes
   to all participants and repeat on reconnect. Persist a monotonically
   increasing revision per layout across Display restarts. Each Hub atomically
   caches the last validated complete roster with its revision and Display
   trust identity. Ignore older revisions and identical repeats. Reject
   divergent equal revisions, incomplete pages and unsolicited authorities.
   Never learn peers from other peers. Without trusted introductions, serve
   local data only. Require a compatible Display protocol for discovery.
4. Display closure, peer silence and presence expiry never withdraw consent.
   Resume from the trusted cache after restart without contacting the Display.
   Explicit removal advances the roster revision and records a withdrawal.
   On learning it, cancel that peer's work and refuse its connections both
   ways. Retain committed notes. Never reintroduce a removed store from stale
   advertisements; require fresh explicit consent after withdrawal. Locally
   disabling sharing takes effect immediately, even offline. Persist and
   deliver the withdrawal when the Display returns. Remote enforcement waits
   for knowledge of removal. Prior replicas cannot be recalled.

## One authenticated link per pair of Hub instances

Use the persistent `hub_instance_id` as the store ID. [HubInstance](../../../src/punt_lux/hub/hub_instance.py)
keeps it in `hub-instance-id` in the instance's state directory. The
[Display handshake](../../../src/punt_lux/hub/handshake_connector.py)
sends it separately from `HubId`, which contains the hostname and process
ID. A restart keeps the store ID even when the process ID changes. Refuse
mesh participation with a missing, invalid or duplicate store ID.

Each participating instance binds one private listener. Reject public and
wildcard addresses. Loopback is for co-located peers. Within a layout,
key a link by the unordered pair of store IDs. Compare the two decoded
16-byte IDs in unsigned lexicographic order. Only the lower ID dials the
higher ID's advertised endpoint. Reject reversed dials, self-connections
and a second live session for the same pair. Never deduplicate by hostname.

For example, instances A and C share one DNS host but listen on different
ports. B runs elsewhere. With store IDs A < B < C, A dials B and C, and B
dials C. The three links include two independent connections between the
same two machines. A blocked pair remains visibly disconnected even if
both instances reach the third.

Use native mutual TLS 1.3 and the configured private CA only, including
on loopback. Require valid chains, time windows, local key protection and
both client and server authentication usages. Verify exactly one DNS
subject alternative name against the pinned hostname and declared name
on both ends. No wildcard, common-name fallback, public roots, plaintext
or test traffic. Verify the DNS name even when dialing a private IP.
The [Go issuer](../../../packages/lux-trust/internal/enroll/certificates.go) and
[Python issuer](../../../src/punt_lux/trust/certificate_authority.py)
specify both roles. Reissue client-only credentials through existing
enrollment before enabling peering. Never transfer private keys.

After TLS, exchange a versioned Room hello with layout, host, local and
expected remote store IDs, roster revision and fresh session nonce. Verify
both identities against the local roster before accepting content. Require
matching pair bindings; an unrelated roster addition need not break a pair.
Abort on incompatible versions or stale bindings. Bind work to the current
consent, trust and connection generations. Recheck before commit or delivery.

On credential expiry or trust change, close affected active links, cancel
pending work and invalidate affected introductions. A changed trust anchor
or Display identity requires fresh trusted introductions. Reload credentials
and policy on every retry. Fail closed on invalid material, explain the
remedy locally and continue local work. Keep the loopback client API,
Display scenes and terminal streams on their own connections and queues.

Persist intent separately from reachability. Retry bind and dial indefinitely
with jittered exponential backoff capped at 30 seconds. Disable closes the
listener and all links, cancels retries and rejects late completions.
Persist a separate withdrawal marker before replacing saved intent. Attempt
both writes independently. At startup either withdrawal wins over cached
consent. Missing, corrupt or unreadable intent fails closed. Clear a marker
only after saving a newer explicit opt-in. Retry failed saves and warn if
neither write succeeds: a restart may restore the earlier choice until
storage recovers. Never replay a launch, click, keystroke or uncertain request.

## Pairwise repair of immutable notes

At append, recheck the local writer's placement. Atomically commit the
origin store ID, increasing sequence and row. The first two form the entry
ID. Retain layout, Room, sole author (origin and client process lifetime),
kind, payload, timestamp and optional parent. Retries keep the ID. A
correction is another row. Nobody edits or deletes a row. Order by time,
then ID. The board grows independently of any general operation log.

Each pair compares two sets in each direction: the origin's own rows and
the receiver's copies of that origin. Never relay a third Hub's rows.
Run on connect, change and periodically. For each snapshot round:

1. Exchange paged inventories per Room and origin. Include sorted ranges
   actually held and every ID's SHA-256 digest over the complete immutable
   row encoded as RFC 8785 canonical JSON. Validate that representation at
   append and receipt. Compare IDs across Rooms within the layout too.
   `{1,3}` lacks `2` relative to `{1,2,3}` despite equal maxima. A sequence
   belonging to another Room creates no gap here.
2. Request missing rows directly from their origin. Verify origin, ID,
   Room and digest. Merge by set union and acknowledge only durable commits.
   Identical redelivery has no effect. Conflicting reuse or a replica row
   missing at its origin blocks completion. Preserve evidence, expose a
   conflict and never overwrite, silently discard or vote on content.
3. Confirm matching inventories both ways for the same round after repair.
   Repeat if writes intervened. A second split invalidates the round.
   Restart from committed rows. Continuous writes can prolong catch-up.

After origin loss, stop writes under that identity. An administrator must
restore the historical store from verified backups or explicitly reconciled
replicas, including authors, IDs and a proven safe sequence floor. Fence the
old writer before resuming. If continuity cannot be established, use a fresh
store ID for new writes. Mark missing history incomplete until explicitly
restored. Never silently adopt a replica as origin. A removed origin's
retained notes are local history; report unavailable historical coverage
separately from connectivity to current members.

Show **Disconnected — updates may be missing** inline and in read results
while any expected peer is unreachable. Show **Catching up** during repair.
Expose each peer's status and conflicts even during other outages. Show
**Connected** only after all expected pairs at this Hub confirm repair
without unresolved conflicts. This describes the last comparison. It gives
no guarantee of simultaneous global freshness. With no peers show local
coverage. Both sides keep reading, writing and moving locally during splits.
Preserve notes accepted under stale membership in their original Room.

## Presence and public reads

Presence is transient. Scope participants by source Hub and client lifetime.
Use one increasing sequence per source session for changes and snapshots.
Send moves and withdrawals immediately and a complete snapshot every ten
seconds. Stage pages at one sequence. Never install an older snapshot over
a newer change. On a gap, request a fresh snapshot; apply later contiguous
changes after its cut or resnapshot. Ignore repeats and old sessions.
Expire each unrefreshed participant after 30 seconds by local monotonic time.
Clear on restart or removal. Presence grants no access and never deletes notes.

Derive membership from the caller's local placement. Only user actions move
existing assignments. Apply the latest known placement before serving work.
Once departure is known, deny old-Room access. Enforce identical rules
through MCP, REST, CLI, Python and applets.

For `frame_ls`, query peers directly and combine authorized results. Route
`frame_inspect` only to the owning Hub by scoped ID and frame lifetime.
Include minimized outputs, title, minimized state and provenance from the
publisher's context. Inspection adds ordered scenes and public JSON values.
Exclude secrets, callbacks, private handler state and update tokens. Never
persist trees as notes, request screenshots or confer edit rights.

Bind a fresh request ID to the session, caller lifetime, Room and placement
generation. The owner rechecks frame lifetime and placement at release.
The caller's Hub rechecks membership and known frame invalidations at
delivery. Cancel on departure, movement, replacement, expiry or disconnect,
including leave-and-return. Reject late replies. Checks use local knowledge;
an unseen remote move cannot revoke bytes already released. Give identical
responses for absent, foreign and unplaced frames. Report incomplete
coverage independently of frame existence on missing, busy or timed-out
peers. Retire only the timed-out read (DES-107 §3, DES-177).

## Resource limits

- Per Hub: four concurrent handshakes, each with five seconds total from
  accept or dial through TLS and hello. Cap the roster at 64 Hubs. Reject
  excess explicitly without silently truncating it.
- Length-prefixed messages: 256 KiB and 128 items per page. Validate before
  allocating. Allow four outstanding pages per direction and eight pending
  reads per peer. Allow 15 seconds for admission including queue time.
- Cap queued and partially assembled application data together at 16 MiB
  per peer and 64 MiB per Hub across both directions. Reserve one eighth
  for control and presence. Count staging and decoded buffers. Stream
  inventories. Limit each canonical board row to 4 MiB at local admission
  and receipt. Report incompatible historical data and block completion.
- Transfer large rows and read replies as numbered chunks of at most
  64 KiB. Use a 60-second absolute deadline per partial chunk and a
  60-second idle limit between chunks. Reduce chunk size on timeout.
  Require contiguous offsets, positive progress and a declared total.
  Reject excess bytes. Discard unfinished assemblies on timeout, cancellation
  or disconnect. A progressing row may take more than 60 seconds overall.
- Public replies use the local inspection size policy, independent of the
  board row limit. Page larger results against one immutable frame version,
  including images over 4 MiB. Recheck authorization for every page and
  final delivery. Never expose an incomplete tree. Bound each page request
  by its admission and chunk deadlines. Reject stale continuations.
- Apply backpressure or refuse busy without stalling local work. Use native
  keepalive and a 31-second link progress budget (DES-176). A partial object
  deadline or caller timeout alone does not retire a healthy link.

## Acceptance evidence required before shipping

Use the [Room models](https://github.com/punt-labs/lux/tree/aae9ffecd4378110527c66ccd82603b53a3bba94/docs/specs)
for access, requests, inspection, row ownership and board repair. They
abstract network scheduling and disk transactions. Model session replacement,
roster removal and repair completion with deadlock and damaged-variant checks.
Run only isolated fixtures:

- **Peer link (PL-2885):** introduce three real Hubs through an authenticated
  Display. Put A and C on the same DNS host with independent state directories
  and endpoints. Verify A → B, A → C and B → C for ordered IDs A < B < C.
  Reject a duplicate A → B without disturbing B → C or A → C.
  Close the Display, restart all Hubs and reconnect from cache. Exercise stale
  rosters, removal versus silence, opt-out races, separate layouts, wrong
  host or store, expiry, rotation, stalled hello, trickling chunks and
  aggregate limits. Verify scene and terminal independence. Repeat with
  two Hubs on one host. Restart after each individual opt-out write fails.
- **Reconciliation (PL-2887):** with no Display, split A from B while C
  reaches both. Verify C never relays B's rows to A. Write on all three,
  use two authors on A, move one, restart mid-repair, reorder and duplicate
  rows, split again and heal. Assert identical stable order, authors and
  contents. Inject holes, digest conflicts and origin loss. Require visible
  failure until restoration. Race snapshots against withdrawals and expiry.
  Transfer a 4 MiB note at 32 KiB/s and verify eventual completion.
- **Inspection (PL-2896):** repeat through API and Display. Check partial
  coverage, minimized frames, provenance, redaction, move during delivery,
  leave-and-return, reused IDs, a 5 MiB image, cancellation between pages
  and zero screenshot calls for structured reads.
