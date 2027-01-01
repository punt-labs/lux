#!/usr/bin/env bash
# Verify the late-Display grace model: invariants, liveness, deadlock freedom and fidelity counterexamples.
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
LOG_DIR="$(mktemp -d "$ROOT/.tmp/late-display-grace-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"

# L1-L3: history flags set by a reap whose precondition failed.
L1='badStop = fset'
L2='badGen = fset'
L3='badServed = fset'
# L6: a Display the grace waited out is charged a death. L7: a reap with no death on record.
L6='badCharge = fset'
L7='badUncharged = fset'
CTL_CHARGEABLE='AG({reaped = fset} => EF({death = fclear}))'
# L8: a stop ends the grace with the unjudged Display's death still queued.
L8='stoppedGrace = fset & death = fset'
# L9: a reap of a Display that was draining at the kill, below the streak bound.
L9='badGood = fset'
# Reachability: the safe reap happens by each of its two routes.
RV_REAP_GONE='dstate = dgone & served = fclear'
RV_REAP_BOUND='dstate = dgone & served = fset'
# L4: a Display that never drains, or never serves, is eventually reaped.
LTL_NODRAIN='G({dstate = dnodrain} => F({dstate = dgone} or {stopping = fset}))'
LTL_WEDGED='G({dstate = dwedged} => F({dstate = dgone} or {stopping = fset}))'

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

NO_CE='No counter ?-?example found'
errors_reported() {
  grep -Eq '^! Total Errors: *[1-9]' "$1"
}

check_model() {
  local model="$1" label="$2" expected="$3" goal="${4:-}"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  local args=("docs/specs/$model" -model_check -p DEFAULT_SETSIZE 2)
  if [[ -n "$goal" ]]; then
    args+=(-nodead -goal "$goal")
  fi
  local status=0
  nice -n 19 "$PROBCLI" "${args[@]}" >"$log" 2>&1 || status=$?
  if [[ "$expected" == found ]]; then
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

# An LTL formula holds on every path of the model, or has a counterexample.
check_ltl() {
  local model="$1" label="$2" expected="$3" formula="$4"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  nice -n 19 "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 2 -ltlformula "$formula" >"$log" 2>&1 || true
  if [[ "$expected" == holds ]]; then
    grep -q '^LTL Formula TRUE' "$log" || fail "$model $label: LTL formula does not hold" "$log"
  else
    grep -q '^! Model Check Counterexample found for:' "$log" || fail "$model $label: no LTL counterexample" "$log"
  fi
  echo "PASS: $model $label LTL $expected"
}

check_ctl() {
  local model="$1" label="$2" formula="$3"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  nice -n 19 "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 2 -ctlformula "$formula" >"$log" 2>&1 || true
  grep -q '^CTL Formula TRUE' "$log" || fail "$model $label: CTL formula does not hold" "$log"
  echo "PASS: $model $label CTL holds"
}

check_enabled() {
  local model="$1" label="$2" formula="$3"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  nice -n 19 "$PROBCLI" "docs/specs/$model" -p DEFAULT_SETSIZE 2 -ctlformula "$formula" >"$log" 2>&1 || true
  grep -q '^CTL Formula TRUE' "$log" || fail "$model $label: operation never enabled" "$log"
  echo "PASS: $model $label reachable"
}

variants=(proto_error_escapes no_streak_bound stop_ignored snap_after_pause split_check_reap serving_keeps_death stop_keeps_death no_final_redial reconnect_keeps_death)
models=(late_display_grace.tex)
for v in "${variants[@]}"; do
  models+=("late_display_grace_${v}_buggy.tex")
done
for model in "${models[@]}"; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/specs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
  echo "PASS: $model fuzz"
done

# The fidelity variants first: each must reproduce the defect it is named for.
check_ltl late_display_grace_proto_error_escapes_buggy.tex L4-wedged violated "$LTL_WEDGED"
check_ltl late_display_grace_no_streak_bound_buggy.tex L4-nodrain violated "$LTL_NODRAIN"
check_model late_display_grace_stop_ignored_buggy.tex L1 found "$L1"
check_model late_display_grace_snap_after_pause_buggy.tex L2 found "$L2"
check_model late_display_grace_split_check_reap_buggy.tex L1 found "$L1"
check_model late_display_grace_split_check_reap_buggy.tex L2 found "$L2"
check_model late_display_grace_serving_keeps_death_buggy.tex L6 found "$L6"
check_model late_display_grace_stop_keeps_death_buggy.tex L8 found "$L8"
check_model late_display_grace_no_final_redial_buggy.tex L9 found "$L9"
check_model late_display_grace_reconnect_keeps_death_buggy.tex L6 found "$L6"

# The fixed design: every property holds over all states.
check_model late_display_grace.tex L1 'not found' "$L1"
check_model late_display_grace.tex L2 'not found' "$L2"
check_model late_display_grace.tex L3 'not found' "$L3"
check_model late_display_grace.tex L6 'not found' "$L6"
check_model late_display_grace.tex L7 'not found' "$L7"
check_model late_display_grace.tex L8 'not found' "$L8"
check_model late_display_grace.tex L9 'not found' "$L9"
check_ctl late_display_grace.tex L7-chargeable "$CTL_CHARGEABLE"
check_model late_display_grace.tex L5-deadlock 'not found'
check_ltl late_display_grace.tex L4-nodrain holds "$LTL_NODRAIN"
check_ltl late_display_grace.tex L4-wedged holds "$LTL_WEDGED"

# Reachability: the properties are not vacuous.
check_model late_display_grace.tex R-reap-gone found "$RV_REAP_GONE"
check_model late_display_grace.tex R-reap-bound found "$RV_REAP_BOUND"
check_enabled late_display_grace.tex R-final-redial 'EF(e(FinalRedialServed))'
check_enabled late_display_grace.tex R-reap-at-final-bound 'EF({dstate = dgood & streak + 1 = LateBound & wphase = wcheck} & e(ReapChecked))'
check_enabled late_display_grace.tex R-abort-stop 'EF({stopping = fset & wphase = wcheck} & e(AbortReapStopping))'
check_enabled late_display_grace.tex R-abort-reconnect 'EF({advanced = fset & wphase = wcheck & death = fset} & e(AbortReapReconnected))'
check_enabled late_display_grace.tex R-charge-after-reap 'EF({reaped = fset} & e(ChargeDeath))'
check_enabled late_display_grace.tex R-forgive 'EF({lateServed = fset & death = fclear} & e(PushUnresponsive))'
check_enabled late_display_grace.tex R-protocol-error 'EF(e(RedialProtocolError))'
check_enabled late_display_grace.tex R-grace-stopped 'EF(e(GraceStopped))'
echo "PASS: all late-display-grace model checks"
