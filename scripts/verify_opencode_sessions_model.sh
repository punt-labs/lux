#!/usr/bin/env bash
# Prove bounded safety and require concrete counterexamples for each mutant.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
checker=${PROBCLI:-$HOME/Applications/ProB/probcli}
FUZZ=${FUZZ:-fuzz}
timer=$(command -v timeout || command -v gtimeout) || {
  echo 'Install GNU coreutils for timeout or gtimeout' >&2
  exit 1
}
bounded() { "$timer" -k 5 "${MODEL_TIMEOUT:-120}" "$@"; }
prob() { bounded "$checker" "$@"; }
PROBCLI=prob
PROB_EXTRA=(-bf -p MAX_OPERATIONS 100)
fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}
# shellcheck source=scripts/prob_model_check.sh
source "$ROOT/scripts/prob_model_check.sh"
out=${MODEL_OUTPUT_DIR:-$ROOT/.tmp}
mkdir -p "$out"
LOG_DIR=$(mktemp -d "$out/opencode-sessions.XXXXXX")
echo "Verification logs: $LOG_DIR"
cp "$ROOT/docs/specs/opencode_sessions.tex" "$LOG_DIR/model.tex"
sed 's/peer \\mapsto peer/peer \\mapsto oldA/' "$LOG_DIR/model.tex" > "$LOG_DIR/shared.tex"
sed '/^live.*cup/s/\(.*\) (\(.*\) \\cap current)/\1 \2/' "$LOG_DIR/model.tex" > "$LOG_DIR/late.tex"
sed '/^t? .*asking .*cap current/s/ \\cap current//' "$LOG_DIR/model.tex" > "$LOG_DIR/permission.tex"
sed '/^live.*setminus .*t?/s/t?/nextA/' "$LOG_DIR/model.tex" > "$LOG_DIR/cleanup.tex"
sed '/^closing.*cup .*live/s/ .*cup .*$/ = closing \\\\/' "$LOG_DIR/model.tex" > "$LOG_DIR/leak.tex"
for name in model shared late permission cleanup leak; do
  log="$LOG_DIR/$name-fuzz.log"
  (cd "$LOG_DIR" && bounded "$FUZZ" -t "./$name.tex") > "$log" 2>&1 || fail "$name fuzz" "$log"
  echo "PASS: $name fuzz"
done

wrong='peer:received'
late='oldA:live & oldA/:current'
permission='oldA:busy & oldA/:current'
cleanup='nextA:busy & nextA/:live & nextA/:opening'
leak='oldA:connected & oldA/:live & oldA/:closing'
check_model 3 "$LOG_DIR/shared.tex" shared-fidelity found "$wrong"
check_model 3 "$LOG_DIR/late.tex" late-fidelity found "$late"
check_model 3 "$LOG_DIR/permission.tex" permission-fidelity found "$permission"
check_model 3 "$LOG_DIR/cleanup.tex" cleanup-fidelity found "$cleanup"
check_model 3 "$LOG_DIR/leak.tex" leak-fidelity found "$leak"

model="$LOG_DIR/model.tex"
check_model 3 "$model" deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' "$LOG_DIR/deadlock.log" || fail 'coverage' "$LOG_DIR/deadlock.log"
check_model 3 "$model" isolation 'not found' \
  "($wrong) or nextA:received or card(ran(route))/=3 or not(queued <: route[live])"
calls='busy <: current & busy <: (live \/ opening) & joined <: (busy /\ opening)'
bindings='live <: current & live /\ opening = {} & closing /\ current = {}'
transports='connected = (live \/ closing) & connected /\ opening = {}'
check_model 3 "$model" lifetime 'not found' \
  "($late) or ($permission) or ($cleanup) or ($leak) or not($calls & $bindings & $transports)"
check_model 3 "$model" coalesced found 'oldA:joined & peer:live'
check_model 3 "$model" delivered found 'oldA:received & peer:live'
check_model 3 "$model" replacement found 'oldA:closing & nextA:live'
