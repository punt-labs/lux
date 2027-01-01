# Lazy tree folders: partition and coverage

Spec: `tree_lazy_children.tex`. Model-check: 12 states, 43 transitions, no
deadlock, `open & unloaded & pending=0` and `spurious` unreachable. Two variants
reproduce the defects the invariants guard:
`tree_lazy_children_stuck_buggy.tex` (no re-ask on a replacement) and
`tree_lazy_children_loaded_ask_buggy.tex` (asks about a loaded folder).

## Partition by operation

| Operation | Class | Test |
| --- | --- | --- |
| `Answer` | a patch loads a folder's children | `test_tree_lazy_children.py::TestAnsweringAFolder::test_a_patch_loads_the_folders_children` |
| `Answer` | an empty folder is loaded, not unloaded | `TestAnsweringAFolder::test_an_empty_answer_is_a_loaded_empty_folder` |
| `Answer` | the selection survives the answer | `TestAnsweringAFolder::test_an_answer_keeps_the_selection` |
| `ReplaceLoaded` | a loaded node needs no id and has children | `TestChildrenState::test_a_node_is_loaded_by_default` |
| `ReplaceUnloaded` | decode accepts `unloaded` with an id | `TestChildrenState::test_unloaded_roundtrips_through_the_wire` |
| `ReplaceUnloaded` | `unloaded` without an id, or with children, is refused | `TestChildrenState::test_an_unloaded_node_needs_an_id_to_be_asked_about`, `test_an_unloaded_node_cannot_carry_children` |
| Display draws `unloaded` | arrow, no rows beneath, a loading hint only while open | `tests/render/test_imgui_tree_clipping_real.py` (`test_an_open_unloaded_folder_shows_the_loading_hint`, `test_a_closed_unloaded_folder_shows_no_hint`, `test_an_unloaded_folder_has_no_rows_under_it`) |

## Partition by folder size

| Class | Test |
| --- | --- |
| under 64 siblings: painted whole | `test_a_short_folder_is_painted_whole` |
| 5,000 siblings: only the rows in view | `test_a_5000_file_folder_submits_only_the_visible_rows` |
| 5,000 siblings with a loaded subfolder among them | `test_a_loaded_subfolder_does_not_unclip_its_siblings`, `test_a_loaded_subfolders_children_are_painted_when_it_is_open` |
| scroll to the last of 5,000 | `test_scrolling_reaches_the_last_file` |
| frame budget (slow class) | `test_a_5000_file_frame_fits_the_frame_budget` |

`node_toggled` is implemented. `Scenario.tree_folder_open_loads_children`
in `tests/e2e/scenario.py` runs through
`tests/e2e/test_business_event_loop.py`: opening an unloaded node publishes
its ID and `open: true`, and the Hub re-push records it as open. This covers
`OpenAsk`.

## Gaps

That scenario does not exercise opening a loaded node or closing an open node.
There is no re-ask: the Display asks only when a folder's open state changes, so a
folder sent open and `unloaded` is never asked for again. The Hub itself holds an
opened `unloaded` folder until the agent answers, so the model cannot reject the
combination; the skill tells the agent to answer an open as `loaded`.
