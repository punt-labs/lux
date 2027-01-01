# Commit-on-Idle Reconciliation: Test-Partition Coverage Audit

Companion to `docs/specs/commit_on_idle_reconciliation.tex`. Partitions are derived
from the Z operation schemas (TTF style) and mapped to the tests that cover them.
A partition marked **rejected** is a state the schema's guard excludes; the test
column then names the test that proves the code excludes it too, or says why none
exists. Result: 56 partitions over 15 operations, 35 audited constraints, every
constraint covered, none uncovered. The audit found gaps, each now filled (marked
**added**); a later review added `KeystrokeBlur` and `Cancel` and the settling
rule, a second added `Retire` (a frame that reads an unmoved Hub retires
nothing, invariant 8), a third added `Idle` and `Drain` (the window
drains, invariant 9), and a fourth made an idle frame any frame with the Hub
unmoved on the expected value, and a fifth let `AgentPush` run inside the window (to the expected or a queued value), each with its test.

Test files: `R` = `tests/render/test_input_text_renderer.py`,
`A` = `tests/render/test_continuous_edit_selection.py`,
`D` = `tests/render/test_live_commit_debounce.py`,
`G` = `tests/render/test_commit_gate.py`,
`Q` = `tests/render/test_commit_queue.py`.

Spec operation to code:

| Spec operation | Code |
|---|---|
| `Focus`, `FocusedHonour`, `IdleHonour` | `ContinuousEditArbiter.resolve` / `observe` / `release` |
| `Keystroke` | `observe(edited=True)` plus `CommitGate.fires_while_active(edited=True)` |
| `Commit` | `InputTextRenderer._commit` on deactivation, when `gate.flushes_on_blur()` |
| `BlurNoEdit` | deactivation with a clean buffer: `flushes_on_blur()` is false |
| `KeystrokeBlur` | `CommitGate.flushes_on_blur(edited=changed)` on a deactivation frame |
| `Cancel` | `CommitGate.flushes_on_blur(cancelled=True)`: Escape on a live input |
| `Tick` | the clock read by `LiveCommitDebounce.is_due` |
| `LiveCommit` | `_commit` on an active frame, when `gate.fires_while_active()` |
| `HubEcho` | the Hub applying a commit: its value moves, which `resolve` reads on the next frame |
| `Retire` | `CommitQueue.retire`, called by `ContinuousEditArbiter.resolve` on a frame and `commit` on a commit; the arbiter persists the queue as its `memento()` |
| `Idle` | `CommitQueue.after_frame`: the Hub unmoved on the expected value adds an idle frame |
| `Drain` | `CommitQueue.is_open` (false after `DRAIN_FRAMES` idle frames): `resolve` forgets the record and honours the Hub |
| `AgentPush` | the Hub value moving to a value the field did not commit |

## Partitions

| Operation | Partition | Test |
|---|---|---|
| Focus | unfocused gains focus, no defer | R `TestRendererDefer::test_focus_without_editing_still_honours_a_hub_drive` |
| Focus | with a commit in flight | R `TestRendererLiveCommitEchoWindow::test_refocus_before_the_echo_edits_from_the_last_commit` (**added**) |
| Focus | rejected: already focused | n/a: ImGui reports activation once |
| Keystroke | first edit, q empty | R `TestArbiterResolve::test_editing_defers_to_the_local_buffer` |
| Keystroke | first edit, commit in flight | R `TestRendererRefocusDurability::test_refocus_in_the_echo_window_edits_from_the_committed_base` |
| Keystroke | further edit, dirty clear (live) | R `TestRendererLiveCommitEchoWindow::test_two_live_commits_each_fire_once` (**added**) |
| Keystroke | further edit inside the interval | D `test_a_further_edit_restarts_the_interval`; R `TestRendererLiveCommit::test_typing_within_the_interval_does_not_commit` |
| Commit | on-commit, blur after edit | R `TestRendererCommit::test_deactivate_after_edit_fires_once_with_the_final_text` |
| Commit | live, blur inside interval flushes | R `TestRendererLiveCommit::test_blur_inside_the_interval_flushes_the_dirty_buffer` |
| Commit | commit already in flight | R `TestRendererPostCommit::test_edit_in_the_window_wins_over_the_pending_commit` |
| Commit | rejected: dirty clear | R `TestRendererLiveCommit::test_blur_after_a_debounced_commit_fires_nothing_more` |
| Commit | rejected: `#q = MAXQ` | n/a: a state-space bound of the model; the code queue is unbounded; the model is checked again at `MAXQ = 3` |
| KeystrokeBlur | edit and Enter in one frame, nothing pending | R `TestRendererLiveSameFrameEnd::test_edit_and_enter_in_one_frame_from_a_clean_field` (**added**) |
| KeystrokeBlur | edit and blur after a debounced commit | R `TestRendererLiveSameFrameEnd::test_edit_and_enter_in_one_frame_commits_the_new_text` (**added**); G `test_this_frames_edit_is_flushed_even_when_nothing_is_pending` |
| Cancel | Escape with an unsent edit | R `TestRendererLiveEscape::test_escape_with_an_edit_pending_sends_nothing`, `test_the_box_returns_to_what_was_sent` (**added**) |
| Cancel | Escape with everything sent | R `TestRendererLiveEscape::test_escape_with_everything_sent_sends_nothing` (**added**) |
| Cancel | rejected: on-commit mode | G `TestGateFor::test_escape_does_not_change_an_on_commit_gate` |
| BlurNoEdit | focused, never edited | R `TestRendererBlurWithoutEdit::test_blur_without_an_edit_fires_nothing` (**added**) |
| BlurNoEdit | live, already committed | R `TestRendererLiveCommit::test_blur_after_a_debounced_commit_fires_nothing_more` |
| BlurNoEdit | rejected: dirty set | R `test_blur_inside_the_interval_flushes_the_dirty_buffer` (blur of a dirty buffer is `Commit`) |
| Tick | live, dirty, quiet below DEBOUNCE | D `test_an_edit_is_not_due_immediately` |
| Tick | rejected: on-commit mode | G `TestOnCommitGate::test_never_fires_while_active` |
| LiveCommit | quiet = DEBOUNCE, field stays editing | R `TestRendererLiveCommit::test_the_field_keeps_deferring_across_its_own_commit` |
| LiveCommit | commit in flight | R `TestRendererLiveCommitEchoWindow::test_two_live_commits_each_fire_once` (**added**) |
| LiveCommit | quiet one short (`early`) | D `test_an_edit_is_due_after_the_interval` brackets it with `test_an_edit_is_not_due_immediately` |
| LiveCommit | rejected: dirty clear | R `TestRendererLiveCommit::test_one_commit_per_pause_not_one_per_frame` |
| HubEcho | one of one: window closes | A `TestArbiterPipelinedCommits::test_final_echo_settles_on_the_hub_value` |
| HubEcho | one of two: later commit stays | A `test_intermediate_echo_keeps_the_last_committed_value`; R `TestRendererLiveCommitEchoWindow::test_idle_after_blur_keeps_the_last_commit_through_intermediate_echoes` (**added**) |
| HubEcho | coalesced (n? = 2) | A `test_coalesced_echo_retires_the_commits_it_skips` |
| HubEcho | last queued value echoes: settled, a later agent push honoured | A `test_the_window_settles_when_the_last_queued_value_echoes` (**added**), `test_a_lagging_hub_does_not_grow_the_record_without_bound` (asserts the bound while the record is open) |
| HubEcho | echoes landing during editing: `commit` retires them, the record stays bounded | A `test_echoes_landing_during_editing_bound_the_record` (**added**) |
| HubEcho | echo while editing defers | R `TestRendererLiveCommit::test_the_field_keeps_deferring_across_its_own_commit` |
| Retire | Hub moved to the oldest commit | Q `test_retire_drops_the_echoed_commit_and_every_older_one`; A `test_intermediate_echo_keeps_the_last_committed_value` |
| Retire | Hub moved past commits (coalesced) | A `test_coalesced_echo_retires_the_commits_it_skips` (asserts the record holds only the last commit) |
| Retire | Hub moved to a value queued twice: first position | Q `test_retire_drops_the_first_position_of_a_repeated_value`; A `test_an_unmoved_hub_value_also_queued_later_retires_nothing` |
| Retire | rejected: Hub unmoved (`hub = exp`), also queued later | Q `test_retire_of_an_unmoved_hub_keeps_a_later_equal_commit`; A `test_an_unmoved_hub_value_also_queued_later_retires_nothing`, `test_the_window_settles_when_the_last_queued_value_echoes` (the pre-echo frames), `test_a_commit_while_the_hub_stands_still_keeps_the_queue` |
| Retire | rejected: Hub value not queued (an override) | Q `test_rejects_an_agent_override`; A `test_agent_override_between_commits_is_honoured` |
| Idle | Hub unmoved on the expected value, inside the bound | A `test_a_repeated_value_stays_flicker_free_within_the_bound`; Q `test_a_frame_on_the_shown_unmoved_value_adds_an_idle_frame` |
| Idle | Hub unmoved on a value that is not the newest commit (a dropped commit, a push taken for an echo) | Q `test_a_frame_on_an_unmoved_value_counts_whatever_the_newest_commit`; A `test_a_push_taken_for_an_echo_does_not_hold_the_window_open` |
| Idle | a retirement or a commit restarts the count | A `test_a_retirement_restarts_the_idle_count`, `test_a_commit_restarts_the_idle_count` (each idles to one frame short of the bound first, and fails if the restart is removed); Q `test_a_moved_hub_restarts_the_count`, `test_appending_a_commit_restarts_the_count` |
| Drain | the stuck window: a push taken for an echo leaves an older commit queued | A `test_a_push_taken_for_an_echo_does_not_hold_the_window_open` |
| Drain | the bound: the window closes, a later push is shown | A `test_a_window_whose_last_echo_was_invisible_drains`; Q `test_the_bound_closes_the_window` |
| Drain | boundary: one frame short of the bound stays open | A `test_a_window_whose_last_echo_was_invisible_drains` (asserts the record at `DRAIN_FRAMES - 1`); Q `test_one_frame_short_of_the_bound_is_not_drained` |
| Drain | boundary `commit(x, hub=x)`: an invisible echo drains | A `test_commit_value_equal_to_the_hub_drains_after_the_bound`; R `TestArbiterCommitEcho::test_commit_value_equal_to_current_hub_keeps_the_window_open` |
| AgentPush | settled, honoured | R `TestArbiterResolve::test_idle_tracks_the_latest_hub_value` |
| AgentPush | during the window, back to the expected value: the Hub is off the newest commit and the window still drains | A `test_a_push_back_to_the_expected_value_drains_the_window` (**added**; fails under the `hub = last q` guard); Q `test_a_frame_on_an_unmoved_value_counts_whatever_the_newest_commit` |
| AgentPush | during the window, to a queued value: taken for that commit's echo, the window still drains | A `test_a_push_taken_for_an_echo_does_not_hold_the_window_open` |
| AgentPush | during the window, to another value (outside the model) | A `test_agent_override_between_commits_is_honoured` |
| IdleHonour / FocusedHonour | q empty renders hub; q non-empty renders last | R `TestRendererPostCommit::test_idle_after_commit_shows_the_committed_value_until_the_echo`; R `...::test_the_last_echo_returns_the_field_to_the_hub` |

## Fidelity

The fidelity harness is `scripts/models/verify_commit_on_idle_model.sh`. It runs `fuzz -t`
and ProB on the corrected model at set sizes 2 and 3 (every invariant not found, the
`STUCK` reachability witness found, no deadlock, the drain and closed-window formulas true), then on eleven buggy
variants, each a patch of the model in `docs/specs/commit_on_idle_variants/`: no
debounce, echo over live text, blur discards edit, a same-frame edit dropped at
blur, retire on an unmoved Hub, no drain, idle only on the newest commit, an idle
frame that does not count, a closed window that keeps the display, honour raw Hub
and defer on focus. Each variant must make its invariant's goal found, or its
formula false. `tests/test_verify_commit_on_idle_model.py` runs the script against
stub tools in CI, proves every patch applies to the model and that the script
checks each variant; the real run needs `fuzz` and `probcli`
(`make check-models`). See the Fidelity section of the spec.

The queue bound (`CommitQueue.MAX_PENDING`, the model's `MAXQ`) is covered by
`tests/render/test_commit_queue.py::TestBoundedQueue` and
`tests/render/test_continuous_edit_selection.py::TestSustainedCommitsWithNoEcho`.
