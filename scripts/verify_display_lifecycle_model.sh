#!/usr/bin/env bash
# Verify the Display lifecycle model: singleton invariants, deadlock freedom, the SIGTERM restart contract and its fidelity variant.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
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
# Fixed, documented log directory (.tmp/display-lifecycle-model), cleared per run
# so the artifacts always match the current code.
LOG_DIR="$ROOT/.tmp/display-lifecycle-model"
rm -rf "$LOG_DIR"
mkdir -p "$LOG_DIR"
echo "Verification logs: $LOG_DIR"

INV1='card({a|a:AGENT & phase(a)=serving})>1'
INV2='#a.(a:AGENT & phase(a):{listening,serving} & socketStatus/=slistening)'
INV3='card({a|a:AGENT & phase(a):{bound,listening,serving}})>1'
INV6='stopCause=sigtermStop & exitCode/=exitfail'
INV7='stopCause=quitStop & exitCode/=exitok'
INV8='#a.(a:retired & phase(a)/=exited)'
INV9='exitCode=exitfail & !a.(a:AGENT => (phase(a)/=exited or a:retired))'
INV10='(failed/={} & exitCode/=exitfail) or (failed={} & exitCode=exitfail)'
# Non-vacuity: both stops happen, and the supervisor's restart is reached only
# through Restart, the one operation that sets restarts to hasRestarted and the
# only one that relaunches an agent after a failure exit. A SIGTERM stop leaves
# a stale socket, and the restarted display then listens again, which it can do
# only after the next start clears that socket.
RV_SIGTERM='stopCause=sigtermStop & exitCode=exitfail & socketStatus=sstale'
RV_QUIT='stopCause=quitStop & exitCode=exitok'
RV_RESTART='restarts=hasRestarted'
RV_REAPED='stopCause=sigtermStop & exitCode=exitfail & socketStatus=sabsent'
RV_REAP_RESTART='restarts=hasRestarted & #a.(phase(a)=reaping)'
RV_RECOVERED='restarts=hasRestarted & socketStatus=slistening'

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

NO_CE='No counter ?-?example found'

check_model() {
  local model="$1" label="$2" expected="$3" goal="${4:-}"
  local log="$LOG_DIR/${model%.tex}-$label.log"
  local args=("docs/$model" -model_check -p DEFAULT_SETSIZE 2)
  if [[ -n "$goal" ]]; then
    args+=(-nodead -goal "$goal")
  fi
  local status=0
  "$PROBCLI" "${args[@]}" >"$log" 2>&1 || status=$?
  if [[ "$expected" == found ]]; then
    if ! { grep -q '^Found GOAL in state id ' "$log" &&
      grep -Eq '^! Total Errors: *1, *Warnings: *0$' "$log" &&
      grep -q '^! goal_found$' "$log"; }; then
      fail "$model $label: expected goal not found, or other errors" "$log"
    fi
  else
    [[ "$status" -eq 0 ]] || fail "$model $label: ProB failed" "$log"
    if grep -Eq '^! Total Errors: *[1-9]' "$log"; then
      fail "$model $label: ProB reported model-check errors" "$log"
    fi
    if ! { grep -Eq "$NO_CE"'\. ALL states visited\.' "$log" &&
      ! grep -q 'error occurred' "$log"; }; then
      fail "$model $label: unexpected counterexample or incomplete search" "$log"
    fi
  fi
  echo "PASS: $model $label $expected ($(sed -n 's/^States analysed: //p' "$log") states)"
}

for model in display_lifecycle.tex display_lifecycle_sigterm_exit_ok_buggy.tex \
  display_lifecycle_reset_unguarded_buggy.tex \
  display_lifecycle_restart_unguarded_buggy.tex \
  display_lifecycle_restart_wrong_agent_buggy.tex \
  display_lifecycle_cleanup_live_buggy.tex; do
  log="$LOG_DIR/${model%.tex}-fuzz.log"
  "$FUZZ" -t "docs/$model" >"$log" 2>&1 || fail "$model: fuzz failed" "$log"
  echo "PASS: $model fuzz"
done

# The fidelity variant must reach the violation it is named for.
check_model display_lifecycle_sigterm_exit_ok_buggy.tex INV6 found "$INV6"
check_model display_lifecycle_reset_unguarded_buggy.tex INV8 found "$INV8"
check_model display_lifecycle_restart_unguarded_buggy.tex INV9 found "$INV9"
check_model display_lifecycle_restart_wrong_agent_buggy.tex INV10 found "$INV10"
check_model display_lifecycle_cleanup_live_buggy.tex INV2 found "$INV2"

# Invariant 2 is a property of the transition relation: only these operations
# may assign socketStatus' = sabsent. Two never touch a live socket by guard;
# two end the owner they unlink for. SigtermStop leaves the socket stale.
INV2_EXPECTED='CleanupStale Init QuitStop Reap ReapDead'
# The name is reset at every end of schema, and an assignment outside any
# schema is reported as "(outside-schema)" so it fails the comparison.
INV2_ACTUAL="$(awk '
  /\\begin\{schema\}\{/ { name = $0; sub(/.*\{schema\}\{/, "", name); sub(/\}.*/, "", name) }
  /\\end\{schema\}/ { name = ""; next }
  /^%|\\texttt/ { next }
  /socketStatus\x27[[:space:]]*(=|\\in)[[:space:]]*(\\\{[[:space:]]*)?sabsent|sabsent.*socketStatus\x27/ {
    print (name == "" ? "(outside-schema)" : name)
  }
' docs/display_lifecycle.tex | sort -u | tr '\n' ' ' | sed 's/ $//')"
[[ "$INV2_ACTUAL" == "$INV2_EXPECTED" ]] || {
  echo "FAIL: display_lifecycle.tex Invariant 2: operations assigning sabsent are '$INV2_ACTUAL', expected '$INV2_EXPECTED'" >&2
  exit 1
}
echo "PASS: display_lifecycle.tex INV2 sabsent assigned only by: $INV2_EXPECTED"

# The intact model: every invariant holds over all states, with no deadlock.
check_model display_lifecycle.tex deadlock 'not found'
check_model display_lifecycle.tex INV1 'not found' "$INV1"
check_model display_lifecycle.tex INV2 'not found' "$INV2"
check_model display_lifecycle.tex INV3 'not found' "$INV3"
check_model display_lifecycle.tex INV6 'not found' "$INV6"
check_model display_lifecycle.tex INV7 'not found' "$INV7"
check_model display_lifecycle.tex INV8 'not found' "$INV8"
check_model display_lifecycle.tex INV9 'not found' "$INV9"
check_model display_lifecycle.tex INV10 'not found' "$INV10"
check_model display_lifecycle.tex RV_SIGTERM found "$RV_SIGTERM"
check_model display_lifecycle.tex RV_QUIT found "$RV_QUIT"
check_model display_lifecycle.tex RV_RESTART found "$RV_RESTART"
check_model display_lifecycle.tex RV_REAPED found "$RV_REAPED"
check_model display_lifecycle.tex RV_REAP_RESTART found "$RV_REAP_RESTART"
check_model display_lifecycle.tex RV_RECOVERED found "$RV_RECOVERED"
echo "display lifecycle model: all checks passed"
