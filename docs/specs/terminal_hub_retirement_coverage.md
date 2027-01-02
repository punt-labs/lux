# Departed Hub retirement: what the model covers

Model: [`terminal_hub_retirement.tex`](terminal_hub_retirement.tex). Run it with
`scripts/models/verify_terminal_tunnel_model.sh`, part of `make check-models`. Re-run it
when `TerminalLinks.serve`, `TerminalLink.tell_departure`, `RemotePools.apply` or
`RemotePool.retain_only` changes.

## Controls

| Control | Guard removed | Expected |
|---|---|---|
| `_keep_all_buggy` | retiring the pool and dropping the link | R1 found |
| `_no_rearm_buggy` | telling a departure again after a change of demand | R1 found |
| `_retire_shown_buggy` | keeping a pool a scene still shows | R3 found |
| `_drop_wanted_buggy` | dropping only a closed link of a Hub that has gone | R2 found |

## Partitions

`L` is `tests/display/connection/test_terminal_links.py`, `P` is
`tests/display/terminal/test_remote_pools.py`, `T` is
`tests/pty/test_two_hubs_live.py`.

| Partition | Test |
|---|---|
| Departed, no terminals: both go | L `test_a_departed_hub_with_no_terminals_is_forgotten`, `test_a_hundred_hub_restarts_leave_nothing_behind` |
| Content ends after the stream | L `test_the_hubs_content_leaving_after_its_stream_is_enough` |
| Connected, between streams: both stay | L `test_a_connected_hub_keeps_its_link_between_streams` |
| Stream held, no content: both stay | L `test_a_hub_holding_its_stream_keeps_its_link` |
| Shown terminal: both stay until it goes | L `test_a_shown_terminal_keeps_its_departed_hub_until_it_goes` |
| Offered again after being dropped | L `test_a_hub_that_returns_after_being_forgotten_is_served_again` |
| Departure crosses a new offer | L `test_a_stream_offered_as_the_hub_is_retired_is_replaced` |
| Late arrival after retirement | P `test_a_late_arrival_makes_no_pool`, `test_a_new_pool_ignores_what_was_addressed_to_the_retired_one` |
| The other Hub's shell stays usable | T `test_restarted_hubs_leave_no_state_while_the_other_keeps_its_shell` |

## Not modelled

- Two Hubs: links and pools are keyed by Hub and share only the link-id counter,
  which never repeats.
- Link ids: a successor pool's ids differ from its predecessor's (P).
- Redial backoff: a connected Hub's link is never dropped, so its backoff stays.
- Queue bounds: three requests or notices in flight.
