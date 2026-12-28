# lost_terminal.tex coverage audit

Model: `docs/specs/lost_terminal.tex` (DES-166). Each partition of its
operations and the test that drives the real code through it.

| Operation / partition | Test |
|---|---|
| Sweep: a gone Hub's terminal stays, unavailable | `test_a_dead_hubs_terminal_is_kept_as_unavailable`, `test_the_lost_terminal_keeps_its_space` |
| Sweep: typing with no click reaches no shell (I1) | `test_typing_without_a_click_reaches_neither_shell`, `test_no_key_of_any_kind_reaches_the_other_shell` |
| Click on the unavailable pane | `test_a_click_on_the_old_position_keeps_the_keys_there` |
| Click on another pane | `test_a_click_on_the_other_terminal_moves_typing_there` |
| Show: same process returns | `test_the_same_hub_reconnecting_brings_the_terminal_back` |
| Show: restart replaces the selected pane | `test_a_restarted_hub_takes_the_space_and_the_keys_back` |
| Show: restart replaces an unselected pane | `test_a_return_leaves_a_deliberate_choice_alone` |
| Show: restart before any sweep | `test_a_restarted_hub_shown_before_any_sweep_replaces_in_place` |
| Show: another Hub on the host, or none declared (I1, I2) | `test_another_hub_on_the_host_never_replaces_a_lost_terminal`, `test_a_restart_beside_a_same_host_hub_replaces_only_its_own`, `test_only_a_hubs_own_restart_supersedes_its_terminal` |
| Exit: the live Hub pushes it empty | `test_a_removal_by_the_live_hub_frees_the_space` |
| Exit: the live Hub omits it | `test_a_live_hub_omitting_its_terminal_removes_it`, `test_the_live_hub_omitting_a_lost_terminal_frees_its_space` |
| Close: the user closes an unavailable pane | `test_closing_a_lost_terminal_frees_its_space`, `test_closing_an_unavailable_frame_drops_it_without_asking_a_hub` |
| Die: the pane is unavailable with no other Hub's manifest | `test_a_lone_departed_hubs_terminal_reads_nothing` |
| Die, then Close before any manifest | `test_a_close_before_any_manifest_frees_a_departed_hubs_terminal` |
| Die: the Hub is still connected elsewhere | `test_a_hub_still_connected_elsewhere_keeps_its_terminal` |
| Start | Not Display code. The connection registry's live-Hub set feeds `Die` and `Sweep`. |

Assumed, not tested: one live process per instance ID. Not modelled, and
tested above: a Hub that declares no ID replaces nothing.
