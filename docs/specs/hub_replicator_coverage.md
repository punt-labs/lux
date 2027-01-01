# Hub Replicator: Test-Partition Coverage Audit

Companion to `docs/specs/hub_replicator.tex`. Derives the test partitions (Test
Template Framework style) from the Z operation schemas, then maps them against
the tests that cover them, exactly as `docs/specs/display_lifecycle_coverage.md` maps
its spec to `tests/display/connection/test_socket_binder.py` and
`tests/service/test_display_paths.py`. The worker, its dirty signal, and the
store lock are covered by `tests/wire/model/test_hub_replicator.py`,
`tests/wire/model/test_dirty_signal.py`, and
`tests/wire/model/test_store_lock.py`. The clear partitions (CL1, CL2) are
covered by the clear tool's tests in `tests/test_tools.py` and
`tests/operations/test_scene_operations.py`, and the real bounded-send time
limit behind P3/P4 is measured by the `SO_SNDTIMEO` probe test in
`tests/kernel/test_send_timeout.py`. The menu leg (MN1–MN12) is exercised
against a fake sender and a real `HubMenuRegistry`: the signal-level partitions
(MN1–MN3, MN5) by `tests/wire/model/test_dirty_signal.py`, the send and
failure-recovery partitions (MN4, MN6–MN11) by
`tests/wire/model/test_hub_replicator.py`, and the recovery-level menu re-mark,
including the scene-only-respawn headline (MN12), by both
`tests/wire/model/test_hub_replicator.py` and
`tests/wire/model/test_recovery.py`.

The bar is that the spec's partitions are each covered by a test, not merely
that the model-check passed.

A clear marks each scene it emptied dirty, and the worker blanks each one
into its own frame like any other emptied scene. There is no whole-display
clear flag and no whole-display blank, so the partitions below have no
cleared-flag cases.

A scene send resolves the frame-info popup's owner facts for the frame its
snapshot captured (`SceneSnapshot.push` passes the snapshot's own `frame_id` to
`FrameOwnerFactsReader.facts_for_frame`), not for the scene's live frame, so a
re-show between the snapshot and the facts read cannot attach one frame's owner
to another frame's resend
(`tests/operations/test_canonical_frame_owner.py::TestAReplicatorSendRacingAReshow`).
The facts resolution reads the store after the snapshot's lock is released and
before the client lock, so I3 (the store lock and the client send lock are
never held together) holds, and owner facts are not part of the model's state.
Installing a scene into a different frame marks the scenes still in the frame it
left dirty, so the next push for that frame carries its new canonical owner's
facts (`tests/operations/test_canonical_frame_owner.py::TestAMoveOutOfAFrameNeedsNoManualResend`,
`tests/operations/test_scene_installer.py`); these are further instances of the
`MarkDirty` operation (`dirty' = dirty \cup {s?}`, partitions M3, M5, D2, D3).

The connection registry's connect-success hook (`_connect_and_reconcile`,
`hub/clients.py`) declares the Hub's manifest and marks the live scene ids plus
the menu dirty on every fresh socket connect. `SendRecovery` redials through
that hook after a heal (`self._clients.asks()`) and itself re-marks the failed
batch's scenes and the menu (`SendRecovery._repaint`), because a scene the batch
emptied has no roots and is absent from the live set. The model's `Remark` and
`Reconn` operations are the union of the two.

Spec-operation → code mapping (concrete methods are named where the code fixes
them):

| Spec operation | Code |
|---|---|
| `ReplaceBegin` / `ReplaceCommit` | a mutation under the store write lock: `HubDisplay.replace_scene` / `HubSceneWriter.apply`, then `replicator.mark_dirty` |
| `EmptyScene` | a scene emptied by an update to nothing or by a departed session, then `replicator.mark_dirty` |
| `ClearStore` | `HubSceneWriter.clear` removes the caller's roots, then `SceneClearer.clear` calls `replicator.mark_dirty` for each emptied scene |
| `Wake` / `Drain` | the worker's condition wait, the 16 ms coalesce, and the drain of the dirty set and the menu flag into a `DrainedBatch` |
| `MarkMenus` | a menu or callback change in the operations layer (`operations/menus.py`, `operations/callbacks.py`) + `replicator.mark_menus` — queue-only, no I/O |
| `SendMenusBegin` / `MenuSendOk` | the fresh `MenuReader.wire_snapshot()` and `CallbackMenuReader.callback_menu_wire()` reads, then `set_menu` (agent bar) and `set_callback_menus` (callback submenus) |
| `MenuSkip` | a cycle whose batch carried no menu change — the worker sends no menu |
| `MenuSendStuck` / `MenuSendDead` | the menu push raising `BlockingIOError` / `OSError`, healed exactly as a scene send |
| `Snap` | the store's `SceneReader.snapshot(scene)` — a deep copy of the roots taken under the read lock |
| `SendBegin` / `SendOk` | the time-limited send that succeeds; an emptied scene is sent with no roots, which blanks its frame |
| `SendStuck` | the send raising `BlockingIOError` (send timeout, `SO_SNDTIMEO`) |
| `SendDead` | the send raising `OSError` (`ECONNRESET`/`EPIPE`) |
| `Reap` / `Ensure` | `SendRecovery._heal` reaps a wedged local display (`DisplayLifecycle.reap`) and drops the dial; the display's supervisor respawns it and `clients.asks()` redials |
| `Remark` | the connect-success hook's live-scene re-mark plus `SendRecovery._repaint` (the batch's scenes and the menu) |
| `Reconn` | `clients.drop(dial)` and the redial on the dead-peer path, re-marking as `Remark` does |
| `CycleFail` | `SendRecovery.restore` after a non-socket error or a failed heal |
| `ProcDone` | the worker returning to the condition wait |
| `DisplayWedge` / `DisplayCrash` | the display ceasing to read / the display process dying |
| `ShutdownReq` / `Flush` | luxd stopping; the worker's final bounded flush |
| `Restart` | luxd starting again |

## 1. Partitions

### ReplaceBegin(m?, s?) / ReplaceCommit(m?) — the store mutation under the write lock

| # | Partition | Expected |
|---|---|---|
| M1 | write lock free, worker not snapshotting → acquire, scene goes `vtorn` | lock taken, scene mid-replace |
| M2 | second mutator wants the lock while the first holds it | blocks until release — never two writers |
| M3 | commit installs `vlive` and marks the scene dirty in one step | dirty gains the scene; lock released |
| M4 | mutator acquires while the worker holds the read lock | not enabled until the worker releases (reader-writer exclusion) |
| M5 | two scenes mutated across two acquire/commit pairs | both end `vlive`, both dirty |

### ClearStore — clear empties the caller's scenes and marks each dirty

| # | Partition | Expected |
|---|---|---|
| CL1 | clear from a populated store | every owned scene `vempty`, each marked dirty |
| CL2 | clear while the display is down | store empties regardless — clear never depends on the display |
| CL3 | clear then a `show` of one scene, both before the worker drains | the scene is sent once, with the store's current value: the new scene survives |
| CL4 | a `show` then clear, both before the worker drains | the scene is sent empty: its frame is blanked and the store is empty |

### Wake / Drain — coalescing and the atomic take of dirty + menu flag

| # | Partition | Expected |
|---|---|---|
| D1 | idle worker, nothing dirty and no menu change | stays asleep (Wake not enabled) |
| D2 | **many marks of one scene before the drain** | **one batch entry — coalesced to a single push** |
| D3 | marks of two scenes before the drain | both drained in one batch |
| D4 | a mark that lands after the drain | carried to the next cycle, not this one |
| D5 | drain takes the dirty set and the menu flag together | both reset; the menu flag is carried for the cycle |

### Snap — snapshot the latest store value under the read lock

| # | Partition | Expected |
|---|---|---|
| S1 | read lock free (no writer) → copy the scene's current value | snapshot equals the store's latest committed value |
| S2 | **a mutator holds the write lock (`vtorn`)** | **Snap not enabled — the worker never copies a torn value** |
| S4 | scene mutated many times before Snap | the value copied is the newest, not a mid-burst one |

### SendBegin / SendOk / SendStuck / SendDead — the time-limited send

| # | Partition | Expected |
|---|---|---|
| P1 | release the read lock, then take the client lock | the two locks are never held together |
| P2 | display up → send succeeds | display now shows the copied value; scene leaves the batch |
| P3 | **display wedged → `BlockingIOError`** | **client lock released within the time limit; go to reap** |
| P4 | **display dead → `OSError`** | **client lock released; go to reconnect** |
| P5 | display wedges after the snapshot but before the send | detected as `BlockingIOError` on the send |
| P6 | a mutator runs while the worker is stuck in the send | the mutator makes progress — never blocked on the send |

### Reap / Ensure / Remark — reap and respawn after a send timeout

| # | Partition | Expected |
|---|---|---|
| K1 | wedged display is killed before a fresh one is started | respawn follows the kill — never two live displays |
| K2 | **respawn with live scenes in the store** | **every live scene re-marked; display repainted to the store's state** |
| K3 | **respawn with an empty store** | nothing to repaint; display stays empty, consistent |
| K4 | the scene that was in flight when the send failed | re-covered by the re-mark of every live scene |
| K5 | a mutation lands during reap/respawn | picked up after respawn; latest state pushed |
| K6 | `client.close()` after respawn | the next send binds the fresh connection, same cycle |

### Reconn — the dead-peer path

| # | Partition | Expected |
|---|---|---|
| RC1 | **`OSError` → close and reconnect, no kill** | connection re-established; nothing terminated |
| RC2 | the in-flight scene on the dead-peer path | re-queued so nothing drained is dropped |
| RC3 | `OSError` where the peer process is truly gone (fresh empty display) | **must re-mark every live scene, as the reap path does — else a lost update** (see spec §Verification) |
| RC4 | `OSError` on the blank of a cleared scene, then a same-display reconnect | the scene is re-queued with the batch; the retry blanks it, never leaving the old scene on screen |

### MarkMenus / Wake / Drain — the menu flag through the signal

The menu flag is payload-less: a mutator sets it, and the worker reads the
registry fresh at send time.

| # | Partition | Expected |
|---|---|---|
| MN1 | **many `mark_menus` before the drain** | **coalesced to one flag — one menu push, not one per mark** |
| MN2 | drain takes the menu flag alongside the dirty set | `menusDirty` reset; `batchMenus` carried for the whole cycle |
| MN3 | idle worker, only a menu change pending (nothing dirty) | wakes and drains — `Wake` fires on `menusDirty` alone |

### SendMenus / MenuSkip — the fresh-read menu push

| # | Partition | Expected |
|---|---|---|
| MN4 | batch carried a menu change, display up | **both the agent bar (`set_menu`) and the callback submenus (`set_callback_menus`) pushed from a fresh registry read** |
| MN5 | batch carried no menu change | the menu send is skipped; the client is never touched for menus |
| MN6 | the registry changed again after the batch was drained | the fresh read at send ships the current state; there is no drained payload to go stale |

### Menu send failure and recovery — I6

| # | Partition | Expected |
|---|---|---|
| MN7 | **menu push raises `OSError` (dead peer)** | **reconnect; the menu flag is re-marked; the next send re-reads the registry and re-delivers** |
| MN8 | menu push raises `BlockingIOError` (wedged) | reap/respawn; the menu flag is re-marked; re-delivered on the healed display |
| MN9 | **a menu change lands while a failed send is in flight** | **the re-mark plus the fresh re-read ship the newest; a drained (stale) menu is never re-sent (payload-less)** |
| MN10 | a generic (non-socket) error strikes the menu send | `CycleFail` restores the menu flag and backs off; nothing dropped |
| MN11 | **at rest after any menu cycle** | **the display shows the current menu (I6): a marked change was delivered, or it is still marked and the system is not at rest** |
| MN12 | **a scene-only failure triggers a reap or reconnect** | **the display-replacing heals re-mark the menu unconditionally, so the fresh display's blanked agent bar is re-pushed from a fresh registry read even though the failed batch carried no menu change** |

### Recovery resilience — the recovery step itself fails

Each partition is covered against the real worker.

| # | Partition | Expected |
|---|---|---|
| RR1 | reap/ensure raises (an unspawnable display) or the send raises a non-socket error | the drained batch is restored (re-marked) and the worker backs off, so nothing is lost and the worker never spins |
| RR2 | the display recovers on the retry after a transient respawn failure | the restored batch repaints once the display is back |
| RR3 | a cycle whose send failed and recovery handled (connect-ok, send-refused) | still counts as a failure: the delay grows to throttle the retry, and a genuinely clean cycle resets it |

### Blank on empty — an emptied scene disappears from the display

Each partition is covered against the real worker.

| # | Partition | Expected |
|---|---|---|
| BL1 | a scene emptied by a clear, by an update to nothing, or by a departed session is marked dirty | pushed with no roots to blank its own frame, using the frame it was shown in |
| BL3 | a connection drops | its scenes are left standing and nothing is blanked or marked: departure releases ownership, never content |
| BL4 | the worker blanks an emptied scene | the scene's presentation is forgotten once the blank lands, so the frame map does not grow for the process lifetime |
| BL5 | a clear empties the scenes | each cleared scene keeps its presentation until the replicator has blanked it, then forgets it, so a churning-id clear workload does not grow the frame map |
| BL6 | a re-show lands during the blank send | the reclaim re-checks rootless under the lock; the scene now has roots, so its new frame is kept, not clobbered |
| BL7 | one scene blanks while another in the same cycle fails | the reclaim is deferred to a clean cycle, so the requeued scene's retry blanks into the recorded frame, never the default |
| BL8 | one owner clears a scene another owner still holds a root in | the survivor's frame is kept; only a scene the clear leaves empty is forgotten |

### ProcDone — ending the cycle

| # | Partition | Expected |
|---|---|---|
| E3 | batch drained | worker returns to the wait |

### DisplayWedge / DisplayCrash — display failure detection

| # | Partition | Expected |
|---|---|---|
| F1 | display stops reading while up | next send raises `BlockingIOError` |
| F2 | display process dies while up | next send raises `OSError` |
| F3 | display fails while nothing is dirty | no send, no spurious recovery |

### ShutdownReq / Flush / Restart — clean shutdown

| # | Partition | Expected |
|---|---|---|
| SH1 | **a stop while a send is in flight** | **the send completes before the worker exits; the stop joins cleanly** |
| SH2 | a send fails during the shutting cycle | best-effort — the display is left as-is: no reap, no reconnect, no re-mark |
| SH3 | shutdown with nothing pending | stop immediately |
| SH4 | luxd restarts after a stop | a fresh replicator over the same store — idle, then sends on the first mark |
| SH5 | a start after any stop, even before the worker ran | raises loudly — the stop latched the signal shutting, so a restart cannot spawn a silently dead worker |

## 2. Coverage table

Each partition names the test that exercises it against the real mechanism
(fake display ports, real store and locks), the same discipline the
display-lifecycle audit applied.

| Partition | Covering test | Status |
|---|---|---|
| M1 | test_hub_replicator::test_the_worker_snapshot_waits_for_a_mutation_to_commit | COVERED |
| M2 | test_store_lock::test_a_second_thread_blocks_while_the_lock_is_held | COVERED |
| M3 | test_hub_replicator::test_a_dirty_scene_is_sent_to_the_display | COVERED |
| M4 | test_hub_replicator::test_the_worker_snapshot_waits_for_a_mutation_to_commit | COVERED |
| M5 | test_dirty_signal::test_two_scenes_drain_in_one_batch | COVERED |
| CL1 | test_scene_operations::test_clear_empties_every_owned_scene_and_marks_each_dirty; test_tools::TestClearTool::test_clear_empties_hub_store_and_marks_the_scene_dirty | COVERED |
| CL2 | test_tools::TestClearIsDisplayIndependent::test_clear_empties_the_store_and_signals_a_scene_blank | COVERED |
| CL3 | test_hub_replicator::test_the_resend_carries_the_stores_current_value | COVERED |
| CL4 | test_hub_replicator::test_an_emptied_scene_is_blanked_into_its_frame | COVERED |
| D1 | test_dirty_signal::test_an_idle_signal_blocks_until_a_mark_arrives | COVERED |
| D2 | test_dirty_signal::test_many_marks_of_one_scene_coalesce_to_a_single_entry | COVERED |
| D3 | test_dirty_signal::test_two_scenes_drain_in_one_batch | COVERED |
| D4 | test_dirty_signal::test_a_mark_after_the_drain_is_carried_to_the_next_cycle | COVERED |
| D5 | test_dirty_signal::test_drain_takes_menus_alongside_dirty_and_resets | COVERED |
| S1 | test_hub_replicator::test_a_dirty_scene_is_sent_to_the_display | COVERED |
| S2 | test_hub_replicator::test_the_worker_snapshot_waits_for_a_mutation_to_commit | COVERED |
| S4 | test_hub_replicator::test_a_dirty_scene_is_sent_to_the_display | COVERED |
| P1 | test_hub_replicator::test_a_mutator_makes_progress_while_the_worker_is_stuck_sending | COVERED |
| P2 | test_hub_replicator::test_a_dirty_scene_is_sent_to_the_display | COVERED |
| P3 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| P4 | test_hub_replicator::test_a_dead_peer_reconnects_without_reaping | COVERED |
| P5 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| P6 | test_hub_replicator::test_a_mutator_makes_progress_while_the_worker_is_stuck_sending | COVERED |
| K1 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| K2 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| K3 | test_hub_replicator::test_recovery_of_an_emptied_store_repaints_nothing | COVERED |
| K4 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| K5 | test_hub_replicator::test_a_mutation_during_recovery_is_repainted_after_respawn | COVERED |
| K6 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| RC1 | test_hub_replicator::test_a_dead_peer_reconnects_without_reaping | COVERED |
| RC2 | test_hub_replicator::test_a_dead_peer_reconnects_without_reaping | COVERED |
| RC3 | test_hub_replicator::test_a_dead_peer_reconnects_without_reaping | COVERED |
| RC4 | test_hub_replicator::test_a_dead_peer_reconnects_without_reaping; test_hub_replicator::test_an_emptied_scene_is_blanked_into_its_frame | COVERED |
| RR1 | test_hub_replicator::test_a_recovery_failure_restores_the_batch_and_retries | COVERED |
| RR2 | test_hub_replicator::test_a_recovery_failure_restores_the_batch_and_retries | COVERED |
| RR3 | test_hub_replicator::test_a_recovered_cycle_backs_off_and_a_clean_cycle_resets | COVERED |
| BL1 | test_hub_replicator::test_an_emptied_scene_is_blanked_into_its_frame | COVERED |
| BL3 | test_lifecycle::test_disconnect_leaves_the_sessions_scenes_standing; test_hub_display_frames::test_drop_connection_leaves_the_scenes_standing | COVERED |
| BL4 | test_hub_replicator::test_blanking_an_emptied_scene_reclaims_its_presentation; test_hub_replicator::test_a_failed_blank_is_re_marked_then_retried_and_the_frame_reclaimed | COVERED |
| BL5 | test_hub_display_frames::test_clear_keeps_each_emptied_scenes_frame_for_the_replicator_to_blank; test_hub_replicator::test_blanking_an_emptied_scene_reclaims_its_presentation | COVERED |
| BL6 | test_hub_replicator::test_a_reshow_during_the_blank_send_keeps_its_new_presentation | COVERED |
| BL7 | test_hub_replicator::test_a_requeued_blank_targets_the_recorded_frame | COVERED |
| BL8 | test_hub_display_frames::test_clear_keeps_the_frame_of_a_scene_a_survivor_still_holds | COVERED |
| E3 | test_hub_replicator::test_a_dirty_scene_is_sent_to_the_display | COVERED |
| F1 | test_hub_replicator::test_a_wedged_display_is_reaped_respawned_and_repainted | COVERED |
| F2 | test_hub_replicator::test_a_dead_peer_reconnects_without_reaping | COVERED |
| F3 | test_dirty_signal::test_an_idle_signal_blocks_until_a_mark_arrives | COVERED |
| SH1 | test_hub_replicator::test_a_stop_flushes_a_send_in_flight_then_exits | COVERED |
| SH2 | test_recovery::test_a_shutdown_flush_heals_nothing | COVERED |
| SH3 | test_dirty_signal::test_stop_with_nothing_pending_returns_shutting_at_once | COVERED |
| SH4 | test_hub_replicator::test_a_fresh_replicator_after_a_stop_starts_idle_and_works | COVERED |
| SH5 | test_hub_replicator::test_a_stop_before_start_makes_start_raise; test_hub_replicator::test_restarting_a_stopped_replicator_raises | COVERED |
| MN1 | test_dirty_signal::test_many_menu_marks_coalesce_to_a_single_flag | COVERED |
| MN2 | test_dirty_signal::test_drain_takes_menus_alongside_dirty_and_resets | COVERED |
| MN3 | test_dirty_signal::test_an_idle_signal_wakes_on_a_menu_mark_alone | COVERED |
| MN4 | test_hub_replicator::test_menu_state_is_pushed_from_a_fresh_registry_read; test_hub_replicator::test_callback_submenus_are_pushed_on_a_menu_change | COVERED |
| MN5 | test_dirty_signal::test_a_batch_without_a_menu_mark_carries_no_menu_flag | COVERED |
| MN6 | test_hub_replicator::test_menu_state_is_pushed_from_a_fresh_registry_read | COVERED |
| MN7 | test_hub_replicator::test_a_menu_change_during_a_failed_send_wins_over_the_stale_state | COVERED |
| MN8 | test_hub_replicator::test_a_wedged_menu_send_is_reaped_and_the_bar_re_delivered | COVERED |
| MN9 | test_hub_replicator::test_a_menu_change_during_a_failed_send_wins_over_the_stale_state | COVERED |
| MN10 | test_hub_replicator::test_a_generic_menu_send_error_restores_the_flag_and_retries | COVERED |
| MN11 | test_hub_replicator::test_a_menu_change_during_a_failed_send_wins_over_the_stale_state | COVERED (I6 exercised for the dead-peer path; proven exhaustively by model-check) |
| MN12 | test_hub_replicator::test_a_scene_only_reap_re_pushes_the_agent_bar; test_recovery::test_recovery_re_marks_the_menu_even_for_a_scene_only_batch | COVERED |

The race test named above (`test_a_menu_change_during_a_failed_send_wins_over_the_stale_state`)
is the exact interleaving MN9 requires: mark v1, hold and provably enter the
first send, land v2 during the hold, release so the send fails (`OSError`),
recovery re-marks the flag, and the next send re-reads the registry — v2 ships
and v1 was never recorded. It is the payload-less design's proof against the
recovery-clobber regression, and it covers MN7 and MN9 on the dead-peer path.
The wedged/reap menu counterpart (MN8) is covered by
`test_a_wedged_menu_send_is_reaped_and_the_bar_re_delivered`, the
generic-failure counterpart (MN10) by
`test_a_generic_menu_send_error_restores_the_flag_and_retries`, the
signal-level menu coalesce/drain/wake (MN1–MN3) and the empty-menu skip (MN5)
by the menu tests in `test_dirty_signal.py`, and the scene-only-respawn
headline (MN12) by `test_a_scene_only_reap_re_pushes_the_agent_bar` plus
`test_recovery::test_recovery_re_marks_the_menu_even_for_a_scene_only_batch`.
MN11's full-state guarantee rests on the model-check, with its dead-peer path
also exercised directly.

## 3. Merge-critical partitions

These are the partitions that encode the exact defects the model proves the
design closes. They are the ones an implementation must not ship without.

- **S2 — the torn read.** A mutator holds the write lock (`vtorn`) and the
  worker's snapshot must not fire. This is the store-lock reason for being; the
  model's fidelity variant (spec §Fidelity) makes the torn read reachable when
  the read-lock exclusion is removed. The test stands up a mutation mid-replace
  and asserts the worker's snapshot blocks until the write lock releases, and
  never copies a half-updated tree.
- **P3 / P4 — the two send failures.** `BlockingIOError` and `OSError` are
  handled differently (reap-respawn versus reconnect) and are caught in that
  order because `BlockingIOError` is an `OSError`. The probe test
  `tests/kernel/test_send_timeout.py::test_a_send_to_a_never_reading_peer_fails_within_the_ceiling`
  confirms the real send time limit stays under its ceiling on the test
  machine, because the bytes packed for `SO_SNDTIMEO` do not mean the same
  limit on every platform.
- **P6 — agent-path liveness.** A mutator completes a full replace while the
  worker is stuck sending to a wedged display. This is the whole point of the
  replicator: no mutator waits on the send.
- **K2 / K4 — no lost update across respawn.** A fresh display is empty, so
  every live scene is re-marked; the scene in flight when the send failed is
  re-covered. Without the re-mark the display stays stale.
- **CL1 / CL3 / CL4 — clear is a per-scene change.** A clear marks each
  emptied scene dirty and the worker blanks it into its own frame. A `clear`
  immediately followed by a `show` leaves the new scene on screen because the
  worker sends the store's current value, and a `show` followed by a `clear`
  leaves the scene blank for the same reason.
- **RC3 — dead-peer re-mark.** A real `OSError` may mean the display process
  is gone, so the reconnect path re-marks every live scene, not just the one in
  flight. The spec models the adversarial case, a reconnect onto a display that
  kept its rendered state, so the drained re-mark is what removes an emptied
  scene's stale copy.
- **MN7 / MN9 — the menu re-mark and newest-wins (I6).** A menu change whose
  send fails must be re-marked, or it is delivered once and then lost when the
  cycle heals. The newest-wins half is the payload-less design: the worker
  re-reads the registry fresh at each send, so a stale drained menu can never be
  re-pushed over a newer one. The implementation never carries a drained menu
  payload across a recovery.
- **MN12 — the unconditional heal re-mark (I6).** A reap or reconnect brings up a
  display with no agent bar, and the client handshake replays only the
  callback and World-menu state, never `set_menu`, so the two display-replacing
  heals (`Remark`, `Reconn`) must re-mark the menu *unconditionally* — not keyed
  on `batchMenus`. The spec's third fidelity variant (spec §Fidelity, "the
  blanked agent bar after a scene-only respawn") weakens those two heals back to
  the `batchMenus`-keyed re-mark and reaches a `Quiescent` state with
  `menuShown = clear` — the bar blank though the registry holds one, I6
  violated. `SendRecovery._repaint`'s `mark_menus` closes it. `CycleFail` stays
  conditional (via `SendRecovery.restore`), because it does not replace the
  display, so the menu it already showed is still correct.
