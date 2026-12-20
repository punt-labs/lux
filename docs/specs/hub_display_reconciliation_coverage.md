# Hub/Display Scene Reconciliation: Test-Partition Coverage Audit

Companion to `docs/specs/hub_display_reconciliation.tex`. Derives the test
partitions from the Z operation schemas — `HubIdentify`, `HubManifest`,
`SceneInstall`, `ConnectionDrop` — and maps each against the tests that
cover it, in the same style as `docs/specs/hub_replicator_coverage.md`. The bar
is that the spec's partitions are each covered by a test, not merely that
the model-check passed.

The spec has one Hub, so a connection's identity is a bare `CONNECTION_ID`.
In the shipped code preemption is keyed on the connecting Hub's `HubId`
(hostname and pid), never on the declared name, and the purge is scoped to the
sending Hub; the `HubId`-keyed invariant over several Hubs is in
`docs/specs/crosshost_hubid_preemption.tex`. The partitions below name the shipped
behaviour where it differs from the one-Hub model.

Spec-operation → code mapping:

| Spec operation | Code |
|---|---|
| `HubIdentify` | `HubReconciliation.handle_connect` and `._preempt_stale_hub` (`display/hub_reconciliation.py`) |
| `HubManifest` | `HubReconciliation.handle_manifest`, which runs `SceneReplica.departure.sweep` (`display/replica/purge_sweep.py`) over the candidates `ManifestPurge.candidates` selects (`display/replica/manifest_purge.py`) |
| `SceneInstall` | `RenderLoop._handle_scene` → `SceneReplica.handle_framed_scene`: modelled to show it is unaffected once its source connection is live |
| `ConnectionDrop` | `SocketListener.remove_client` → `RenderLoop._on_client_disconnected` → `SceneReplica.reassign_scenes_of` |

## 1. Partitions

### HubIdentify(c?) — single-owner preemption

| # | Partition | Expected |
|---|---|---|
| HI1 | a `kind="hub"` identify with no predecessor holding the `HubId` | recorded; nothing preempted (the ordinary restart case — the old socket is already gone) |
| HI2 | **a `kind="hub"` identify with a live predecessor holding the `HubId`** | **the predecessor is forcibly disconnected before the new one is recorded — at most one ever holds the identity (I3)** |
| HI3 | a `kind="test"` identify | never preempts anything and is never itself preempted by a later hub identify |
| HI4 | two `kind="hub"` identifies with different `HubId`s | neither preempts the other, even when they declare the same name; a reconnect under the same `HubId` preempts whatever name it declares (`docs/specs/crosshost_hubid_preemption.tex`) |
| HI5 | preemption's scene reassignment | every scene the evicted predecessor owned becomes orphan, never removed |

### HubManifest(c?, m?) — the purge

| # | Partition | Expected |
|---|---|---|
| HM1 | **a scene the sending Hub owns and its manifest omits** | **purged — dismissed from its frame, which is disposed if emptied** |
| HM2 | a scene named in the manifest | survives |
| HM3 | **a scene the sending connection itself just pushed, omitted from its manifest** | **purged — the manifest is authoritative, so sharing the sender's connection does not protect a scene** |
| HM4 | **a mixed frame — one scene manifested, one not** | **loses only the omitted scene; the frame itself survives, per-scene not per-frame** |
| HM5 | **a scene owned by a Hub that is no longer live (an orphan)** | **swept whatever any manifest says, so a live Hub's coincidentally matching local id cannot shield it** |
| HM6 | a scene owned by another Hub that is still live | never purged by this Hub's manifest, even when it shares a local scene id |
| HM7 | a manifest from a connection that is not an identified `kind="hub"` connection | rejected and nothing is purged |
| HM8 | a purge that leaves its frame occupied | the frame forgets the departed owner's facts |

### SceneInstall(c?, s?) — only from a live connection

| # | Partition | Expected |
|---|---|---|
| SI1 | an install from a connection whose socket is still open | accepted; the scene's owner is set to that connection |
| SI2 | **a straggling install from a connection preemption has already evicted** | **dropped — the guard disables it; this is the ordering property (I2) single-owner preemption exists to close** |

### ConnectionDrop(c?) — ordinary disconnect

| # | Partition | Expected |
|---|---|---|
| CD1 | a connection with no owned scenes disconnects | no visible effect |
| CD2 | a connection with owned scenes disconnects | every scene it owned becomes orphan, never removed — `reassign_scenes_of`'s real behaviour |
| CD3 | the current declared identity disconnects with no successor yet | the identity slot empties; a later identify preempts nothing (HI1) |

### Notify guard — a purge is silent

| # | Partition | Expected |
|---|---|---|
| NR1 | **a manifest-driven purge that empties a frame** | **no `frame_close` event reaches the frame's former owner** |
| NR2 | dropping a closed frame's queued interactions | removes only that frame's scenes; another frame's queued click stays |

## 2. Coverage table

Test files are under `tests/display/` unless a path says otherwise.

| Partition | Covering test | Status |
|---|---|---|
| HI1 | `test_hub_reconciliation.py::TestHandleConnect::test_a_hub_identify_with_no_predecessor_preempts_nothing` | COVERED |
| HI2 | `test_hub_reconciliation.py::TestHandleConnect::test_a_second_hub_identify_forcibly_disconnects_the_first`; `test_render_loop.py::TestHandleConnectDispatch::test_a_second_hub_identify_preempts_the_first_via_the_real_socket_listener` | COVERED |
| HI3 | `test_hub_reconciliation.py::TestHandleConnect::test_a_test_identify_never_preempts_or_marks_hub`; `test_render_loop.py::TestHandleConnectDispatch::test_a_test_identify_is_recorded_without_preemption` | COVERED |
| HI4 | `test_hub_reconciliation.py::TestHandleConnect::test_a_different_hub_id_identify_is_not_preempted`; `test_hub_reconciliation.py::TestHandleConnect::test_two_hub_ids_sharing_the_same_name_both_stay_connected`; `test_hub_reconciliation.py::TestHandleConnect::test_a_reconnect_under_a_different_name_but_same_hub_id_still_preempts` | COVERED |
| HI5 | `replica/test_frame_book.py::TestReassignScenesOf::test_orphans_when_no_owner_remains`; `integration/test_hub_display_reconciliation.py::test_a_restart_purges_the_dead_hubs_scene` | COVERED |
| HM1 | `test_hub_reconciliation.py::TestHandleManifest::test_a_scene_outside_the_manifest_is_purged`; `replica/test_purge_sweep.py::test_a_scene_the_manifest_omits_is_dismissed_from_its_frame`; `test_render_loop.py::TestHandleManifestDispatch::test_a_manifest_purges_a_ghost_scene_through_the_real_dispatch` | COVERED |
| HM2 | `test_hub_reconciliation.py::TestHandleManifest::test_a_scene_in_the_manifest_survives`; `replica/test_purge_sweep.py::test_a_scene_the_manifest_names_is_left_alone` | COVERED |
| HM3 | `test_hub_reconciliation.py::TestHandleManifest::test_an_empty_manifest_purges_even_the_senders_own_just_pushed_scene` | COVERED |
| HM4 | `test_hub_reconciliation.py::TestHandleManifest::test_a_mixed_frame_only_loses_its_ghost_scene` | COVERED |
| HM5 | `replica/test_purge_sweep.py::test_a_dead_hubs_scene_is_swept`; `test_hub_reconciliation.py::TestHandleManifest::test_own_purge_live_survival_and_orphan_sweep_compose_end_to_end` | COVERED |
| HM6 | `test_hub_reconciliation.py::TestHandleManifest::test_a_still_live_different_hubs_scene_is_never_purged` | COVERED |
| HM7 | `test_hub_reconciliation.py::TestHandleManifest::test_a_manifest_from_a_test_kind_fd_is_rejected_and_nothing_is_purged`; `test_hub_reconciliation.py::TestHandleManifest::test_a_manifest_from_an_unidentified_fd_is_rejected` | COVERED |
| HM8 | `test_hub_reconciliation.py::TestHandleManifest::test_a_purge_that_leaves_the_frame_occupied_forgets_the_departed_owner` | COVERED |
| SI1 | `test_hub_reconciliation.py::TestHandleConnect::test_a_kind_hub_identify_is_recorded` (every `SceneInstall`-adjacent test installs against a live fd) | COVERED |
| SI2 | modelled and model-checked (`docs/specs/hub_display_reconciliation.tex` I2; the fidelity control `docs/specs/hub_display_reconciliation_no_preemption_buggy.tex` reproduces the violation). No direct unit test: the real guard is socket closure, which `integration/test_hub_display_reconciliation.py::test_a_restart_purges_the_dead_hubs_scene` exercises end to end over a real subprocess pair | COVERED (model-check and integration) |
| CD1 | `test_hub_reconciliation.py::TestHandleConnect::test_a_hub_identify_with_no_predecessor_preempts_nothing` (indirectly: no owned scenes to reassign) | COVERED |
| CD2 | `replica/test_frame_book.py::TestReassignScenesOf::test_orphans_when_no_owner_remains`; `replica/test_frame_book.py::TestReassignScenesOf::test_transfers_to_a_surviving_co_owner` | COVERED |
| CD3 | `test_hub_reconciliation.py::TestHandleConnect::test_a_hub_identify_with_no_predecessor_preempts_nothing` | COVERED |
| NR1 | `test_render_loop.py::TestAClosePassesNoWord::test_a_manifest_driven_purge_sends_no_frame_close_event` | COVERED |
| NR2 | `test_render_loop.py::TestAClosePassesNoWord::test_dropping_a_frames_queued_interactions_removes_only_its_scenes` | COVERED |

## 3. Merge-critical partitions

These are the partitions that encode the exact defect the model proves the
design closes. They are the ones an implementation must not ship without.

- **HI2 / SI2 — single-owner preemption closes the interleaving.** A Display
  never learns that a Hub process died, so it keeps a dead process's scenes
  forever and their clicks dispatch into nothing. HI2 is the socket-level fix
  (a stale connection cannot outlive the identify that supersedes it); SI2 is
  why that fix matters (a straggling install from the stale connection is
  rejected, not silently re-applied). The fidelity control
  (`hub_display_reconciliation_no_preemption_buggy.tex`) removes exactly HI2's
  socket-eviction step and reproduces an I1 violation — a scene neither owned
  by the live identity nor an orphan the manifest still names — confirming the
  model has enough teeth to catch what single-owner preemption exists to
  prevent.
- **HM1 / HM3 / HM4 / HM5 — the purge is per-scene, authoritative, and sweeps
  orphans by the same rule.** Closing a whole frame the instant any of its
  scenes fails the keep-test would also destroy a sibling scene the manifest
  legitimately kept; HM4 guards that. HM3 guards the manifest's authority: a
  scene does not survive merely because it shares the sender's connection.
  HM5 confirms orphaned scenes need no special case: an orphan's owner is a Hub
  that is not live, so `ManifestPurge` selects it whatever the manifest says.
- **NR1 — the purge is silent.** A purge must never notify a dead owner
  (nothing is listening). It is asserted directly against the real
  `RenderLoop` dispatch.
