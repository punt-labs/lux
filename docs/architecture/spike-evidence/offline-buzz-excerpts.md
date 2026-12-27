# Offline Buzz: observed checks

Provenance: supplied offline Buzz driver log, 2026-12-26 UTC. Selected
check labels and measured values are retained below. The receiver's
action-time authorization was lab policy, separate from Buzz.

| Driver check | Observed result |
|--------------|-----------------|
| `sigkill_durable_PASS` | 4 intact rows after sender SIGKILL. |
| `healed_restarted_PASS` | Partition duration: 2.355 s. |
| `ack_loss_retry_PASS` | The receiver applied the first request, then reported `duplicate_ignored` on retry. |
| `ordered_catchup_PASS` | Requests 1 and 2 applied in order; request 1 applied once. Drain: 0.073 s. |
| `receiver_PASS` (request 3) | Buzz passed; action-time check returned `expired_at_action_time`. |
| `receiver_PASS` (request 4) | Buzz passed; action-time check returned `permission_denied`. |
| `original_replay_denied_PASS` | The expired original was refused again. |
| `owner_renewal_PASS` | The newly signed request 5 applied; final applied order was 1, 2, 5. |

Driver summary: `ALL CHECKS PASSED`.
