#!/usr/bin/env bash
# DES-182: check one pair, including races at both confirmation boundaries.
set -euo pipefail
ROOT=$(git rev-parse --show-toplevel)
if [[ -z ${PROBCLI:-} ]]; then
  PROBCLI=$(command -v probcli) || PROBCLI="$HOME/Applications/ProB/probcli"
fi
mkdir -p "$ROOT/.tmp"
LOG_DIR=$(mktemp -d "$ROOT/.tmp/mesh.XXXXXX")
echo "Evidence: $LOG_DIR"
fail() { echo "FAIL: $1" >&2; cat "$2" >&2; exit 1; }
# shellcheck source=scripts/prob_model_check.sh
source "$ROOT/scripts/prob_model_check.sh"
cd "$LOG_DIR"
cp "$ROOT/docs/specs/room_mesh.tex" mesh.tex
fuzz -t mesh.tex > mesh.types

# Each SIDE represents one origin's inventory at the peer. No direction
# can confirm while a row from its snapshot is still missing.
unsafe='bad=1 or not(copies <: rows) or not(cut <: rows)
 or (roster=removed & phase/=down)
 or (phase=down & (confirmed/={} or cut/={}))
 or not((confirmed /\ cut) <: copies)
 or (phase=complete & (confirmed/=SIDE or rows/=cut or copies/=rows or evidence/=clear))'

damage() {
  local name=$1 edit=$2 goal=$3 model=${4:-mesh}
  sed "$edit" "$model.tex" > "$name.tex"
  if cmp -s "$model.tex" "$name.tex"; then fail "missing mutation: $name" "$model.tex"; fi
  fuzz -t "$name.tex" > "$name.types"
  check_model 4 "$LOG_DIR/$name.tex" "$name" found "$goal"
}

# Bound each witness to withdrawal (2) followed by a stale join (1).
# Check both the Display's registration and the receiving Hub's cache.
cp "$ROOT/docs/specs/room_roster.tex" roster.tex
fuzz -t roster.tex > roster.types
damage staleRegistration 's/v? > accepted/v? > 0/' 'bad=1 & choice=2 & accepted=1' roster
damage staleIntroduction 's/v? > cached/v? > 0/' 'bad=1 & choice=2 & cached=1' roster
PROB_EXTRA=(-goal 'bad=1 or cached>accepted or accepted>choice')
check_model 4 "$LOG_DIR/roster.tex" roster-safety-and-deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' roster-safety-and-deadlock.log || fail 'roster coverage' roster-safety-and-deadlock.log
PROB_EXTRA=()

damage reusedSession "s/session' = .*session = red .*red /session' = session /" 'bad=1'
damage displayRevokes "/schema}{ToggleDisplay}/,/end{schema}/s/^  roster' = roster/  roster' = removed/" 'bad=1'
damage removedDial '/schema}{Connect}/,/end{schema}/s/roster = admitted .*phase = down/phase = down/' 'roster=removed & phase/=down'
damage delayedStop "/schema}{Remove}/,/end{schema}/s/phase' = down/phase' = \\\\IF display = absent \\\\THEN phase \\\\ELSE down/" 'roster=removed & display=absent & phase/=down'
damage offlineAdmission '/schema}{Reintroduce}/,/end{schema}/s/display = present \\land //' 'bad=1'
damage lateAck '/schema}{Acknowledge}/,/end{schema}/s/s? = session .*t? = round/t? = round/' 'bad=1'
damage oldRound '/schema}{Acknowledge}/,/end{schema}/s/s? = session .*t? = round/s? = session/' 'bad=1'
damage earlyAck '/^  d? .*notin cut /d' 'not((confirmed /\ cut) <: copies)'
damage staleCut '/^  cut = rows /d' 'phase=complete & rows/=cut'
damage oneWay '/^  confirmed = SIDE /d' 'phase=complete & confirmed/=SIDE'
damage ignoreConflict '/^  evidence = clear /d' 'phase=complete & evidence=conflict'

# The fifth check_model argument disables deadlock detection. Pass the
# unsafe goal through PROB_EXTRA instead so both checks run together.
PROB_EXTRA=(-goal "$unsafe")
check_model 4 "$LOG_DIR/mesh.tex" safety-and-deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' safety-and-deadlock.log || fail coverage safety-and-deadlock.log

# Also check for a stuck repair when no more environmental events arrive.
# Keep Restore for conflicts and allow external events after completion.
awk '
  /schema}\{(ToggleDisplay|Split|Remove|DetectConflict|Append)}/ { guard=1 }
  { print }
  guard && /^\\where/ { print "  phase \\neq comparing \\\\"; guard=0; count++ }
  END { if (count != 5) exit 1 }
' mesh.tex > quiet.tex
fuzz -t quiet.tex > quiet.types
check_model 4 "$LOG_DIR/quiet.tex" quiet-deadlock 'not found'

# Without Finish, a quiet, fully confirmed pair must deadlock. Require
# ProB's actual deadlock report, not just a failed process or missing goal.
sed '/schema}{Finish}/,/end{schema}/d' quiet.tex > stuck.tex
fuzz -t stuck.tex > stuck.types
"$PROBCLI" stuck.tex -model_check -p MAXINT 4 > stuck.log 2>&1 || fail 'stuck ProB' stuck.log
if ! grep -Ei 'deadlock (found|in state)|found deadlock|! *deadlock' stuck.log || [[ $(prob_error_count stuck.log) != 1 ]]; then
  fail 'expected deadlock without Finish' stuck.log
fi
echo 'PASS: deadlock without Finish'

trace() {
  local name=$1 refused=${2:-} log="$1.trace.log" step count=0
  cp "${3:-mesh}.tex" "$name.tex"
  {
    echo "machine('$name')."
    echo "'\$initialise_machine'."
    while read -r step; do echo "$step."; ((count+=1)); done
  } > "$name.trace"
  "$PROBCLI" "$name.tex" -t > "$log" 2>&1 || fail "$name replay" "$log"
  if grep -q safe_read "$log" || ! grep -Fxq "Starting trace check of length $((count+1))" "$log"; then
    fail "$name malformed or truncated" "$log"
  fi
  if [[ -n $refused ]]; then
    # ProB includes initialisation in the length but excludes it from the replay count.
    if ! grep -q 'trace_checking_fails' "$log" || ! grep -q "OPERATION:$refused," "$log" ||
       ! grep -q "replayed $((count-1))/$((count+1)) operations" "$log" || [[ $(prob_error_count "$log") != 1 ]]; then
      fail "$name expected $refused refusal" "$log"
    fi
  else
    if ! grep -q 'Trace checking successful' "$log" || grep -Eq 'error occurred|Total Errors: [1-9]' "$log"; then
      fail "$name" "$log"
    fi
  fi
  echo "PASS: $name ${refused:+refused $refused}"
}

trace offlineWithdrawal <<'TRACE'
'Append'(east)
'Connect'
'Commit'(east,blue,red)
'ToggleDisplay'
'Remove'
'Append'(west)
'ToggleDisplay'
'Reintroduce'
'Connect'
'Acknowledge'(east,red,red)
'Commit'(west,red,red)
'Acknowledge'(west,red,red)
'Finish'
TRACE

trace recovery <<'TRACE'
'Append'(east)
'Connect'
'Commit'(east,blue,red)
'ToggleDisplay'
'Acknowledge'(east,blue,red)
'Split'
'Connect'
'Acknowledge'(east,red,red)
'Append'(west)
'Repeat'
'Commit'(west,red,blue)
'Acknowledge'(west,red,blue)
'Acknowledge'(east,red,blue)
'Finish'
'ToggleDisplay'
'Remove'
'Reintroduce'
'Connect'
'Acknowledge'(east,blue,red)
'Acknowledge'(west,blue,red)
'DetectConflict'
'Split'
'Restore'
'Connect'
'Acknowledge'(east,red,red)
'Acknowledge'(west,red,red)
'Finish'
TRACE

# Require the identical steps to succeed with only the named defect.
# A malformed final operation cannot serve as evidence of refusal.
refuse() {
  local name=$1 operation=$2 mutant=$3
  cat > "$name.steps"
  trace "$name" "$operation" < "$name.steps"
  trace "${name}Damaged" '' "$mutant" < "$name.steps"
}

refuse withdrawn Connect removedDial <<'TRACE'
'Connect'
'Remove'
'Connect'
TRACE
refuse offlineAck Acknowledge delayedStop <<'TRACE'
'Connect'
'ToggleDisplay'
'Remove'
'Acknowledge'(east,blue,red)
TRACE
refuse offlineDial Connect removedDial <<'TRACE'
'ToggleDisplay'
'Remove'
'Connect'
TRACE
refuse offlineReadmit Reintroduce offlineAdmission <<'TRACE'
'ToggleDisplay'
'Remove'
'Reintroduce'
TRACE
refuse returnedDisplay Connect removedDial <<'TRACE'
'ToggleDisplay'
'Remove'
'ToggleDisplay'
'Connect'
TRACE
refuse replaced Acknowledge lateAck <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red)
'Split'
'Connect'
'Acknowledge'(east,blue,red)
TRACE
refuse repeated Acknowledge oldRound <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red)
'Append'(west)
'Repeat'
'Acknowledge'(east,blue,red)
TRACE
refuse intervening Finish staleCut <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red)
'Acknowledge'(west,blue,red)
'Append'(east)
'Finish'
TRACE
refuse disputed Finish ignoreConflict <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red)
'Acknowledge'(west,blue,red)
'DetectConflict'
'Finish'
TRACE
