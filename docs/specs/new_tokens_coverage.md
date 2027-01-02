# Retry-Token Memory: Test-Partition Coverage Audit

Companion to `docs/specs/new_tokens.tex`, the model of the token memory in DES-107
(`DESIGN.md`, decision 4). It derives the test partitions from the Z operation
schemas, as `docs/specs/frame_expiry_coverage.md` does for frame expiry.

The code does not exist yet. Work unit 4 of DES-107 adds the `new` request's
`token` and the daemon's 256-entry memory in `luxd-pty`. The "Covering test"
column is therefore the test that work unit must write, named by the partition
it covers; none exists today, and the audit is complete only when every row has
a passing test.

The model scales 256 entries to `cap = 2` and uses three tokens and one label, at most one surviving shell at a time, and ProB's hash symmetry over the tokens.
Each launch is one atomic step because the daemon serialises launches. A test
sets the cap to a small value (a constructor argument of the memory class, not
a module constant) so it needs three launches, not 257.

## Spec operation to design element

| Spec operation | Design element |
|---|---|
| `AnswerSession` | a repeated token whose session was recorded and is not being ended: reply with the original session, running or exited, from the memory or, once the memory dropped the token, from the launch record while the session runs |
| `AnswerFinal` | a repeated token whose process forked but never became a session: `rejected`, not retryable, from the memory entry or, once the memory dropped it, from the launch record's left-behind mark |
| `AnswerRetry` | a repeated token whose shell the daemon is ending: `rejected`, retryable, from the memory or the launch record |
| `RefuseLabel` | the label-taken refusal, before the entry is added |
| `RefuseConfig` | any other refusal before the fork (`allow_runtime_launchers = false`, unknown launcher) |
| `LaunchOk` | entry added, process forked, session recorded and bound to the entry |
| `LaunchForkFails` | the fork fails: the entry is removed and the oldest entry its addition dropped is restored, then `fault` |
| `LaunchSetupFails` | the process forks, session setup fails and the process is ended at once; the entry stays unbound and the daemon logged token and pid at the fork |
| `LaunchLeftBehind` | as above, but the process cannot be ended: the daemon holds it, the record names it as left behind, `fault`, not retryable |
| `ExitLabelled` | a recorded session exits: label freed, entry kept, record forgets it |
| `KillLabelled`, `Reap` | a caller kills a session; the daemon holds the process until it is reaped, and the record names it as being ended |
| `ReapFails` | the reap raises (`ProcessRetirement._errors`): the process stays held and the record names it as stuck; answered final like a left-behind process |
| `EndLeftBehind` | a caller ends a left-behind process by name (or shutdown does); no step of the system alone does |
| `Idle` | the continuation phase after a final or retry reply: only exits and reaps run |
| `ExitSurvivor` | a shell that survived an earlier restart exits |
| `RestartClean` | daemon restart: memory cleared, every shell that is not itself a survivor of an earlier restart ended |
| `RestartSurvivor` | restart where a shell survives SIGKILL: token and pid logged, failure exit status, no history for the survivor |

## Invariants

| Id | Statement | Model check |
|---|---|---|
| T1 | a token that started a launch never starts a second one while it is within the last `cap` admitted launches | holds over all 27164 states (token-symmetry reduced) |
| T2 | a refused launch and a repeated token add no entry | holds |
| T3 | the oldest entry is dropped only when the `cap + 1`th launch is admitted | holds |
| T4 | a token whose launch produced no process has no entry and can be retried | holds |
| T5 | the memory never holds more than `cap` entries | holds |
| T7 | right after a restart, before any launch is admitted, no token whose shell the restart ended has a live shell | holds |
| T8 | a left-behind process is never answered retryable, whether or not the memory holds its entry | holds |
| T11 | a held process whose cleanup raised (left behind or a failed reap) is never answered retryable, whatever the memory holds | holds |
| T9 | a retryable reply is true: some continuation of exits and reaps lets that retry succeed (CTL `AG(retry => EF succeeds)`) | holds |
| T10 | a final reply is true: no continuation of exits and reaps lets that retry succeed (CTL `AG(final => AG not succeeds)`) | holds |
| deadlock | some operation is always enabled | holds |

## Operation partitions and their tests

| Partition | Meaning | Covering test (to write) |
|---|---|---|
| NT1 | a first `new` with a token launches and the entry holds the session | `LaunchOk` |
| NT2 | a repeat while the session runs returns the original session, no second process | `AnswerSession` |
| NT3 | a repeat after the session exited returns the original session, no second process | `AnswerSession` after `ExitLabelled`; the label guard would launch again |
| NT4 | a repeat whose process forked and whose session was never recorded is `rejected`, not retryable, with token and pid | `AnswerFinal` after `LaunchSetupFails` |
| NT13 | the same repeat, after the memory dropped the token while its process is still held, is `rejected`, not retryable | `AnswerFinal` after `LaunchLeftBehind` and `cap` further launches |
| NT14 | a repeat while the daemon is ending the token's shell is `rejected`, retryable, with the memory holding the token or not; after the reap it is answered with the session, or launches | `AnswerRetry`, `Reap` |
| NT5a | a fork failure rolls the memory back: with the memory full, the failed fork leaves every entry held, including the oldest; probe the oldest token right after the failed fork, before any retry, and it returns its original session (or `rejected` if unrecorded), launching nothing | `LaunchForkFails` with the memory full, then a repeat of the oldest token before anything else is admitted |
| NT5b | after a failed fork the retry of the failed token launches normally (no entry, no process existed); only this retry may evict the oldest, as an ordinary admission | `LaunchForkFails`, then the retry of the same token |
| NT6 | a label-taken or config refusal adds no entry, and a retry with the same token launches | `RefuseLabel`, `RefuseConfig` |
| NT7 | a refused or repeated request does not age any entry | `AnswerSession`, `AnswerFinal`, `RefuseLabel` with the memory full, then the oldest token's repeat |
| NT8 | the `cap + 1`th admitted launch drops exactly the oldest entry; its retry starts a new terminal once the dropped entry's shell is gone; while that shell runs, the launch record keeps answering its token (NT10) | three launches at `cap = 2`, then a retry of the first token |
| NT10 | a token the memory dropped still answers with its session while that session is held | three launches at `cap = 2`, then a retry of the first token with its shell running |
| NT9 | a session setup failure after the fork leaves the entry held and the retry refused | `LaunchSetupFails` then the retry |
| NT10 | a restart clears the memory; a retry then starts the first terminal that exists | `RestartClean` then the retry |
| NT12 | a survivor exits, its token launches a new shell, and a later clean restart ends that new shell (survival is per process, not per token) | `ExitSurvivor`, `LaunchOk`, `RestartClean` |
| NT11 | a surviving shell is logged; a retry can start a second shell (accepted residual) | `RestartSurvivor` then the retry |

## Fidelity variants

Each variant is a copy of the model with one change. The script requires the
named invariant to fail.

| Variant | Change | Fails | Shortest trace found |
|---|---|---|---|
| `request_counted_eviction_buggy` | every request ages entries, not only admitted launches | T3, T1 | 56 and 26 states searched |
| `entry_after_spawn_buggy` | an unrecorded launch adds no entry | T3, T1 | 3 and 23 |
| `entry_kept_after_failed_fork_buggy` | a failed fork keeps its entry | T4, T2 | 12 and 5 |
| `evicted_not_restored_buggy` | a failed fork does not restore the dropped oldest entry | T3, T1 | 11 and 31 |
| `label_guard_buggy` | the repeat guard is the label held by a live session | T1 | 21 |
| `stuck_reap_retryable_buggy` | a session whose reap failed is answered as a shell still being ended: retryable | T11, T9 | 261 states searched for T11; T9 has a CTL counterexample |
| `left_behind_retryable_buggy` | once the memory dropped a left-behind token, its retry is answered retryable | T8, T9 | 40 states searched for T8; T9 has a CTL counterexample |

`label_guard_buggy` fails only after a session exits, which is why NT3 is a
partition of its own.

## Reachability

`scripts/models/verify_new_tokens_model.sh` reaches, in the intact model: a live shell
whose entry was evicted; a forked token with no session; an exited session whose
entry is held; a full memory; a surviving shell and its retry both live; a clean restart that ends a new shell whose token once had a survivor now gone; and
every operation enabled, `LaunchForkFails` also with the memory full and
`LaunchOk` also for an evicted token.
