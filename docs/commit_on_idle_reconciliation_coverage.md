# Commit-on-Idle Reconciliation: Test-Partition Coverage Audit

Companion to `docs/commit_on_idle_reconciliation.tex`. Partitions are derived
from the Z operation schemas (TTF style) and mapped to the tests that cover them.
A partition marked **rejected** is a state the schema's guard excludes; the test
column then names the test that proves the code excludes it too, or says why none
exists. Result: 42 partitions over 12 operations, 29 audited constraints, every
constraint covered, none uncovered. The audit found gaps, each now filled (marked
**added**); a later review added `KeystrokeBlur` and `Cancel` and the settling
rule, each with its test.

Test files: `R` = `tests/render/test_input_text_renderer.py`,
`A` = `tests/render/test_continuous_edit_selection.py`,
`D` = `tests/render/test_live_commit_debounce.py`,
`G` = `tests/render/test_commit_gate.py`.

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
| `HubEcho` | the Hub value moving; `ContinuousEditArbiter.resolve` |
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
| HubEcho | last queued value echoes: settled, a later agent push honoured | A `test_the_window_settles_when_the_last_queued_value_echoes` (**added**), `test_a_lagging_hub_does_not_grow_the_record_without_bound` |
| HubEcho | echo while editing defers | R `TestRendererLiveCommit::test_the_field_keeps_deferring_across_its_own_commit` |
| AgentPush | settled, honoured | R `TestArbiterResolve::test_idle_tracks_the_latest_hub_value` |
| AgentPush | during the window (outside the model) | A `test_agent_override_between_commits_is_honoured` |
| IdleHonour / FocusedHonour | q empty renders hub; q non-empty renders last | R `TestRendererPostCommit::test_idle_after_commit_shows_the_committed_value_until_the_echo`; R `...::test_the_last_echo_returns_the_field_to_the_hub` |

## Fidelity

`.tmp` variants of the model each reproduce their defect under ProB (no
debounce, echo over live text, blur discards edit, a same-frame edit dropped at
blur, honour raw Hub, defer on focus); the corrected model finds none. See the Fidelity section of the spec.
