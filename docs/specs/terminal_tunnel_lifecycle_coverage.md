# Terminal tunnel lifecycle: coverage audit

Companion to [terminal_tunnel_lifecycle.tex](./terminal_tunnel_lifecycle.tex) and its
controls. Governs `src/punt_lux/hub/terminal_tunnel.py`,
`src/punt_lux/display/connection/{terminal_link,terminal_links}.py` and
`ConnectionLoop._release_to_terminal`. Re-run
`scripts/models/verify_terminal_tunnel_model.sh` (part of `make check-models`) when they change.

## Controls

Each removes one guard from the model and must fail.

| Control | Removed | Fails |
|---|---|---|
| `any_hub` | a stream is filed only under the Hub that opened it (PL-2728: a session asked of the wrong Hub) | I2: `HubDial(h2,s1)`, `HubDial(h1,s3)`, `DisplayAccept(h2,s3)` |
| `keep_stream` | a new stream gives up the one in use | I1 |
| `eager_daemon` | the daemon is dialled only after the Display speaks | I3: `HubDial(h1,s1)`, `HubDialDaemon(h1)` |
| `daemon_leg_left` | a closed Display stream closes the daemon leg | I4 |
| `deaf_idle` | a Hub notices that the Display closed its stream | recovery (CTL) |

## Partitions

`tunnel` is `tests/hub/test_terminal_tunnel.py`, `link` is
`tests/display/connection/test_terminal_link.py`, `dial` is
`tests/display/connection/test_terminal_dial.py`.

| Operation or partition | Test |
|---|---|
| `HubDial`: connects as `terminal` | tunnel `test_bytes_cross_both_ways_and_the_tunnel_redials` |
| `HubAcceptTimeout` | tunnel `test_an_unaccepted_stream_is_given_up_and_redialled` |
| `HubDialDaemon`: not before the Display speaks | tunnel `test_bytes_cross_both_ways_and_the_tunnel_redials` |
| `HubDaemonDialFails`: unreachable | tunnel `test_an_unreachable_daemon_closes_the_display_stream` |
| `HubDaemonDialFails`: another user's daemon | tunnel `test_a_daemon_of_another_user_is_given_nothing` |
| `HubDaemonEnds` | tunnel `test_bytes_cross_both_ways_and_the_tunnel_redials[daemon]` |
| `HubSeesDisplayClosed`: while piping | tunnel `test_bytes_cross_both_ways_and_the_tunnel_redials[display]` |
| `HubSeesDisplayClosed`: before the Display speaks | tunnel `test_a_stream_closed_before_the_display_speaks_is_redialled` |
| `HubStop`: while piping | tunnel `test_stopping_the_tunnel_closes_both_legs` |
| `HubStop`: while waiting | tunnel `test_stopping_an_unused_tunnel_closes_its_display_stream` |
| `HubStop`: with a dial in flight | tunnel `test_a_dial_that_finishes_after_the_stop_is_closed` |
| `HubStart` | `tests/pty/test_two_hubs_live.py`, the restart of one Hub |
| `DisplayRefuse`: the Hub's side | tunnel `test_a_refused_stream_never_reaches_the_daemon`, `test_a_peer_of_another_user_gets_no_shell` |
| `DisplayRefuse`: the Display's gates | `tests/display/connection/test_peer_handler.py`, the `terminal_of` cases |
| `DisplayRefuse`: the acceptance cannot be sent at once | GAP |
| `DisplayAccept`: nothing held | link `test_an_offered_stream_is_unused_until_a_terminal_is_wanted` |
| `DisplayAccept`: a spare held | link `test_a_newer_stream_closes_the_unused_one` |
| `DisplayAccept`: a stream in use | link `test_a_new_stream_replaces_the_one_in_use` |
| `DisplayDiscardSpare` | link `test_a_spare_its_hub_closed_is_not_used` |
| `DisplayAdopt` | link `test_a_wanted_stream_is_taken_and_reported_with_the_link_id`, `test_a_reopened_link_takes_the_stream_it_held_back` |
| `DisplaySpeak` | link `test_a_frame_the_render_thread_sends_reaches_the_daemon` |
| `DisplayEnd`: released | link `test_releasing_sends_queued_input_then_closes`, `test_a_released_link_does_not_take_another_stream` |
| `DisplayEnd`: read to its end | link `test_a_closed_stream_is_reported_down_naming_the_hub` |
| `DisplayEnd`: dropped as unusable | link `test_a_dropped_stream_closes_the_socket_and_names_the_next_link` |
| `DisplayRestart`: closing closes what is held | link `test_closing_closes_an_unused_stream` |
| Two Hubs | link `test_each_hubs_requests_reach_only_its_own_stream`, dial `test_terminal_bytes_reach_only_the_dialling_hubs_daemon` |

## Not modelled

- Backoff timing (`RedialPolicy`), covered by `test_terminal_link_idle.py`.
- Link ids, which drop late arrivals from a link the render thread gave up.
- Replica pools and sessions; see [terminal_lifecycle.tex](./terminal_lifecycle.tex).
- The lifetime of a departed Hub's link and pool on the Display; see
  [terminal_hub_retirement.tex](./terminal_hub_retirement.tex).
- A client that claims another Hub's identity.
- Pane focus across a reconnect (PL-2734); see [lost_terminal.tex](./lost_terminal.tex).
