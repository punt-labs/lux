#!/usr/bin/env bash
# Verify terminal lifecycle safety, deadlock freedom and fidelity counterexamples.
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
LOG_DIR="$(mktemp -d "$ROOT/.tmp/terminal-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"

I1='#n.(n:dom(scene) & sync=synced & not(n:dom(daemon) & daemon(n)=scene(n) & dstate(n)/=exited) & (n|->scene(n)) /: endedEv)'
I2='#k.(k:dom(bound) & bound(k)/=prj2(NAME,SHELL)(k))'
I3='#(a,b).(a:dom(daemon) & b:dom(daemon) & a/=b & daemon(a)=daemon(b))'
I6='#n.(n:dom(scene) & n:dom(daemon) & daemon(n)=scene(n) & dstate(n)/=exited & #s.(s:SHELL & (n|->s):dom(replica) & s/=scene(n)))'
I7='sync=synced & createdEv={} & endedEv={} & #n.(n:dom(daemon) & dstate(n)/=exited & not(n:dom(scene) & scene(n)=daemon(n)))'
I8='#(n,s).(n:NAME & s:SHELL & (n|->s):dom(replica) & not(n:dom(scene) & scene(n)=s))'

PE='#n.(n:dom(daemon) & dstate(n)=exited & n:stalled)'
L1='AG({'"$PE"'} => EF(e(FinishDeadline)))'

H1='#n.(n:dom(daemon) & dstate(n)=held & (n /: launched or outcome(n)=stInterrupt or outcome(n)=stClean))'
H2='dom(tag)/=dom(daemon) or card(daemon)>maxSessions or #(a,b).(a:dom(tag) & b:dom(tag) & a/=b & tag(a)=tag(b))'
H3='stranded/={}'
H4='#n.(n:toldClose & n:dom(daemon) & dstate(n)/=exited)'
H5='#n.(n:dom(daemon) & dstate(n)=held & (n|->daemon(n)):dom(replica) & replica(n|->daemon(n))=gone)'
HELD='#n.(n:dom(daemon) & dstate(n)=held)'
HELD_STALLED='#n.(n:dom(daemon) & dstate(n)=held & n:stalled)'
SLOT_AGAIN='maxSessions=1 & closedByUser/={} & daemon/={}'
EARLY='#n.(n:toldClose & n:dom(daemon) & dstate(n)=held)'

R1='collateral/={}'
R2='health=failed'

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

check_model() {
  local model="$1" label="$2" expected="$3" goal="${4:-}" size="${5:-2}"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  local args=("docs/specs/$model" -model_check -p DEFAULT_SETSIZE "$size")
  if [[ -n "$goal" ]]; then
    args+=(-nodead -goal "$goal")
  fi
  "$PROBCLI" "${args[@]}" >"$log" 2>&1 || fail "$model $label: ProB failed" "$log"
  if [[ "$expected" == found ]]; then
    if ! { grep -q '^Found GOAL in state id ' "$log" &&
      grep -q '^! Total Errors: 1, Warnings:0$' "$log" &&
      grep -q '^! goal_found$' "$log"; }; then
      fail "$model $label: expected goal not found, or other errors" "$log"
    fi
  else
    if ! { grep -q 'No counter example found. ALL states visited.' "$log" &&
      ! grep -q 'error occurred' "$log"; }; then
      fail "$model $label: unexpected counterexample or incomplete search" "$log"
    fi
  fi
  echo "PASS: $model $label $expected ($(sed -n 's/^States analysed: //p' "$log") states)"
}

models=(
  terminal_lifecycle.tex
  terminal_lifecycle_cache_leak_buggy.tex
  terminal_lifecycle_exit_leak_buggy.tex
  terminal_lifecycle_swap_buggy.tex
  terminal_lifecycle_no_deadline_buggy.tex
)
held_variants=(
  terminal_lifecycle_held_reconcile_buggy.tex
  terminal_lifecycle_early_sweep_buggy.tex
)
for model in "${models[@]}" "${held_variants[@]}"; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/specs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
  echo "PASS: $model fuzz"
done

check_model terminal_lifecycle.tex I1 'not found' "$I1"
check_model terminal_lifecycle.tex I2 'not found' "$I2"
check_model terminal_lifecycle.tex I3 'not found' "$I3"
check_model terminal_lifecycle.tex I6 'not found' "$I6"
check_model terminal_lifecycle.tex I7 'not found' "$I7"
check_model terminal_lifecycle.tex I8 'not found' "$I8"
check_model terminal_lifecycle_cache_leak_buggy.tex I6 found "$I6"
check_model terminal_lifecycle_cache_leak_buggy.tex I8 found "$I8"
check_model terminal_lifecycle_exit_leak_buggy.tex I1 found "$I1"
check_model terminal_lifecycle_swap_buggy.tex I2 found "$I2"
check_model terminal_lifecycle_swap_buggy.tex I6 found "$I6"
for goal in H1 H2 H3 H4 H5; do
  check_model terminal_lifecycle.tex "$goal" 'not found' "${!goal}"
done
check_model terminal_lifecycle.tex held-reach found "$HELD"
check_model terminal_lifecycle.tex held-stalled-reach found "$HELD_STALLED"
check_model terminal_lifecycle.tex slot-again-reach found "$SLOT_AGAIN"
check_model terminal_lifecycle_held_reconcile_buggy.tex H3 found "$H3"
check_model terminal_lifecycle_early_sweep_buggy.tex early-close found "$EARLY"
# L1: a finished session held by a stalled viewer is reachable (so the check is
# not vacuous), and only the finish deadline can release it.
check_ctl() {
  local model="$1" formula="$2" expected="$3"
  local log="$LOG_DIR/${model%.tex}-L1.log"
  "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 2 -ctlformula "$formula" >"$log" 2>&1 || true
  if [[ "$expected" == holds ]]; then
    grep -q '^CTL Formula TRUE' "$log" || fail "$model L1: expected the deadline property to hold" "$log"
  else
    grep -q '^Formula FALSE' "$log" || fail "$model L1: expected a counterexample" "$log"
  fi
  echo "PASS: $model L1 $expected ($(grep -c '^ *[0-9]*: ' "$log") step trace lines)"
}
check_model terminal_lifecycle.tex L1-reach found "$PE"
check_model terminal_lifecycle_no_deadline_buggy.tex L1-reach found "$PE"
check_ctl terminal_lifecycle.tex "$L1" holds
check_ctl terminal_lifecycle_no_deadline_buggy.tex "$L1" violated
# A held session can always be closed by the user.
for name in NAME1 NAME2; do
  way_out="AG({$name:dom(daemon) & dstate($name)=held} => EF({$name:closedByUser}))"
  log="$LOG_DIR/terminal_lifecycle-way-out-$name.log"
  "$PROBCLI" docs/specs/terminal_lifecycle.tex -p DEFAULT_SETSIZE 2 -ctlformula "$way_out" >"$log" 2>&1 || true
  grep -q '^CTL Formula TRUE' "$log" || fail "way out of held: $name" "$log"
  echo "PASS: terminal_lifecycle.tex way-out $name holds"
done

for model in "${models[@]}"; do
  if [[ "$model" != terminal_lifecycle.tex ]]; then
    check_model "$model" I7 'not found' "$I7"
  fi
  check_model "$model" I5-deadlock 'not found'
done
for model in "${held_variants[@]}"; do
  check_model "$model" I5-deadlock 'not found'
done
release_models=(
  terminal_release.tex
  terminal_release_channel_buggy.tex
  terminal_release_attach_buggy.tex
  terminal_release_late_reply_buggy.tex
)
for model in "${release_models[@]}"; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/specs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
  echo "PASS: $model fuzz"
done
check_model terminal_release.tex R1 'not found' "$R1"
check_model terminal_release.tex R2 'not found' "$R2"
for model in terminal_release_channel_buggy.tex terminal_release_attach_buggy.tex \
  terminal_release_late_reply_buggy.tex; do
  check_model "$model" R1 found "$R1"
  check_model "$model" R2 found "$R2"
done
for model in "${release_models[@]}"; do
  check_model "$model" R3-deadlock 'not found'
done
reopen_models=(
  terminal_reopen.tex
  terminal_reopen_committed_buggy.tex
  terminal_reopen_closeidle_buggy.tex
  terminal_reopen_defer_buggy.tex
  terminal_reopen_retry_buggy.tex
)
for model in "${reopen_models[@]}"; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/specs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
  echo "PASS: $model fuzz"
done
FF='failedCh/={}'
OO='conn=linked & ran(dview)/\{asked,live,ended}={} & owed=settled & #c.(c:dom(dbound) & (c|->aclose)/:ran(sent) & (c|->aclose)/:ran(wq))'
CC='collateral/={}'
check_model terminal_reopen.tex F 'not found' "$FF" 3
check_model terminal_reopen.tex O 'not found' "$OO" 3
check_model terminal_reopen.tex C 'not found' "$CC" 3
check_model terminal_reopen.tex D-deadlock 'not found' "" 3
check_model terminal_reopen_committed_buggy.tex F found "$FF" 3
check_model terminal_reopen_committed_buggy.tex O found "$OO" 3
check_model terminal_reopen_closeidle_buggy.tex F found "$FF" 3
check_model terminal_reopen_defer_buggy.tex O found "$OO" 3
check_model terminal_reopen_retry_buggy.tex O found "$OO" 3

# P: a deferred attach's request is eventually sent, not just un-held (liveness).
PP='G({CH1 : deferred & nameOf(CH1) /: ran(dom(dview |> {cancelled}) <| nameOf)} => F{(CH1|->areq) : ran(wq) \/ ran(sent) or CH1 : dom(dbound) or CH1 /: dom(dview)})'
check_ltl() {
  local model="$1" formula="$2" expected="$3"
  local log="$LOG_DIR/${model%.tex}-P.log"
  "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 3 -ltlformula "$formula" >"$log" 2>&1 || true
  if [[ "$expected" == holds ]]; then
    grep -q '^LTL Formula TRUE' "$log" || fail "$model P: expected the progress property to hold" "$log"
  else
    grep -q 'Counterexample found' "$log" || fail "$model P: expected a counterexample" "$log"
  fi
  echo "PASS: $model P $expected"
}
for model in terminal_reopen.tex terminal_reopen_nosend_buggy.tex terminal_reopen_drop_buggy.tex; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/specs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
done
FAIR='WF(SendDeferred) & WF(Flush)'
check_ltl terminal_reopen.tex "$FAIR => $PP" holds
check_ltl terminal_reopen_nosend_buggy.tex "$PP" violated
check_ltl terminal_reopen_drop_buggy.tex "$FAIR => $PP" violated
echo "PASS: all terminal lifecycle checks"
