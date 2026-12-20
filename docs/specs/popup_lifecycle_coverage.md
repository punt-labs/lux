# Popup Lifecycle: Model-Check Results and Test Partitions

Companion to `docs/specs/popup_lifecycle.tex` (proposed design) and
`docs/specs/popup_lifecycle_current_buggy.tex` (the design on main plus e74ff504 and
e26151c9, kept as the fidelity control). Builds on DES-035 (handler routing,
whole-scene resend), DES-056 and DES-088 (frame and scene lifecycle; content
and visibility are two axes), DES-086 (connection-scoped keys: widget state is
keyed by (hub, scene)) and DES-109 (a close is a business event sent to the
Hub by remote dispatch, D21).

Every partition below must run through real headless ImGui and the production
`RenderLoop` (`srv._wrap_abc_elements(msg)`, `srv._scenes.handle_framed_scene`,
`srv._render_scene()` between `imgui.new_frame()` and `imgui.render()`, as in
`tests/display/test_modal_popup_real_imgui.py`). No mocked ImGui, no stubbed
popup stack. A test that stubs the stack is a gap, not coverage. Partitions
that need the Hub (the generation filter) run the real Hub operations.

## 1. What the model contains

Hub and Display are separate processes, so the model has two FIFO queues:
`wire` (Hub to Display, each entry a whole-scene snapshot: the scene, its open
popup elements with their generations, their nesting; an empty content is a
removal) and `closes` (Display to Hub, each naming an element and the
generation the Display holds). The Hub stamps every show with a fresh
**generation**. The Display keeps widget state per (hub, scene) and retires it
on every removal path (the corrected lookup, see D2 below). ImGui's popup
stack has one popup per level, with nesting. A frame visits the held elements
in every order (ProB tries all); a nested popup is drawn inside its parent's
begin/end, so only right after its parent. The Hub acts at any time; the user
acts between frames.

Properties are goals, not state invariants: a Z operation includes `Sys'`, so
an invariant inside the state schema prunes violating transitions instead of
reporting them (a first draft did that and reported a bogus deadlock).

| Name | Predicate |
|---|---|
| NoFalseClose | `falseClose = {}`: a close is sent only for a popup the user dismissed, once per dismissal |
| NoLostClose | `lost = {}`: a dismissal is reported in the next frame |
| Progress | `stuck = {}`: a popup the Hub holds open with a free level and no close owed paints within two frames |
| NoResurrection | `resurrect = {}`: a popup is never painted while a close for its own generation is in flight |
| NoWrongRemoval | `wrongRemove = {}`: the Hub never removes content on a close that names another incarnation |
| Coherence | stack shape (position = level), `ran stk` held, every latch value has an exit |

## 2. Results

Tools: fuzz (type-check clean on both files), ProB `probcli -model_check`.
The three-element carrier `{ma, mb, dg}` (two modals, a dialog) is too large
for ProB to exhaust once the two queues are modelled; it is checked in three
two-element projections, selected by replacing the carrier constants (the
header comment of each `.tex` lists the exact substitution):

| Config | Elements | Covers |
|---|---|---|
| comp | `ma`, `mb` in separate scenes | two modals competing for a level (D3), resurrection and stale close (D7) |
| nest | `ma`, `mb` in one scene, `mb` nestable in `ma` | nested modal (D4) |
| dlg | `ma` (modal), `dg` (dialog) in separate scenes | modal over dialog (D5), dialog closes |

`DEFAULT_SETSIZE` has nothing to size: the carriers are enumerated types.
Interactions that need three elements at once (a nested modal and a dialog
together) are not covered by the model; partition K8 is that gap.

**Proposed design** (`popup_lifecycle.tex`):

| Config | `-model_check` | Goals |
|---|---|---|
| comp | 81242 states, no deadlock | all six properties: no counter-example |
| nest | 81970 states, no deadlock, all operations covered | all six: none |
| dlg | 81242 states, no deadlock | all six: none |

**Mutations of the proposed model**, to show each rule is necessary:

| Mutation | Result |
|---|---|
| Hub does not check the generation on a close | `wrongRemove` found |
| arbiter does not mark the popups it displaces | `falseClose` found |
| frame-start sweep disabled (checked on the earlier model without queues) | `lost` found |
| Display retires an element only when a push removes it, not when a push gives it a new generation | `stuck` found (D8, below) |

A push can give the Hub's popup a new generation without removing it first:
`replace_scene` restamps the element in place (`HubReshow` in the model). So
the Display must retire an element's state when its generation changes, not
only when it leaves the scene. The same holds when the replicator coalesces
pushes. `stuck` is measured with an element that is closing and has no answer
coming (no close in flight, no push in flight that drops the generation it
holds) counted as blind.

### Fidelity: counter-examples on the current design

Each command is
`probcli <config>.tex -model_check -bf -nodead -goal "<goal>" -p DEFAULT_SETSIZE 2`
(`-bf` = breadth first, so the traces are shortest). `DisplayRecv*` is the
Display applying a queued push.

**D3, two modals: the second one's dismissal is reported as the first's** (comp,
goal `falseClose/={}`, 12 steps).

```text
HubShowTop(ma); HubShowTop(mb); DisplayRecvFresh; DisplayRecvFresh;
BeginFrame; ModalOpen(ma); ModalOpen(mb); EndFrame;   -- mb displaced ma on the stack
UserDismiss   -- the user closes mb; owed={mb}
BeginFrame; ModalClose(ma)   -- ma's latch says open, the stack is empty: false close of ma
```

`ma` was displaced by `mb` in the first frame but its latch still said open;
once `mb` is dismissed the stack is empty, so `ma`'s "is another popup open?"
probe answers no and the displacement is reported as a user close. The mirror
image, a lost dismissal, is D4 below.

**D4, a nested modal cannot be dismissed** (nest, goal
`lost={mb} & parent={(mb|->ma)}`, 14 steps).

```text
HubShowTop(ma); HubShowNested(mb,ma); DisplayRecvFresh; DisplayRecvReplace;
BeginFrame; ModalOpen(ma); ModalOpen(mb); EndFrame;
UserDismiss        -- the user closes the child; stk=[ma]
BeginFrame; ModalPaint(ma); ModalDisplaced(mb); EndFrame   -- lost={mb}
```

The parent counts as "another popup", so the child's dismissal is classed a
displacement and never reported. (Under the earlier model without queues the
follow-on, a child displaced and stuck forever, was found at 20 steps; under
queues that goal timed out at 250 s and is not re-derived.)

**D5, a modal pushed over a dialog closes the dialog** (dlg, goal
`falseClose/={} & resurrect={} & wrongRemove={}`, 11 steps).

```text
HubShowTop(ma); HubShowTop(dg); DisplayRecvFresh; DisplayRecvFresh;
BeginFrame; DialogOpen(dg); ModalOpen(ma); EndFrame;   -- ma took the level dg held
BeginFrame; DialogClose(dg)   -- "popup vanished, so the user closed it": false close
```

**D7, resurrection: a push that arrives after the dismiss reopens the popup**
(comp, goal `resurrect/={}`, 15 steps).

```text
HubShowTop(ma); DisplayRecvFresh; BeginFrame; HubReplace(s1);   -- push queued
ModalOpen(ma); EndFrame; UserDismiss;
BeginFrame; ModalClose(ma); EndFrame;   -- close (ma, gen 1) sent, dismiss latch set
DisplayRecvReplace   -- the queued push clears the dismiss latch (reset_dismissals)
BeginFrame; ModalOpen(ma); EndFrame   -- painted again while the close is in flight
```

A second click on the close button then sends a second close for the one
dismissal. The Display cannot tell "a new modal under the same id" from "the
old modal before the Hub answered": both arrive as a push naming the id.

**The same race seen from the Hub: a stale close removes new content** (comp,
goal `wrongRemove/={}`, 12 steps).

```text
HubShowTop(ma); DisplayRecvFresh; BeginFrame; ModalOpen(ma);
HubRemoveScene(s1); EndFrame; UserDismiss;   -- user dismisses; Hub removes the scene
HubShowTop(ma)   -- same id shown again, generation 2
BeginFrame; ModalClose(ma)   -- the old close (ma, gen 1) is on the wire
HubProcessClosePresent   -- the Hub removes ma by id: generation 2 content deleted
```

**D8, a popup shown again while its close is in flight never paints** (the
proposed model with the Display retiring on removal only, comp, goal
`stuck/={}`, 17 steps; `-his` trace).

```text
HubShowTop(ma); DisplayRecv; BeginFrame; ArbiterOpen(ma); EndFrame;
UserDismiss; BeginFrame/Report(ma)   -- one close (ma, gen 1) sent; ma is pClosing
ArbiterSkip(ma); EndFrame;
HubReshow(ma)        -- the Hub shows it again before the close lands: gen 2
DisplayRecv          -- gen 2 arrives; ma is still held, so nothing retires it
BeginFrame; ArbiterSkip(ma); EndFrame; BeginFrame; ArbiterSkip(ma); EndFrame
                     -- two frames, blind: the Hub drops the gen 1 close and answers nothing
```

With retirement on a changed generation, the same carrier has no counter-example
in any of the three configurations (table above).

**D2 is not a state-machine defect.** The implementation worker found the
cause: the Display looked up a scene's widget state with the stub Hub id
instead of the frame's real Hub id (`_render_framed_scene`,
`interaction_delivery._compensate_one`), so the lookup returned `None` and
retirement never reached the latches. With the lookup corrected and state
retired on every removal path the control no longer fails on D2. The model
keeps "retired on every removal path" as an assumption; partitions H1 to H4
and H12 pin it on the real code.

**D6** (displacement reported as a dismissal) is the mechanism of D3 and D5;
e74ff504 fixed it for modals only, and D5 is the dialog half.

**D1** is not reproduced on the control. A bounded model cannot prove it fixed
on code it simplifies; partition S4 covers it on the real code.

## 3. The proposed design, in plain terms

One object, the **popup arbiter**, owns the decisions the per-element latches
inferred; a Hub-set **generation** makes a close unambiguous.

1. **Who opens.** Every `open_popup`, modal and dialog alike, goes through the
   arbiter. Opening at level L closes level L and above (ImGui's rule); the
   arbiter marks every popup it thereby displaces `pWait` in the same step. It
   never guesses whether a missing popup was displaced: it caused the
   displacement.
2. **Who dismissed.** At **frame start**, before any element is visited, the
   arbiter sweeps: an element it shows that is absent from ImGui's stack at its
   level was closed by the user and by nobody else. It marks it `pClosing` and
   sends one close carrying the element's generation, independent of render
   order and of whether its parent paints. Nothing is read from "is any other
   popup open". (Detecting the close from `begin_popup_modal` returning
   not-visible in the same frame is equivalent at this model's granularity,
   which has no sub-frame step; it moves the report one frame earlier. It needs
   the same rule that the opener records displacement, or the
   vanished-between-frames case is misread again.)
3. **Who forgets.** One `retire(element)` runs on every path that takes an
   element out of the replica: a frame removal, a scene removal, a push that
   drops it. Afterwards the arbiter holds no state for the id.
4. **Who tells incarnations apart.** The Hub stamps each show with a generation
   and sends it in the push; the Display echoes it in the close; the Hub drops a
   close whose generation is not current. A push repeating the generation the
   Display holds (a re-push of the same scene) changes nothing the arbiter keeps:
   a popup whose close is in flight stays shut. `reset_dismissals` is deleted:
   nothing clears a dismissal early, because the Hub's answer or a removal
   clears it.

Per-element state is one value, `PST = pNone | pWait | pShown | pClosing`,
replacing the open latch, the dismiss latch and the displaced marker.
`WidgetState` keeps no popup latch. A waiting popup resumes when its level is
free (the stack no longer than its level, its parent painted).

Assumptions, each a partition below: A1 an element removed while its popup is
open leaves ImGui's stack (R1); the Hub applies the generation filter (T2,
T4); only the topmost popup is clickable (a modal blocks its background); one
dismissal per frame; snapshots are applied in order (T7).

## 4. Operation to code mapping

| Spec operation | Code (current) |
|---|---|
| `HubShowTop`, `HubShowNested`, `HubReplace`, `HubDropElement` (a scene replace that drops an element while others remain), `HubRemoveScene` | the Hub's scene store; each change is a whole-scene push |
| `DisplayRecv*` | `SceneReplica.handle_framed_scene` (`_admit_new_scene`, `_replace_scene_state`, `dispose_frame`, an empty push) |
| `HubProcessClose*` | the Hub's `ModalClosed` handler / `DialogModel.close()` then re-push |
| `UserDismiss` | the popup's close button; Escape (`ImGuiModalRenderer._escape_dismissed`) |
| `BeginFrame` (+ report) | `imgui.new_frame()` plus the arbiter sweep (new) |
| `ArbiterOpen` / `Resume` / `Paint` / `Skip` | `ImGuiModalRenderer.begin`, `ImGuiDialogRenderer.begin` (to become one arbiter) |
| the close | `_handle_external_close` in both renderers |
| widget-state lookup | `SceneReplica.widget_state_for(scene, frame.hub)` |

## 5. Test partitions

Driver for every row: real `RenderLoop`, headless ImGui, frames stepped
explicitly; an event recorder wraps `ModalElement.fire` and `DialogModel.close`
(observation only, as in the probes). "Painted" is `window.was_active` on the
`title###id` window. "Close" means a `ModalClosed` or dialog close fired on the
Display element toward the Hub, recorded before delivery: the real-ImGui
assertions show what the Display emits or queues, not that the Hub received
it. Which Hub and scene a queued close names is asserted on the queued
interaction (G rows); that delivery reaches only the named Hub, and that a lost
close is given back only under that Hub, is asserted through
`InteractionDelivery` in `tests/test_interaction_delivery.py`. Mouse clicks go to the window's close button, as in
`probe/test_two_modals.py` and `probe_modal.py`. Pushes are queued and applied
on demand so that a push can arrive after a dismiss.

### H: Removal paths and the widget-state lookup

| # | Partition | Expected |
|---|---|---|
| H1 | modal shown, painted, frame removed, same id shown again | painted next frame; zero closes |
| H2 | dialog: as H1 | painted; zero closes |
| H3 | modal shown, painted, scene removed (dispose), same id shown again | painted; zero closes |
| H4 | dialog: as H3 | painted; zero closes |
| H5 | modal shown, painted, scene replaced with the modal still present | stays painted; zero closes |
| H6 | user dismisses, Hub removes, same id shown (D1) | painted; exactly one close in total |
| H7 | user dismisses, then the Hub re-pushes the scene with the id still open, close not yet processed | stays shut; exactly one close; no residue after the Hub removes it |
| H8 | user dismisses, then the frame is removed before the next frame | zero closes; re-show paints |
| H9 | user dismisses, then the scene is removed before the next frame | zero closes; re-show paints |
| H10 | dismissed popup with a close in flight, Hub removes the scene, same id re-shown, old close arrives | re-shown popup stays painted (see T2) |
| H11 | removal of a scene whose popups are nested | both gone, none left on the ImGui stack; re-show of either paints |
| H12 | widget state is found under the frame's real Hub id in `_render_framed_scene` and `_compensate_one` (not the stub id) | the lookup returns the scene's state; a removal retires it |

### R: ImGui stack assumptions

| # | Partition | Expected |
|---|---|---|
| R1 | A1: an open popup's element removed from the replica | `imgui.is_popup_open("", any_popup_id \| any_popup_level)` is false after the next frame |
| R3 | a popup opened at level 0 while another is at level 0 | the first leaves the stack (one per level) |
| R4 | a popup opened at level 1 while its parent is at level 0 | the parent stays |

### C: Two popups competing for a level (D3), both render orders

| # | Partition | Expected |
|---|---|---|
| C1 | modals A, B in separate scenes, both shown; user dismisses the visible one | exactly one close, for the dismissed one; the other paints next frame |
| C2 | then the user dismisses the second | exactly one more close; nothing painted |
| C3 | A shown, B shown over it, B dismissed | one close for B; A resumes and paints |
| C4 | A shown, B shown over it, B removed by the Hub | zero closes; A resumes |
| C5 | A, B first painted in the same frame | later one paints, earlier one waits, no close |
| C6 | A and B both waiting, the level is freed | exactly one paints per frame, the other waits; no close |
| C7 | dismiss A while B is waiting | exactly one close (A); B resumes |

### N: Nesting (D4)

| # | Partition | Expected |
|---|---|---|
| N1 | modal inside a modal; user dismisses the child | one close for the child; parent stays painted |
| N2 | user dismisses the parent while the child is open | one close for the parent; the Hub removes both; no close for the child |
| N3 | child dismissed, and in the same gap a new top-level popup displaces the parent | the child's dismissal is reported in the next frame (the sweep) |
| N4 | parent displaced by another popup, then that popup closes | parent and child resume, child painted after parent |
| N5 | child shown while the parent is waiting | not painted until the parent paints; no close |
| N6 | a nested child is drawn only between its parent's begin and end | its popup opens at level 1 over its own parent, never over another popup |

### K: Dialog and modal together (D5)

| # | Partition | Expected |
|---|---|---|
| K1 | modal pushed over a painted dialog | zero dialog closes; dialog waits |
| K2 | that modal is then dismissed | one modal close; dialog resumes and paints |
| K3 | dialog pushed over a painted modal | zero modal closes; modal waits, then resumes |
| K4 | user dismisses a dialog (close button) | exactly one dialog close, same path as a modal |
| K5 | dialog dismissed with Escape | as K4 |
| K6 | modal dismissed with Escape | as K4; Escape and the button share one report |
| K7 | a dialog's first frame | painted in the frame it is shown |
| K8 | a nested modal and a dialog together (three popups; not covered by the model) | coherence (S8) holds and no false close |

### T: Delay, generation, resurrection (D7)

| # | Partition | Expected |
|---|---|---|
| T1 | user dismisses; a push of the same scene, queued before the Hub saw the close, arrives | popup stays shut; exactly one close |
| T2 | user dismisses; Hub removes the scene; same id shown again (new generation); the old close reaches the Hub | the Hub drops it; the new popup survives and paints (Hub test on real Hub operations) |
| T3 | a close carrying the current generation | the Hub removes the element and re-pushes |
| T4 | a close carrying an older generation, or none | dropped by the Hub; no removal, no re-push |
| T5 | after T1, the user clicks the close button again | no second close (the popup is not painted) |
| T6 | re-show with a new generation while the old popup is still open on the Display | old state retired, new popup painted; zero closes |
| T7 | pushes applied in order: removal then show | no state survives the removal |
| T8 | user dismisses (gen 5); the same showing is pushed again before the Hub answers | popup stays shut; exactly one close, naming gen 5 |
| T9 | user dismisses (gen 5); a push gives the popup gen 6 (the Hub dropped the close and answers nothing) | popup paints at once; exactly one close, naming gen 5; a later dismissal sends a second close naming gen 6 |
| T10 | a lost close of Hub A's scene `s` while Hub B's scene `s` holds the same element id, closing | only Hub A's popup is given back; Hub B's stays shut |

### G: Addressing, Escape and layout moves

| # | Partition | Expected |
|---|---|---|
| G1 | a popup in the first of two painted scenes is dismissed | the queued close names the first scene, not the one painted last |
| G2 | a popup of a non-default Hub is dismissed | the queued close carries that Hub's wire token |
| G3 | a nested popup under Escape | one Escape closes the child only; the parent still paints |
| G4 | a second scene joins the popup's frame in stack layout, then leaves | the open popup keeps painting; zero closes |
| G5 | two Hubs hold the same scene id, popup id and showing; a close names Hub B | delivery reaches only Hub B; a lost close gives back only Hub B's popup, also when Hub B's connection is gone; a close whose Hub is reconnecting is held, not dropped; each Hub's lost closes are compensated separately |

### S: State sequences and exactly-once

| # | Partition | Expected |
|---|---|---|
| S1 | one dismissal | one close, not two, over several frames before the Hub answers |
| S2 | dismissal then two frames with no Hub answer | still one close; popup stays shut |
| S3 | no user input, 100 frames | no close ever; popup painted every frame |
| S4 | D1 on real code: dismiss, Hub removes, the scene stays alive with another element, same id shown | painted |
| S5 | `WidgetState` after any removal path (H1 to H11) | no popup state survives for a removed id (state-store introspection, not a mock) |
| S6 | title change on an open popup (`###id` pins identity) | still painted; zero closes |
| S7 | progress: every element the Hub holds with a free level paints within two frames | across C, N, K scenarios, painted by frame 2 |
| S8 | stack coherence: after every frame the popups ImGui holds equal the arbiter's shown set | assert on `imgui.get_current_context()` after each step of C, N, K |

### P: Producer paths

| # | Partition | Expected |
|---|---|---|
| P1 | popup added by `scene_show` and by `scene_update` | same lifecycle |
| P2 | applet-owned scene removed on session end | no close, no residue |
| P3 | Display restart with popups open, Hub re-pushes | all paint, zero closes |
| P4 | the same element id from two Hubs | independent state (DES-086) |

## 6. Re-run

```text
fuzz -t docs/specs/popup_lifecycle.tex
fuzz -t docs/specs/popup_lifecycle_current_buggy.tex
probcli docs/specs/popup_lifecycle.tex -model_check -p DEFAULT_SETSIZE 2        # after substituting a config
probcli docs/specs/popup_lifecycle.tex -model_check -nodead \
    -goal "falseClose/={} or lost/={} or stuck/={} or resurrect/={} or wrongRemove/={}" \
    -p DEFAULT_SETSIZE 2
```

The model reaches `-model_check` with the default three pushes in flight; each
configuration visits all of its states in about three minutes. Run each of comp,
nest and dlg. Re-run all of them whenever `modal.py`,
`dialog.py`, the popup arbiter, `widget_state.py`, `widget_state_store.py`,
`scene_replica.py` or the Hub's close handler changes.

## 7. Can the close reuse DES-109's frame generation?

No. A per-element generation is needed.

Variant modelled (nest config, same properties): the Hub keeps a generation
per frame, bumped only when a show arrives at a scene with no open popup
(a frame removal and re-show); every popup shown into a live scene keeps the
scene's frame generation; the close carries that frame generation; the Hub
accepts a close whose frame generation is the scene's live one. Ground truth
is the element's true incarnation, so `wrongRemove` records a removal made on
a close that was really for an older incarnation.

`probcli t_framegen_nest.tex -model_check -bf -nodead -goal "wrongRemove/={}"`
finds a counter-example at 12 steps:

```text
HubShowTopFresh(ma)        -- frame generation 1, ma is incarnation 1
DisplayRecv; BeginFrame; HubShowTopLive(mb)   -- mb joins the live frame, same generation
ArbiterOpen(ma); EndFrame; UserDismiss        -- the user dismisses ma; close (ma, frame gen 1)
HubDropElement(ma)         -- a scene replace drops ma; mb keeps the frame live
HubShowTopLive(ma)         -- a later replace re-adds ma: new incarnation, frame gen still 1
BeginFrameReport(ma)
HubProcessCloseCurrent     -- the close passes the frame-generation filter: the new ma is removed
```

The frame generation does not change on a replace inside a live frame, so a
close for the old `ma` is indistinguishable from a close for the new one.
The same variant also fails `resurrect` (the Display repaints `ma` while a
close for "its" frame generation is in flight). With a per-element generation
(the main model) the same operations, including `HubDropElement`, are clean in
comp, nest and dlg (81242, 81970, 81242 states).

Consequence: keep DES-109's frame generation for what it does (refusing a
stale `frame_end`); give each popup element its own show generation, set by
the Hub when the element enters a scene and carried in the push and the close.
The frame generation is the wrong granularity here because the unit that is
dismissed and re-added is the element, not the frame.

The variant file is generated, not committed; to reproduce, keep the main
model and make `HubShowTop*`/`HubShowNested` store the scene's frame generation
as the element's generation, with the Hub accepting a close when the stored
frame generation equals the scene's current one.
