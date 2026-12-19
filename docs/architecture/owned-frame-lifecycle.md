# Owner-ended frames: Lux owns the window lifecycle

Design for PL-2244. Status: proposed, awaiting the operator's ruling on the
questions at the end. Model: `docs/frame-visibility-lifecycle.tex`, section
"What Lux Owns for an Owner-Ended Frame".

## The ruling

An application that shows an owner-ended frame (`end_action="owner"`,
`lifetime="owned"`) does three things. It shows the frame when the user asks.
It pushes updates. It stops when Lux says the user ended it. Every other rule
about the frame's life belongs to Lux: the Hub, and the client library every
application links.

Vox's own model of this lifecycle found fifteen places where the application
had to know something Lux knows better. This design moves each of them into
Lux and checks the result with a model.

## What exists today

Three facts about the code decide what is new.

- The Hub numbers each showing of a frame id. The number is a boot id plus a
  counter per frame id, and nothing but a Hub restart resets it
  (`hub/frame_generations.py`). So an owner never has to number a showing.
- The owner's end handling lives in the client library, not in the
  application (`client/end_server.py`). The library skips an end when it holds
  a later showing, runs the handler for each owed end, and acknowledges only
  after the handler returned.
- The handshake reply (`ReadyFrame`, on the Hub/owner listen leg) carries only
  the owed ends. It does not say which frames the Hub kept for this owner. A
  show that the owner stopped waiting for has no way to report what became of
  it. An update refusal reaches the owner as `rejected` with a sentence
  (`operations/scenes.py`).
- The Display wire has its own version, `PROTOCOL_VERSION` in
  `wire/model/messages/lifecycle.py` (0.8 today), which PL-2239 is moving to
  0.9. Nothing in this design touches the Display wire.

## What Lux does for each rule

Each rule has a transition in the model, an invariant, and a variant of the
model with the rule removed that reaches a bad state. Section references are
to the model.

### 1. Stale ends

Lux never delivers an end for an older showing once a newer one exists.

- When the Hub shows a frame id again, it drops every owed end it holds for
  older showings of that id (invariant 19). Today the Hub drops an owed end
  only when the owner acknowledges it, so a notice can outlive a re-show.
- An end owed across an outage is listed in the next handshake, run once,
  and acknowledged (invariants 11, 14 and 24). "Once" means once per owner
  process: the library remembers which ends it has run, and acknowledges a
  repeat without running the handler (`HandleDup`). A restarted owner has no
  such memory and may run the handler again, so a handler must stay
  idempotent.
- The library skips an end it holds a later showing for (unchanged).
- The library's memory of ends it has run (`ran`) is per owner process and is
  cleared when the Hub restarts. A generation names a boot (boot id plus a
  counter), so a notice from a new boot is a different notice even when its
  counter matches an old one. In the implementation the memory is keyed by the
  whole generation, boot id included, so clearing it on a Hub restart is a
  shortcut that stays correct, not a rule the design depends on.

### 2. Restarts

When an owner restarts and Lux kept its frame, the new owner learns the frame
exists, and its updates land there.

- The handshake reply gains `kept_frames`: for each frame the Hub kept for
  this owner, the frame id, the live generation and the scene ids. The library
  adopts them (`Adopt`) before it calls `on_connect`, so the owner holds the
  frame when it starts to run (invariant 22).
- The owner does not number showings. Its generation is the Hub's: it adopts
  the live one from `kept_frames`, and an owed end carries its own. The Hub's
  counter is never lowered while it runs (invariant 20), so a number an owed
  end carries is never reissued.

### 3. Install outcomes

A show that timed out or was cancelled is either applied or dropped, and the
owner learns which. It is never applied late.

- The owner's show carries a request id. The library numbers it. The id is a
  pair: a nonce that names the owner process (a random value the library draws
  at start) and a counter that process increments. The nonce is needed because
  an owner that restarts keeps its connection identity (DES-114 decision 4)
  and restarts its counter. With the counter alone, the new process's request 1
  would find the recorded outcome of the old process's request 1 and be told
  the wrong thing. The Hub looks an outcome up by the whole pair, and when the
  same identity completes a handshake with a different nonce it evicts every
  outcome recorded under the old one. The model variant
  `request_id_no_nonce_buggy` removes both and reaches a request waiting at
  the Hub beside a record that answers a different request (invariant 21).
- If the owner stops waiting, the library asks the Hub
  `show_outcome(request_id)` (`Resolve`).
- If the Hub is still holding the request, it drops it and answers dropped.
  The answer is final: the Hub never applies a request it has answered dropped
  (invariant 21). If the Hub has recorded the outcome, it answers applied
  (with the generation) or dropped from the record.
- **Retention.** The Hub keeps an unread outcome until the first of: the owner
  reads it (in the show's reply or from `show_outcome`); the same identity
  handshakes with a different nonce; the identity holds more than 64 unread
  outcomes (the oldest goes); one hour after it was recorded. These bounds
  are a proposal; the model fixes only that eviction may happen at any time
  (`EvictOutcome`).
- **Unknown, never dropped.** A request id with no record is answered
  `unknown`, not `dropped`. The Hub cannot tell an outcome it evicted from a
  request it never saw, and calling the first "dropped" would tell an owner
  that a frame the Hub applied was never shown. `unknown` carries the owner's
  kept-frame list, read under the same hold of the store lock, and the Hub
  writes the id as a tombstone so a request that arrives later with that id
  is refused. The library reconciles against the list: a frame in it was
  applied; a frame not in it was dropped, or applied and since ended, in which
  case the end reaches the owner as an owed end (`ResolveUnknown`). The
  argument that a frame in the list was applied (the Hub refuses to apply a
  request it answered unknown, so anything kept was applied before) is not
  modelled: the model has no tombstone and no request in transit, and
  `ResolveUnknown` adopts every frame in the list. The model
  variant `unknown_means_dropped_buggy` answers dropped and reaches an owner
  that holds no frame the Hub holds for it. Invariant 21 now says so
  directly: no owner is told dropped for a frame the Hub holds for it.
- **Tombstones are not outcomes.** A tombstone written for an unknown id is
  not under the 64-record or one-hour bounds. It lives as long as its nonce:
  it is dropped when the same identity handshakes with a different nonce, or
  when the identity's reconnect grace expires, whichever comes first. An old
  process's tombstones cannot refuse a new process's requests, because the
  pair differs, and a tombstone cannot be evicted while its process could
  still send the request it refuses. The model does not carry the tombstone as
  a component; it carries the property, that no show is applied after its
  owner was told otherwise (invariant 21). The model also has no request in
  transit, because `SendShow` puts the request at the Hub at once, so
  invariant 21 does not cover a late arrival. Whether a tombstone refuses one
  is a property of the Hub's store, tested there, and not shown by the model.
- **The kept-frame list is coarse.** `unknown` reconciles against the whole
  list, not the frame the show was for, so it cannot tell a frame placed by
  this show from one placed by an earlier showing of the same id. The
  library's buffer covers part of the difference. It holds what the
  application pushed while the leg was down or after the Hub refused it; the
  show's own scene does not enter the buffer, because a show is a request with
  its own outcome and not a push. So when the application has pushed nothing
  since, there is nothing to replay and the frame keeps the content the earlier
  showing placed there. When it has pushed, the replay applies (the
  push-number rule of rule 5 makes it apply, whatever process the Hub's number
  belongs to) and the content is the application's latest. This paragraph is
  not verified by the model: the model has one showing per frame id for each
  run of the owner, and no operation answers `unknown` for a frame from an
  earlier showing while a later one stands. It is stated, not shown.
- **One show outstanding per owner is a bound of the model, not of the
  library.** The model's `showReq` and `pendOwn` are partial functions from
  the owner. The library may have several shows outstanding for one identity.
  Nothing above depends on the bound, but the model does not show that it does
  not matter; it is a stated limitation.
- A show from an owner with no live listen leg is refused at once and
  recorded dropped (`push_required`, as DES-109 decision 3 already requires),
  not queued for the handshake (`RefuseNoLeg`). A queued request could be
  applied after the owner had given up on it.
- The Hub takes the store lock to process a request, so a drop and an apply
  cannot interleave.
- `show_outcome` is made over the owner's listen leg, so it needs the leg. An
  owner that stopped waiting while its leg was down asks when the leg is back.
  If the leg stays down past the grace period, the Hub removes the owner's
  frames, and the request it was holding is lost with the leg, so it can never
  be applied late.

### 4. Refusals

A refusal says plainly which of two things happened.

- `not_found`: the scene is gone. The user ended it, the grace period ran out,
  or Lux restarted. The library tells the application to stop updating it.
- `rejected`, with `retryable` set as today: the update was refused and the
  frame is still shown. The application keeps the frame, and its next update
  goes there.

The Hub chooses the code from its own store, not from the cause of the
refusal. An application told `not_found` for a frame that is still shown
would stop updating a window the user can see, which is what vox's rule 4
forbids (invariant 22 catches the variant that does this).

### 5. Reconnects

After an outage, a frame that is still shown is brought up to date without
waiting for the application's next change.

- The client library sees every push the application makes, including the
  ones that fail while the leg is down and the ones the Hub refuses. It keeps
  the latest scene the application attempted for each frame that the Hub has
  not applied (`unsent` in the model). The application writes no code for
  this: the buffer is the library's.
- After the handshake the library adopts the kept frames, then sends each
  buffered scene, then calls `on_connect` (invariant 23). A handshake does not
  complete while the buffer holds a scene for one of the owner's frames
  (`reconnect_waits_buggy`). A push that is buffered because the leg was down,
  or because the Hub refused it while the frame stayed shown, is sent by the
  same replay.
- **A newer push wins.** The library numbers every push (one counter for
  each owner process, so a number is per owner process, not per frame; the two
  coincide only when the owner owns one frame, as in the one-frame run) and the
  Hub applies a push only if its number is newer than the one it holds for the
  frame, so a replay that arrives after a newer push the Hub applied is a
  no-op. In the model, a replay in flight is `replaying`; an applied push made
  while one is in flight marks it `newer`, and the replay's arrival then
  changes nothing. The variant `replay_overwrites_buggy` lets it overwrite and
  reaches a frame whose Hub content is older than the application's with
  nothing in the buffer. `push_not_buffered_buggy` and
  `refusal_not_buffered_buggy` drop the buffer entry and are caught by the same
  invariant.
- **A newer push that reached nobody is not a newer push.** A push made while
  a replay is in flight, that was buffered because the leg was down or refused
  while the frame stayed shown, has not reached the Hub. The replay is then
  applied, and the held number is set to the library's latest; the buffer
  keeps the newer scene, and the frame stays unsent and stale until the next
  replay. In the model this is `newbuf`, distinct from `newer`. Treating it as
  `newer` clears the foreign mark and leaves the held number at the earlier
  process's value, and a later push is lost; the variant
  `replay_buffered_newer_keeps_number_buggy` reaches it (invariant 28). Test:
  `tests/hub/test_push_numbers.py::test_replay_applied_behind_a_buffered_newer_push_sets_the_held_number`.
- **Push numbers are scoped by the process nonce.** A restarted owner keeps
  its identity but restarts its counter at 0, so its first push is number 1
  while the Hub still holds number 2 from the old process. Comparing numbers
  alone drops every push of the new process until its counter passes 2,
  silently, and each push looks fine to the application. The Hub therefore
  compares the pair (nonce, number): a push under a different nonce from the
  one it holds applies, whatever its number, and replaces the held pair. The
  Hub also resets the held number when the frame is shown again, because a new
  showing starts a new run of numbers. The model has `libNo` (the library's
  last number for each owner process), `hubNo` (the number the Hub holds for a
  frame) and `foreign` (frames whose held number belongs to an earlier
  process); the ghost `vLostPush` is written when a push is dropped as not
  newer. The variant `push_number_survives_restart_buggy` compares numbers
  alone and reaches the lost push (invariant 28). Test:
  `tests/hub/test_push_numbers.py::test_restarted_owner_first_push_applies_when_hub_holds_older_process_number`.
  The model's numbers run 0 to 3, so an owner process makes at most three
  pushes in the model; that is a bound of the model, not of the library.
- **A refused replay does not wedge the handshake.** If the Hub refuses a
  buffered scene (`rejected`: the frame is shown, the scene is not accepted),
  the refusal says whether it is retryable. A refusal that is not retryable
  clears the entry from the buffer and the handshake completes
  (`ReplayRefused`). A retryable refusal leaves the entry buffered and the
  handshake still completes: the frame is parked, is not sent again on this
  connection, and is retried on the owner's next reconnect (`ReplayParked`).
  A later push by the application is buffered and replayed as usual in both
  cases. Without the rule `on_connect` would wait for a buffer that can never
  be sent. If the application pushed again since the replay was sent and that
  push did not reach the Hub, the newer scene is in the buffer and stays.
  Clearing permits one state worth naming: the Hub's content is older than the
  application's, and the buffer is empty; the application's next push puts the
  frame right. Parking permits the same with the buffer not empty. The variant
  `replay_refusal_kept_buggy` keeps the refused entry after a non-retryable
  refusal and writes `vRefusedStuck` (invariant 29). The retryable branch has
  no variant of its own, because nothing in its effects breaks an invariant
  the model states; the script shows instead that a ready owner holding a
  parked frame is reachable. Invariant 29's ghost covers the non-retryable
  branch only; the parked branch is covered by the guard of `OnConnect`, which
  lets the handshake complete with a parked frame in the buffer, and by that
  reachability goal. No goal says a parked frame is eventually retried. Two
  limits: a parked frame is retried only on a reconnect, so with the leg up
  the Hub's content stays behind until the owner reconnects or the application
  pushes again; and `parked ⊆ unsent` is not an invariant, because a frame can
  be parked after an applied update emptied its buffer entry while the replay
  was in flight. The model's `stale` means "the library owes the Hub this
  scene", not "the Hub's content is behind": a non-retryable refusal and a
  `scene_gone` refusal untrack the frame, because the library has nothing left
  to do for it, and the application's next push starts a new run. Tests:
  `tests/client/test_owner_handshake.py::test_permanently_refused_buffered_scene_is_cleared_and_on_connect_runs`
  and
  `tests/client/test_owner_handshake.py::test_retryably_refused_buffered_scene_stays_buffered_and_on_connect_runs`.
- A restarted owner has no buffer: it lived in the owner process. It adopts
  the frame the Hub kept, with the content the Hub holds, and the
  application's next push goes there. This is the one case where the Hub's
  content can be older than the application's with nothing to replay; the
  model clears `stale` on an owner restart to say so. It is a consequence of
  "apps only push content": if the application wanted the new process to
  refresh its frame at start-up it would have to push, which is the app's
  business. It is the operator's decision whether Lux should do more (see
  question 1).

### 6. Docked frames

A menu click on a docked frame brings it up. This works today (`Raise` is
enabled from either visibility) and the model keeps it as a replay. An update
never undocks a frame: `UpdateOk` and the reconnect refresh leave visibility
alone (invariant 3, with the variant `update_undocks_buggy`).

### 7. Lux restarts

A Hub restart brings back no owned frame by itself. The Hub starts empty with
a new boot id. A frame exists again only through a show the owner sends after
its next handshake (invariant 25). An owner that held a frame learns on its
next update that the scene is gone (`not_found`).

## Wire and API changes

These are changes for a later implementation mission. The model fixes their
shape; it does not fix their spelling. Every one of them is on the Hub/owner
listen leg and the REST and MCP doors that show frames. None is on the
Display wire.

| Change | Where | Why |
|---|---|---|
| `ReadyFrame.kept_frames`: tuple of frame id, live generation, scene ids; optional, default empty | `wire/model/messages/listen.py` | rule 2 |
| Show request carries `request_id` (process nonce plus counter); show reply names the outcome | `FrameSpec` path, `SceneShown` | rule 3 |
| `show_outcome(request_id)` returns applied (with generation), dropped, or unknown with the kept-frame list; drops a request still waiting; the Hub keeps unread outcomes under the retention rule above | new operation in `operations/` and the four doors | rule 3 |
| Update refusal: `not_found` when the scene is absent, `rejected` otherwise (see below) | `operations/scenes.py` | rule 4 |
| Every push carries a number from a counter per owner process, which the library assigns, and the owner process's nonce; the Hub applies a push if its nonce differs from the held one or its number is newer, and resets the held number when the frame is shown again | `FrameSpec` path, `operations/scenes.py` | rule 5, newer push wins, restart |
| The library stamps each scene it sends for an owned frame: a show (an id the owner can ask `show_outcome` about, which the library does itself when a show gets no reply) for a frame the owner does not hold, a numbered push for one it holds; both share one process nonce. A numbered push into a frame that holds no content is refused `not_found` and opens nothing, so a replay or a late push never reopens a frame the user ended or one a restart lost; the library then stops holding the frame, and drops the buffered push when it runs the frame's end | `client/`, `hub/` | rules 3, 5, 7 |
| The library's buffer of the latest attempted scene per frame, replayed after adoption; a replay refused as `rejected` is cleared from the buffer, or, when the refusal is retryable, stays buffered for the next reconnect | `client/` | rule 5 |
| Hub drops owed ends for a frame id when it shows it again | `hub/owner_ends.py` | rule 1 |

All the new wire fields are optional with defaults. An old library that does
not send a `request_id` or a push number gets today's behaviour; an old Hub that
does not send `kept_frames` leaves the new library with nothing to adopt. So
these changes are backward compatible on the listen leg, and nothing moves a
version number. `PROTOCOL_VERSION` (`wire/model/messages/lifecycle.py`) is the
Display wire's ready version, which PL-2239 is moving to 0.9; this design does
not touch it.

**The refusal change alters today's contract.** The update path returns
`rejected` with a sentence for an absent scene, and its existing callers may
branch on that code. After this change an absent scene is `not_found`, and
`rejected` means "refused, still shown". A caller that treated `rejected` as
"scene gone" will now keep updating a scene that is gone, and one that treated
`rejected` as retryable will now see `not_found`. The implementation mission
must grep the callers (vox among them) and change them in the same release.
This is operator question 4.

The application's `on_connect` no longer restores content. It receives the
kept frames and, for frames the Hub did not keep, does nothing until the user
asks. This is the one change that breaks an existing owner (vox's
`on_connect` reinstalls the music scene unconditionally today; DES-109 work
unit 4 already required it to skip an ended frame).

## One Lux test per rule

Each test fails on the unfixed code and names the rule. Names are proposals.

| Rule | Test |
|---|---|
| Stale ends | `tests/hub/test_owed_ends.py::test_reshow_drops_owed_end_of_older_showing` |
| Owed end, once | `tests/client/test_end_server.py::test_owed_end_runs_once_per_process_and_is_acknowledged_again` |
| Restart adopts | `tests/client/test_owner_handshake.py::test_restarted_owner_adopts_kept_frame_before_on_connect` |
| Generation continues | `tests/hub/test_frame_generations.py::test_generation_never_lowered_after_frame_removal` |
| Install outcome | `tests/hub/test_show_outcome.py::test_timed_out_show_is_dropped_and_never_applied_late` |
| Install applied | `tests/hub/test_show_outcome.py::test_timed_out_show_already_applied_reports_applied_with_generation` |
| Request id nonce | `tests/hub/test_show_outcome.py::test_restarted_owner_request_one_does_not_read_old_process_outcome` |
| Unknown, not dropped | `tests/hub/test_show_outcome.py::test_evicted_outcome_answers_unknown_with_kept_frames_never_dropped` |
| Refusal codes | `tests/operations/test_update_refusals.py::test_absent_scene_is_not_found_and_refused_update_of_shown_frame_is_rejected` |
| Reconnect replay | `tests/client/test_owner_handshake.py::test_reconnect_replays_latest_attempted_scene_without_app_change` |
| Push number, restart | `tests/hub/test_push_numbers.py::test_restarted_owner_first_push_applies_when_hub_holds_older_process_number` (the Hub holds (nonce A, 2); a push (nonce B, 1) applies; the same push compared by number alone is dropped) |
| Push number, re-show | `tests/hub/test_push_numbers.py::test_reshowing_a_frame_resets_the_held_push_number` |
| Refused replay | `tests/client/test_owner_handshake.py::test_permanently_refused_buffered_scene_is_cleared_and_on_connect_runs` |
| Retryable refusal | `tests/client/test_owner_handshake.py::test_retryably_refused_buffered_scene_stays_buffered_and_on_connect_runs` |
| Replay behind a buffered newer push | `tests/hub/test_push_numbers.py::test_replay_applied_behind_a_buffered_newer_push_sets_the_held_number` |
| Newer push wins | `tests/client/test_frame_buffer.py::test_replay_arriving_after_newer_push_does_not_overwrite_it` |
| Docked frames | `tests/display/test_frame_commands.py::test_menu_click_raises_docked_frame` and `test_update_keeps_docked_frame_docked` |
| Hub restart | `tests/hub/test_owned_frame_restart.py::test_restart_does_not_restore_owned_frame` |

## ADRs

Built on:

- DES-109 (owned lifetime, owed ends, generations): extended. The wording of
  decision 3 is: the `ReadyFrame` that completes the handshake "lists every
  owed end notice by frame id and generation, and the client library runs the
  owner's end handler for each of them before it calls `on_connect`". This
  design keeps that sentence and adds to it: the same `ReadyFrame` also lists
  the frames the Hub kept, and the library, after running the owed ends,
  adopts those frames and sends its buffered scenes, and only then calls
  `on_connect`. Decision 3's "Ready version 0.5 marks this field" is about the
  Display wire and is not touched. Its statement that delivery is at least
  once, so a handler must be idempotent, stays true across owner restarts: the
  library's memory of ends it has run is lost with the process.
- DES-114 (grace period; decision 4, the same identity on restart):
  unchanged, and relied on: the request id's nonce exists because the identity
  is kept while the process is not.
- DES-088 and DES-065 (content never writes visibility): confirmed. The new
  operations are content events and leave `vis` alone.
- DES-056, DES-086 (frames as the user's unit, connection-scoped keys):
  relied on. The kept-frame list uses the connection-scoped frame ids of
  DES-086.
- DES-068 (manifest on identify): **not the same thing, and not touched.**
  DES-068's manifest is the Hub telling the *Display* which scene ids the Hub
  holds, on the Display wire, so the Display can purge orphans. `kept_frames`
  is the Hub telling an *owner* which frames the Hub holds for it, on the
  listen leg, so the owner can adopt them. They are the same idea on two
  different legs. The first draft of this note called one "the manifest-on-identify for
  owned frames"; that was wrong, and neither message changes the other.
- DES-101 (the client door is a lifecycle callers hold): relied on. The
  library, not the application, owns the end server, the adoption, the buffer
  and the replay.
- DES-103 decision 6 (minimize and end): unchanged.

Superseded: none. DES-109's statement that the owner's end handler "skips a
notice only when it holds a later generation" stays true of the library; it
stops being an application obligation.

## Draft ADR

```markdown
## DES-120: Lux Owns the Lifecycle of an Owner-Ended Frame; Apps Show, Push and Stop

**Status:** Proposed (PL-2244). Extends DES-109. Builds on DES-056, DES-065,
DES-086, DES-088, DES-101, DES-114. Model: required;
`docs/frame-visibility-lifecycle.tex`, section "What Lux Owns for an
Owner-Ended Frame".

**Problem.** An application that shows an owner-ended frame carried rules that
only Lux can keep: which ends are stale, what a restarted owner holds, what
became of a show that timed out, what a refusal means, and what a reconnect
owes a frame. Vox's model of its own window found fifteen of them.

**Decision.**

1. An application shows its frame when the user asks, pushes updates, and
   stops when Lux says the user ended it. Nothing else.
2. A new showing of a frame id drops the owed ends of older showings. Owed
   ends are listed in the next handshake, run once per owner process and
   acknowledged.
3. The handshake lists the frames the Hub kept for the owner, with their live
   generations. After running the owed ends the library adopts them, sends its
   buffered scenes, and only then calls `on_connect`. The Hub assigns
   generations and never lowers a counter while it runs.
4. A show carries a request id: a process nonce and a counter.
   `show_outcome` answers applied, dropped, or unknown, and drops a request
   still waiting. A request answered dropped is never applied. An id the Hub
   holds no record of is unknown, never dropped; unknown carries the kept
   frames and the library reconciles against them. The Hub keeps an unread
   outcome until it is read, the identity handshakes with a new nonce, the
   identity holds more than 64 of them, or an hour passes. A tombstone for an
   unknown id is not an outcome: it lives as long as its nonce, and is dropped
   when the identity's reconnect grace expires.
5. An update refused because the scene is absent is `not_found`; any other
   refusal of an update to a shown frame is `rejected`.
6. The library keeps the latest scene the application attempted for each
   frame the Hub has not applied, including pushes made while the leg was down
   and pushes the Hub refused, and replays it after adoption. A newer push
   always wins over a replay. A push is numbered, and the Hub compares
   (nonce, number): a push under a different nonce from the one it holds
   applies, and showing a frame again resets the held number. A replay the Hub
   refuses as `rejected` and not retryable is cleared from the buffer and the
   handshake completes; one it refuses retryably stays buffered, is retried on
   the next reconnect, and the handshake completes. The application writes no
   code for this.
7. A Hub restart restores no owned frame.

**Alternatives rejected.** An application-held generation counter (vox's
`voxdGen`): it needs the Hub's number to continue and cannot see owed ends. A
callback by which the library asks the application for its current scene after
a reconnect: it is application code the ruling says apps do not write, and the
library already holds the last scene. A Hub-side deadline for a show: clocks
differ, and the owner still cannot learn the outcome. Persisting owed ends
across a Hub restart: the frames they end do not survive it. A request counter
without a nonce: a restarted owner's request 1 collides with the old process's.

**Impacts.** DES-109: extended. No version number moves: every new field is
optional on the listen leg, and the Display wire (`PROTOCOL_VERSION`) is
untouched. Vox: `on_connect` stops restoring content. Update callers that
branch on `rejected` for an absent scene.
```

## What the model establishes, and what it does not

There are two Z models, checked in two runs, by one script
(`scripts/verify_frame_visibility_model.sh`, run to completion on the final
files). Both type-check with fuzz.

- **The split model, two frames.** `docs/frame-visibility-end-requests.tex`
  has only the visibility and end-request operations (no owner components).
  With two frames and two scenes and no symmetry reduction, ProB explores
  313 states and 4,397 transitions: no deadlock, every operation covered,
  and the goals of invariants 1 to 4 not found with all states visited. The
  three controls (`push-arrival`, `end-no-handler`, `end-writes-visibility`)
  each reach their goal against it at two frames. A run by hand at three
  frames and three scenes, which is not in the script, also finishes: 11,449
  states, 235,774 transitions, no deadlock.
- **The split is an over-approximation of the full model's visibility and
  end-request operations.** It carries their eleven components and drops three
  guards, each of which makes an operation enabled in more states here than
  in the full model: `genctr f < 2` on `PushNewFrame` (a frame may be shown
  any number of times), and `owner f in legs` on `End` and on `OwnerEnd` (the
  owner's leg is not modelled). It has the two no-husk predicates of the full
  model. The script fails if the thirteen schemas the two files share differ
  once the owner-side lines are removed from the full model's, so a change to
  one without the other is caught. The four trace replays run against both.
- **The full model, one frame, one owner.** ProB explores 417,751 states and
  6,672,321 transitions of the intact model: no deadlock, and all
  forty-five operations covered. Every invariant (1 to 4, 6 to 25, 28 and 29)
  is checked in one run as a single disjunctive goal; it is not found, with
  all states visited. Thirty-two variants each reach the goal of the
  invariant they break, and one (`replay_ignores_generation_buggy`) is
  masked, as before. A ready owner holding a parked frame is reachable (2,587
  states). Eight trace replays pass (four against each model).
- **Invariants 26 and 27 have no goal of their own.** 26 (a refusal's code is
  true) is covered by invariant 22, and `refusal_always_gone_buggy` shows the
  goal of 22 sees it. 27 (an update never undocks a frame) is covered by
  invariant 3, and `update_undocks_buggy` shows the goal of 3 sees it. The
  numbers stay so that the numbering matches the model's own.

What these runs do not show:

- The one-frame run covers no interaction between two frames. The split run
  covers two frames, but with no owner. No run of the complete model at two
  frames has finished. Two earlier attempts, both on the model of an earlier
  round, before the push numbers, the refused replay and the parked frames
  were added: with every operation on it was not exhausted in 28 minutes, and
  a version with seven owner-side operations switched off had more than
  100,000 states discovered after fifteen minutes and had not finished.
  Neither figure describes the current model, which has not been tried at two
  frames. Deadlock freedom at two frames is therefore claimed only for the
  split model.
- The model's push numbers run 0 to 3, so an owner process makes at most
  three pushes, and each owner has at most one show in flight. Both are
  bounds of the model, not of the library.
- The coarse reconciliation of `unknown` (see rule 3) and the tombstone's
  refusal of a late request are not checked: the model has one showing per
  frame id for each run of the owner and no request in transit.
- More than one owner. Frame ids are scoped to the creating connection
  (DES-086), so two owners cannot meet on a frame.
- Timing. The grace period is not a state, as before. Neither is the
  retention bound on outcomes: `EvictOutcome` may fire at any time.
- Invariant 22 is stated per frame: a ready owner holds every frame it owns
  except the one its own pending show is for. At one frame this coincides
  with the weaker form, "or is waiting on any show", since the only frame an
  owner can own is the one its show is for. `no_adopt_buggy` and
  `refusal_always_gone_buggy` both reach the per-frame form.

The library's generation check and the Hub's dropping of older owed ends
each prevent a stale end alone. Removing only the library check reaches
nothing; the model finds the violation only when both are removed
(`replay_and_stale_buggy`). The design keeps both, because the library
check also covers an end request already in flight when the frame is shown
again.

New variants, each with its trace (ProB, breadth-first, one frame, one
owner; each begins `Attach, OnConnect` unless said otherwise):

- `push_number_survives_restart_buggy` (invariant 28, 10,388 states in the
  script): SendShow, OwnerGate, PushOwnedFrame, LearnApplied, UpdateOk,
  Depart(restart), Attach, Adopt, OnConnect, UpdateOk. The restarted
  process's first push is number 1 again and is dropped.
- `replay_refusal_kept_buggy` (invariant 29, 1,517 states): SendShow,
  OwnerGate, PushOwnedFrame, LearnApplied, UpdateRefused (refusedShown),
  ReplaySend, ReplayRefused. The refused entry stays in the buffer.
- `replay_buffered_newer_keeps_number_buggy` (invariant 28, 23,794 states in
  the script; the breadth-first trace took 122,143): SendShow, OwnerGate,
  PushOwnedFrame, LearnApplied, UpdateRefused (refusedShown), UpdateOk,
  UpdateOk, Depart(restart), Attach, Adopt, OnConnect, UpdateRefused
  (refusedShown), ReplaySend, UpdateRefused (refusedShown), ReplayApply,
  UpdateOk. The first process makes three pushes and the Hub holds number 3.
  The restarted process pushes twice, both refused and so buffered, the
  second while its replay is in flight. The old rule treats that second push
  as applied: the replay leaves the held number at 3 and clears the foreign
  mark, and the next push, number 3, is not newer and is lost. Numbers 0 to 3
  are the smallest range that reaches it.

## Open questions for the operator

Each has a recommendation first.

### 1. Should Lux refresh the frame of a restarted owner?

Recommended: no. A restarted owner has lost its buffer, so it adopts the frame
with the content the Hub holds and the application's next push goes there.
That is all "apps only push content" allows without application code, and the
Hub's content is the last thing the user saw. The alternative is a
`on_restart` hook by which the library asks the application to push once at
start-up; it is one more thing an application writes, so I recommend against it
unless the operator wants a restarted app to correct a stale frame without
waiting for its next change.

### 2. Does `on_connect` stop restoring content?

Recommended: yes, for owned frames. A restart of Lux or of the owner must
not reopen a window the user never asked for (rule 7). `on_connect` becomes
"here are the frames Lux kept". This breaks vox's current behaviour and needs
the vox owner's agreement before it ships (cross-repo breaking change).

### 3. Should the Hub keep owed ends across its own restart?

Recommended: no. Owed ends name frames, and a Hub restart removes every
frame, so an owed end has nothing left to end. The model drops them in
`HubRestart`. The cost is that an owner told `not_found` on its next update
learns the frame is gone but not that the user ended it, which makes no
difference to what the owner must do (stop).

### 4. Does one `not_found` code serve for "scene gone"?

Recommended: reuse `not_found`, with its existing meaning ("the named scene or
resource does not exist"), and `rejected` for a refused update of a shown
frame. The alternative is two new codes (`scene_gone`, `frame_refused`). A new
code is a wire change for every consumer of `OpErrorCode`; reuse is not, but
reuse changes today's contract for callers that branch on `rejected` for an
absent scene (see "Wire and API changes"). The implementation must find and
change them in the same release.

### 5. Is the one-frame bound acceptable for the owner's rules?

Recommended: yes, with the split in place. Every owner rule concerns one
frame id and the one-frame space (417,751 states) is exhausted. The
visibility and end-request invariants (1 to 4) are checked at two frames, and
at three, in their own file, which is an over-approximation of the same
operations. What is not checked is a second frame beside the owner's
protocol: no run of the combined model at two frames has finished, and the
current model has not been tried at two frames. If the
operator wants that closed, the next step is to reduce the owner's state (the
push numbers are the largest part) until the two-frame space is tractable, not
to wait longer.

### 6. What are the retention bounds on unread outcomes?

Recommended: 64 per identity and one hour, oldest first. Nothing in the model
depends on the numbers: it lets eviction happen at any time and requires
`unknown` to be safe. Smaller bounds cost an extra reconciliation; larger ones
cost Hub memory for owners that never read. The operator may prefer different
numbers.

## Not done in this mission

No source code. The implementation mission must read the model's variants as
the list of mutants its Lux tests should kill. The verification script runs
both bounds; the combined model at two frames is not checked.
