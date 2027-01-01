#!/usr/bin/env bash
# Verify the retry-token memory model: invariants, reachability, deadlock freedom and fidelity counterexamples.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
if [[ -n "${PROBCLI:-}" ]]; then
  command -v "$PROBCLI" >/dev/null || {
    echo "ERROR: PROBCLI is not executable: $PROBCLI" >&2
    exit 1
  }
elif PROBCLI="$(command -v probcli)"; then
  :
elif [[ -x "$HOME/Applications/ProB/probcli" ]]; then
  PROBCLI="$HOME/Applications/ProB/probcli"
else
  echo "ERROR: probcli not found; set PROBCLI, add it to PATH, or install ~/Applications/ProB/probcli." >&2
  exit 1
fi
FUZZ="${FUZZ:-fuzz}"
command -v "$FUZZ" >/dev/null
mkdir -p "$ROOT/.tmp"
LOG_DIR="$(mktemp -d "$ROOT/.tmp/new-tokens-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"


T1='#t.(t:TOK & nforks(t)>1)'
T2='#t.(t:dom(held) & t/:ran(recent))'
T3='#t.(t:ran(recent) & nforks(t)>0 & t/:dom(held))'
T4='#t.(t:dom(held) & nforks(t)=0)'
T5='card(dom(held))>2'
# T8: a left-behind process, one a failed start could not end, is never answered
# retryable, whether or not the memory still holds its entry.
T8='#t.(t:dom(probe) & probe(t)=askRetry & (t|->recLeft):ledger)'
# T11: nor is a held process whose cleanup raised (a session whose reap failed).
T11='#t.(t:dom(probe) & probe(t)=askRetry & ((t|->recLeft):ledger or (t|->recStuck):ledger))'
# The reply a repeated token was given, and the state in which a retry would now
# succeed: it is answered with its session, or it launches. T9 and T10 hold over
# the continuation phase, where only exits and reaps run (see Idle in the model).
RTY='#t.(t:dom(probe) & probe(t)=askRetry)'
FIN='#t.(t:dom(probe) & probe(t)=askFinal)'
SUCC='#t.(t:dom(probe) & ((t:dom(held) & t:bound & (t|->recEnding)/:ledger & (t|->recStuck)/:ledger) or (t/:dom(held) & (t|->recLeft)/:ledger & (t|->recEnding)/:ledger & (t|->recStuck)/:ledger)))'
T9='AG({'"$RTY"'} => EF({'"$SUCC"'}))'
T10='AG({'"$FIN"'} => AG(not({'"$SUCC"'})))'

# Reachability: each is a state the intact model must reach, so the
# invariants above are not vacuous.
# A capacity eviction, and nothing else: a token with a live process that is not a
# survivor, whose fork count is back to zero, and which is not held. A restart
# kills every non-survivor and a launch counts a fork, so only the cap can leave
# a token in this state. A survivor-only token does not satisfy it.
RV_EVICT='#t.(t:TOK & lv(t)-surv(t)>0 & nforks(t)=0 & t/:dom(held))'
# The record outlives the memory: each kind of held process is named by the record
# after its entry was dropped, and a retry of it is answered.
RV_LEFT_EVICTED='#t.((t|->recLeft):ledger & t/:dom(held))'
RV_ENDING_EVICTED='#t.((t|->recEnding):ledger & t/:dom(held))'
RV_LIVE_EVICTED='#t.((t|->recLive):ledger & t/:dom(held))'
RV_FINAL_EVICTED='#t.(t:dom(probe) & probe(t)=askFinal & (t|->recLeft):ledger & t/:dom(held))'
RV_STUCK_EVICTED='#t.((t|->recStuck):ledger & t/:dom(held))'
RV_FINAL_STUCK='#t.(t:dom(probe) & probe(t)=askFinal & (t|->recStuck):ledger)'
RV_RETRY_ENDING='#t.(t:dom(probe) & probe(t)=askRetry & (t|->recEnding):ledger)'
RV_UNREC='#t.(t:dom(held) & t/:bound & nforks(t)=1)'
RV_EXITED='#t.(t:bound & t:dom(held) & lv(t)=0)'
RV_FULL='#(a,b).(a:dom(held) & b:dom(held) & a/=b)'
RV_SURV='#t.(surv(t)>0 & lv(t)=2)'
# The last restart ended a shell whose token once had a survivor: the token is in
# kas, nothing has been admitted since (recent is empty), and it has no live shell.
RV_KAS='#t.(t:kas & lv(t)=0 & recent=<>)'
# T7: after a restart, before any admission, no token in kas has a live shell.
T7='#t.(t:kas & lv(t)>0 & recent=<>)'

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

# ProB prints "! Total Errors: N, Warnings: M" (or "Warnings:M") when it reports
# errors, and spells the clean verdict "No counter example found" or
# "No counterexample found". A clean run prints no error line at all.
NO_CE='No counter ?-?example found'
errors_reported() {
  grep -Eq '^! Total Errors: *[1-9]' "$1"
}

check_model() {
  local model="$1" label="$2" expected="$3" goal="${4:-}" size="${5:-3}"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  local args=("docs/specs/$model" -model_check -p DEFAULT_SETSIZE "$size" -p SYMMETRY_MODE hash)
  if [[ -n "$goal" ]]; then
    args+=(-nodead -goal "$goal")
  fi
  local status=0
  "$PROBCLI" "${args[@]}" >"$log" 2>&1 || status=$?
  if [[ "$expected" == found ]]; then
    # A found goal is the one error ProB reports: exactly one, no warnings.
    if ! { grep -q '^Found GOAL in state id ' "$log" &&
      grep -Eq '^! Total Errors: *1, *Warnings: *0$' "$log" &&
      grep -q '^! goal_found$' "$log"; }; then
      fail "$model $label: expected goal not found, or other errors" "$log"
    fi
  else
    [[ "$status" -eq 0 ]] || fail "$model $label: ProB failed" "$log"
    if errors_reported "$log"; then
      fail "$model $label: ProB reported model-check errors" "$log"
    fi
    if ! { grep -Eq "$NO_CE"'\. ALL states visited\.' "$log" &&
      ! grep -q 'error occurred' "$log"; }; then
      fail "$model $label: unexpected counterexample or incomplete search" "$log"
    fi
  fi
  echo "PASS: $model $label $expected ($(sed -n 's/^States analysed: //p' "$log") states)"
}

# Tokens are interchangeable (no operation orders them), so ProB's hash symmetry
# reduction over the deferred set TOK is sound and cuts the intact model from
# 38908 to 6524 states.
# An operation is enabled in some reachable state, optionally together with a state predicate.
check_enabled() {
  local model="$1" label="$2" formula="$3"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 3 -p SYMMETRY_MODE hash -ctlformula "$formula" >"$log" 2>&1 || true
  grep -q '^CTL Formula TRUE' "$log" || fail "$model $label: operation never enabled" "$log"
  echo "PASS: $model $label reachable"
}

# A CTL formula over the whole state graph: TRUE or FALSE as expected.
check_ctl() {
  local model="$1" label="$2" expected="$3" formula="$4"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 3 -p SYMMETRY_MODE hash -ctlformula "$formula" >"$log" 2>&1 || true
  if [[ "$expected" == true ]]; then
    grep -q '^CTL Formula TRUE' "$log" || fail "$model $label: CTL formula not true" "$log"
  else
    grep -q '^CTL counterexample of length' "$log" && ! grep -q '^CTL Formula TRUE' "$log" ||
      fail "$model $label: CTL formula has no counterexample" "$log"
  fi
  echo "PASS: $model $label CTL $expected"
}

variants=(
  request_counted_eviction
  entry_after_spawn
  entry_kept_after_failed_fork
  evicted_not_restored
  label_guard
  left_behind_retryable
  stuck_reap_retryable
)
models=(new_tokens.tex)
for v in "${variants[@]}"; do
  models+=("new_tokens_${v}_buggy.tex")
done
for model in "${models[@]}"; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/specs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
  echo "PASS: $model fuzz"
done

# The fidelity variants first: each must reach the violation it is named for.
check_model new_tokens_request_counted_eviction_buggy.tex T3 found "$T3"
check_model new_tokens_request_counted_eviction_buggy.tex T1 found "$T1"
check_model new_tokens_entry_after_spawn_buggy.tex T3 found "$T3"
check_model new_tokens_entry_after_spawn_buggy.tex T1 found "$T1"
check_model new_tokens_entry_kept_after_failed_fork_buggy.tex T4 found "$T4"
check_model new_tokens_entry_kept_after_failed_fork_buggy.tex T2 found "$T2"
check_model new_tokens_evicted_not_restored_buggy.tex T3 found "$T3"
check_model new_tokens_evicted_not_restored_buggy.tex T1 found "$T1"
check_model new_tokens_label_guard_buggy.tex T1 found "$T1"
check_model new_tokens_left_behind_retryable_buggy.tex T8 found "$T8"
check_ctl new_tokens_left_behind_retryable_buggy.tex T9 false "$T9"
check_ctl new_tokens_left_behind_retryable_buggy.tex T10 true "$T10"
check_model new_tokens_stuck_reap_retryable_buggy.tex T11 found "$T11"
check_ctl new_tokens_stuck_reap_retryable_buggy.tex T9 false "$T9"
check_ctl new_tokens_stuck_reap_retryable_buggy.tex T10 true "$T10"

# The intact model: every invariant holds over all states.
check_model new_tokens.tex T1 'not found' "$T1"
check_model new_tokens.tex T2 'not found' "$T2"
check_model new_tokens.tex T3 'not found' "$T3"
check_model new_tokens.tex T4 'not found' "$T4"
check_model new_tokens.tex T5 'not found' "$T5"
check_model new_tokens.tex T7 'not found' "$T7"
check_model new_tokens.tex T8 'not found' "$T8"
check_ctl new_tokens.tex T9 true "$T9"
check_ctl new_tokens.tex T10 true "$T10"
check_model new_tokens.tex T11 'not found' "$T11"
check_model new_tokens.tex deadlock 'not found'

# Reachability in the intact model.
check_model new_tokens.tex R-evicted-live found "$RV_EVICT"
check_model new_tokens.tex R-unrecorded found "$RV_UNREC"
check_model new_tokens.tex R-exited-held found "$RV_EXITED"
check_model new_tokens.tex R-memory-full found "$RV_FULL"
check_model new_tokens.tex R-survivor-retry found "$RV_SURV"
check_enabled new_tokens.tex R-answer-session 'EF(e(AnswerSession))'
check_enabled new_tokens.tex R-answer-final 'EF(e(AnswerFinal))'
check_enabled new_tokens.tex R-answer-retry 'EF(e(AnswerRetry))'
check_enabled new_tokens.tex R-setup-fails 'EF(e(LaunchSetupFails))'
check_enabled new_tokens.tex R-left-behind 'EF(e(LaunchLeftBehind))'
check_enabled new_tokens.tex R-kill 'EF(e(KillLabelled))'
check_enabled new_tokens.tex R-reap 'EF(e(Reap))'
check_enabled new_tokens.tex R-reap-fails 'EF(e(ReapFails))'
check_enabled new_tokens.tex R-end-left-behind 'EF(e(EndLeftBehind))'
check_enabled new_tokens.tex R-idle 'EF(e(Idle))'
check_model new_tokens.tex R-left-evicted found "$RV_LEFT_EVICTED"
check_model new_tokens.tex R-ending-evicted found "$RV_ENDING_EVICTED"
check_model new_tokens.tex R-live-evicted found "$RV_LIVE_EVICTED"
check_model new_tokens.tex R-final-evicted found "$RV_FINAL_EVICTED"
check_model new_tokens.tex R-stuck-evicted found "$RV_STUCK_EVICTED"
check_model new_tokens.tex R-final-stuck found "$RV_FINAL_STUCK"
check_model new_tokens.tex R-retry-ending found "$RV_RETRY_ENDING"
check_enabled new_tokens.tex R-refuse-label 'EF(e(RefuseLabel))'
check_enabled new_tokens.tex R-refuse-config 'EF(e(RefuseConfig))'
check_enabled new_tokens.tex R-fork-fails 'EF(e(LaunchForkFails))'
check_enabled new_tokens.tex R-fork-fails-full 'EF({'"$RV_FULL"'} & e(LaunchForkFails))'
check_model new_tokens.tex R-survivor-gone-restart found "$RV_KAS"
check_enabled new_tokens.tex R-exit-survivor 'EF(e(ExitSurvivor))'
check_enabled new_tokens.tex R-restart-survivor 'EF(e(RestartSurvivor))'
check_enabled new_tokens.tex R-restart-clean 'EF({'"$RV_UNREC"'} & e(RestartClean))'
echo "PASS: all new-token model checks"
