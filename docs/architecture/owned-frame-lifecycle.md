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
- The handshake reply (`ReadyFrame`) carries only the owed ends. It does not
  say which frames the Hub kept for this owner. A show that the owner stopped
  waiting for has no way to report what became of it. An update refusal reaches
  the owner as `rejected` with a sentence (`operations/scenes.py`).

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

- The owner's show carries a request id. If the owner stops waiting, the
  library asks the Hub `show_outcome(request_id)` (`Resolve`).
- If the Hub has already processed the request, it answers with the recorded
  outcome, applied (with the generation) or dropped. If the request is still
  waiting, or died with a dropped connection, the Hub drops it and answers
  dropped. The answer is final: the Hub never applies a request it has
  answered dropped (invariant 21).
- A show from an owner with no live listen leg is refused at once and
  recorded dropped (`push_required`, as DES-109 decision 3 already requires),
  not queued for the handshake (`RefuseNoLeg`). A queued request could be
  applied after the owner had given up on it.
- The Hub takes the store lock to process a request, so a drop and an apply
  cannot interleave. The Hub keeps the outcome until the owner has read it.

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

- The Hub marks the owner's frames as possibly behind when the leg drops, and
  the library clears the mark by asking the application for its current scene
  once per kept frame, after adoption and before `on_connect` returns
  (invariant 23).
- The application supplies one function, `current_scene(frame_id)`, that
  returns what it would show now. It does not decide when to call it.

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
shape; it does not fix their spelling.

| Change | Where | Why |
|---|---|---|
| `ReadyFrame.kept_frames`: tuple of frame id, live generation, scene ids | `wire/model/messages/listen.py` | rule 2 |
| Show request carries a `request_id`; show reply names the outcome | `FrameSpec` path, `SceneShown` | rule 3 |
| `show_outcome(request_id)` returns applied (with generation) or dropped; drops a request still waiting | new operation in `operations/` and the four doors | rule 3 |
| Update refusal: `not_found` when the scene is absent, `rejected` otherwise | `operations/scenes.py` | rule 4 |
| `current_scene(frame_id)` callback on the client library's owner registration | `client/` | rule 5 |
| Hub drops owed ends for a frame id when it shows it again | `hub/owner_ends.py` | rule 1 |
| Ready version 0.8 to 0.9 (a Display and Hub that disagree refuse each other) | `wire/model` | all |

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
| Refusal codes | `tests/operations/test_update_refusals.py::test_absent_scene_is_not_found_and_refused_update_of_shown_frame_is_rejected` |
| Reconnect refresh | `tests/client/test_owner_handshake.py::test_reconnect_refreshes_kept_frame_without_app_change` |
| Docked frames | `tests/display/test_frame_book.py::test_menu_click_raises_docked_frame` and `test_update_keeps_docked_frame_docked` |
| Hub restart | `tests/hub/test_owned_frame_restart.py::test_restart_does_not_restore_owned_frame` |

## ADRs

Built on:

- DES-109 (owned lifetime, owed ends, generations): extended. Decision 3's
  owed-end handshake gains kept frames; the end is no longer the application's
  to deduplicate.
- DES-114 (grace period): unchanged. The period still belongs to the Hub's
  operator.
- DES-088 and DES-065 (content never writes visibility): confirmed. The new
  operations are content events and leave `vis` alone.
- DES-056, DES-068, DES-086 (frames as the user's unit, reconciliation,
  connection-scoped keys): relied on. The kept-frame list uses the
  connection-scoped frame ids of DES-086 and is the manifest-on-identify of
  DES-068 for owned frames.
- DES-101 (the client door is a lifecycle callers hold): relied on. The
  library, not the application, owns the end server, the adoption and the
  refresh.
- DES-103 decision 6 (minimize and end): unchanged.

Superseded: none. DES-109's statement that the owner's end handler "skips a
notice only when it holds a later generation" stays true of the library; it
stops being an application obligation.

## Draft ADR

```markdown
## DES-120: Lux Owns the Lifecycle of an Owner-Ended Frame; Apps Show, Push and Stop

**Status:** Proposed (PL-2244). Extends DES-109. Builds on DES-056, DES-065,
DES-068, DES-086, DES-088, DES-101, DES-114. Model: required;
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
   generations. The library adopts them before `on_connect`. The Hub assigns
   generations and never lowers a counter while it runs.
4. A show carries a request id. `show_outcome` answers applied or dropped and
   drops a request still waiting. A request answered dropped is never applied.
5. An update refused because the scene is absent is `not_found`; any other
   refusal of an update to a shown frame is `rejected`.
6. After a reconnect the library asks the application for its current scene
   for each kept frame, once, and sends it.
7. A Hub restart restores no owned frame.

**Alternatives rejected.** An application-held generation counter (vox's
`voxdGen`): it needs the Hub's number to continue and cannot see owed ends. A
Hub-side deadline for a show: clocks differ, and the owner still cannot learn
the outcome. Persisting owed ends across a Hub restart: the frames they end do
not survive it.

**Impacts.** DES-109: extended. Ready version 0.8 to 0.9. Vox: `on_connect`
stops restoring content and supplies `current_scene`.
```

## What the model establishes, and what it does not

The model is flat, bounded, with a single initial state. It type-checks with
fuzz. ProB explores 16,716 states and 253,647 transitions at one frame, two
scenes and one owner, with no deadlock and all thirty-eight operations
covered. Each of invariants 19 to 25 holds, and each of ten variants that
removes a rule reaches the state the invariant forbids (traces are in the
model's Fidelity section).

The library's generation check and the Hub's dropping of older owed ends
each prevent a stale end alone. Removing only the old library check now
reaches nothing; the model finds the violation only when both are removed
(`replay_and_stale_buggy`). The design keeps both, because the library
check also covers an end request already in flight when the frame is shown
again.

It does not establish three things.

- Two frames. The extended model with two frames was not exhausted in 28
  minutes. The rules are about one frame id; a second frame is a bystander.
  Invariants 1 to 4 (visibility) are carried by the operations that write
  visibility, which the new operations do not touch.
- More than one owner. Frame ids are scoped to the creating connection
  (DES-086), so two owners cannot meet on a frame.
- Timing. The grace period is not a state, as before.

## Open questions for the operator

Each has a recommendation first.

### 1. May the application supply a `current_scene` function?

Recommended: yes. Rule 5 needs the application's current content after an
outage, and only the application has it. The Hub holds the last scene it was
sent, not the application's state now. The function is a pure read; the
application does not decide when it runs, so "apps only push content" holds in
the sense that matters. The alternative is that the Hub resends the last scene
it holds, which brings the frame up to date only if nothing changed during
the outage, and nothing guarantees that.

### 2. Does `on_connect` stop restoring content?

Recommended: yes, for owned frames. A restart of Lux or of the owner must
not reopen a window the user never asked for (rule 7). `on_connect` becomes
"here are the frames Lux kept" and the application refreshes those. This
breaks vox's current behaviour and needs the vox owner's agreement before the
wire version moves (cross-repo breaking change).

### 3. Should the Hub keep owed ends across its own restart?

Recommended: no. Owed ends name frames, and a Hub restart removes every
frame, so an owed end has nothing left to end. The model drops them in
`HubRestart`. The cost is that an owner told `not_found` on its next update
learns the frame is gone but not that the user ended it, which makes no
difference to what the owner must do (stop).

### 4. Does one `not_found` code serve for "scene gone"?

Recommended: reuse `not_found`, with its existing meaning ("the named scene or
resource does not exist"), and `rejected` for a refused update of a shown
frame. The alternative is two new codes (`scene_gone`, `frame_refused`).
A new code is a wire change for every consumer of `OpErrorCode`; reuse is
not. I did not find a `not_found` on the update path today (`rejected` with a
sentence), so the implementation must change it.

### 5. Is the one-frame bound acceptable?

Recommended: yes. The two-frame space is not tractable with the owner's side
included, every rule here concerns one frame id, and the visibility
invariants are checked by the operations that write visibility. The
alternative is to split the model: one for visibility at two frames, one for
the owner at one frame. It costs a second `.tex` and its script, and I would
do it only if a reviewer doubts the argument.

### 6. Does Lux or the application number a show request?

Recommended: the library numbers it, per owner process, and the Hub scopes it
to the connection identity. The application never sees a request id. This is
the one place the design depends on a connection identity surviving an owner
restart (DES-114 decision 4 gives the same identity on restart; a different
identity cannot resolve the old request and is told dropped).

## Not done in this mission

No source code. The verification script
`scripts/verify_frame_visibility_model.sh` still runs the invariants of the
earlier model at two frames, which the extended model no longer exhausts. The
implementation mission must update it to the bound above, add the goals for
invariants 19 to 25 and the ten variants, and add the new replay. The
commands and substitutions are in the model's Fidelity section.
