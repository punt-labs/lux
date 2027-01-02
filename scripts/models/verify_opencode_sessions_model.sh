#!/usr/bin/env bash
# Prove bounded safety and require concrete counterexamples for each mutant.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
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
# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"
out=${MODEL_OUTPUT_DIR:-$ROOT/.tmp}
mkdir -p "$out"
LOG_DIR=$(mktemp -d "$out/opencode-sessions.XXXXXX")
echo "Verification logs: $LOG_DIR"
# ProB needs one flat state and Init per run. Type-check the complete source
# as well as the two projections and their independently generated mutants.
source_tex="$ROOT/docs/specs/opencode_sessions.tex"
cp "$source_tex" "$LOG_DIR/source.tex"
sed '/^% Begin lifecycle/,/^% End lifecycle/d' "$source_tex" > "$LOG_DIR/model.tex"
sed -e '/^% Begin registry/,/^% End registry/d' -e 's/{StartLifecycle}/{Init}/' \
  "$source_tex" > "$LOG_DIR/lifecycle.tex"
sed 's/peer \\mapsto peer/peer \\mapsto oldA/' "$LOG_DIR/model.tex" > "$LOG_DIR/shared.tex"
sed '/^live.*cup/s/\(.*\) (\(.*\) \\cap current)/\1 \2/' "$LOG_DIR/model.tex" > "$LOG_DIR/late.tex"
sed '/^t? .*asking .*cap current/s/ \\cap current//' "$LOG_DIR/model.tex" > "$LOG_DIR/permission.tex"
sed '/^live.*setminus .*t?/s/t?/nextA/' "$LOG_DIR/model.tex" > "$LOG_DIR/cleanup.tex"
sed '/^closing.*cup .*live/s/ .*cup .*$/ = closing \\\\/' "$LOG_DIR/model.tex" > "$LOG_DIR/leak.tex"
life="$LOG_DIR/lifecycle.tex"
sed '/^setting=restored .*implies/d' "$life" > "$LOG_DIR/epoch.tex"
sed '/^targets? =/s/ \\cap snapshot//' "$life" > "$LOG_DIR/snapshot.tex"
sed '/^renewed.*cup/s/(\(.*\) \\cap leased)/\1/' "$life" > "$LOG_DIR/expired.tex"
sed '/^due.*setminus/s/ \\setminus .*$/ \\\\/' "$life" > "$LOG_DIR/noreset.tex"
sed '/^socket.*e?.*writer/s/=writer/=\\emptyset/' "$life" > "$LOG_DIR/steal.tex"
sed '/^socket.*e?.*writer/s/{e?/{prior/' "$life" > "$LOG_DIR/unpaired.tex"
sed '/^writer.*emptyset .*event/s/=absent/=event/' "$life" > "$LOG_DIR/orphan.tex"
for name in source model shared late permission cleanup leak lifecycle \
  epoch snapshot expired noreset steal unpaired orphan; do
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

epoch='setting=restored & prior:http'
snapshot='fresh:removed'
expired='prior:renewed & prior:socket & prior/:leased'
noreset='renewed /\ due /= {}'
steal='event=diverted'
unpaired='prior:socket & fresh:http'
orphan='event=waiting & prior:socket & prior/:leased'
check_model 3 "$LOG_DIR/epoch.tex" epoch-fidelity found "$epoch"
check_model 3 "$LOG_DIR/snapshot.tex" snapshot-fidelity found "$snapshot"
check_model 3 "$LOG_DIR/expired.tex" expired-fidelity found "$expired"
check_model 3 "$LOG_DIR/noreset.tex" noreset-fidelity found "$noreset"
check_model 3 "$LOG_DIR/steal.tex" steal-fidelity found "$steal"
check_model 3 "$LOG_DIR/unpaired.tex" unpaired-fidelity found "$unpaired"
check_model 3 "$LOG_DIR/orphan.tex" orphan-fidelity found "$orphan"

check_model 3 "$life" lifecycle-deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' "$LOG_DIR/lifecycle-deadlock.log" || fail 'coverage' "$LOG_DIR/lifecycle-deadlock.log"
ownership='socket <: http & leased <: http & card(http)<=1 & writer=leased'
lease='due <: leased & renewed <: leased & (event/=absent => leased/={})'
check_model 3 "$life" lifecycle-safety 'not found' \
  "($epoch) or ($snapshot) or ($expired) or ($noreset) or ($steal) or ($unpaired) or ($orphan) or not($ownership & $lease)"
check_model 3 "$life" pending-restored found 'prior:pending & fresh:http'
check_model 3 "$life" delayed-off found 'prior:snapshot & fresh:socket & event=delivered'
check_model 3 "$life" lapsed found 'prior:renewing & prior:socket & prior/:leased'
check_model 3 "$life" heartbeat-delivery found 'fresh:renewed & event=delivered'
