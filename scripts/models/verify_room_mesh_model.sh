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
# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"
cd "$LOG_DIR"
cp "$ROOT/docs/specs/room_mesh.tex" mesh.tex
fuzz -t mesh.tex > mesh.types

# Each SIDE represents one origin's inventory at the peer. No direction
# can confirm while a row from its snapshot is still missing.
unsafe='bad=1 or not(copies <: rows) or not(cut <: rows)
 or (roster=removed & phase/=down)
 or (phase:{down,interrupted} & (confirmed/={} or cut/={}))
 or (env=frozen & (phase=complete or roster=removed))
 or not((confirmed /\ cut) <: copies)
 or (phase=complete & (confirmed/=SIDE or rows/=cut or copies/=rows or evidence/=clear))'

damage() {
  local name=$1 edit=$2 goal=$3 model=${4:-mesh}
  sed "$edit" "$model.tex" > "$name.tex"
  if cmp -s "$model.tex" "$name.tex"; then fail "missing mutation: $name" "$model.tex"; fi
  fuzz -t "$name.tex" > "$name.types"
  check_model 4 "$LOG_DIR/$name.tex" "$name" found "$goal"
}

# Match ordered steps in ProB's counterexample, ignoring state annotations.
witness() {
  local log=$1.log
  shift
  awk -v steps="$*" '
    BEGIN { n=split(steps, expected, " "); i=1 }
    /^ *[0-9]+: / {
      op=$2
      if (expected[i] !~ /\(/) sub(/\(.*/, "", op)
      if (op == expected[i]) i++
    }
    END { exit i <= n }
  ' "$log" || fail "missing witness: $*" "$log"
}

# Bound each witness to withdrawal (2) followed by a stale join (1).
# Check both the Display's registration and the receiving Hub's cache.
cp "$ROOT/docs/specs/room_roster.tex" roster.tex
fuzz -t roster.tex > roster.types
damage staleRegistration 's/v? > accepted/v? > 0/' 'bad=1 & choice=2 & accepted=1' roster
damage staleIntroduction 's/v? > cached/v? > 0/' 'bad=1 & choice=2 & cached=1 & issued={1,2}' roster
witness staleIntroduction 'Register(1)' 'Register(2)' 'Introduce(2)' 'Introduce(1)'
damage unissued 's/v? \\in issued/v? \\leq accepted/' 'choice=2 & issued={2} & cached=1' roster
PROB_EXTRA=(-goal 'bad=1 or cached>accepted or accepted>choice or (cached/=0 & cached/:issued)')
check_model 4 "$LOG_DIR/roster.tex" roster-safety-and-deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' roster-safety-and-deadlock.log || fail 'roster coverage' roster-safety-and-deadlock.log
PROB_EXTRA=()

damage reusedSession "/schema}{Connect}/,/end{schema}/s/session' = /session' = \\\\IF phase = interrupted \\\\THEN session \\\\ELSE /" 'bad=1'
witness reusedSession Connect Split Connect
damage withdrawalLoss "/schema}{Remove}/,/end{schema}/s/copies' = copies/copies' = \\\\emptyset/" 'bad=1'
witness withdrawalLoss Commit Remove
damage splitLoss "/schema}{Split}/,/end{schema}/s/rows' = rows/rows' = \\\\emptyset/" 'bad=1'
witness splitLoss Append Split
damage displayRevokes "/schema}{ToggleDisplay}/,/end{schema}/s/^  roster' = roster/  roster' = removed/" 'bad=1'
damage removedDial '/schema}{Connect}/,/end{schema}/s/roster = admitted \\land //' 'roster=removed & phase/=down'
damage delayedStop "/schema}{Remove}/,/end{schema}/s/phase' = down/phase' = \\\\IF display = absent \\\\THEN phase \\\\ELSE down/" 'roster=removed & display=absent & phase/=down'
damage offlineAdmission '/schema}{Reintroduce}/,/end{schema}/s/display = present \\land //' 'bad=1'
damage lateAck '/schema}{Acknowledge}/,/end{schema}/s/s? = session .*t? = round/t? = round/' 'bad=1'
damage oldRound '/schema}{Acknowledge}/,/end{schema}/s/s? = session .*t? = round/s? = session/' 'bad=1'
damage oldInventory '/^  view? = cut /d' 'bad=1 & round=red & cut=SIDE & east:confirmed'
damage earlyAck '/^  d? .*notin cut /d' 'not((confirmed /\ cut) <: copies)'
damage staleCut '/^  cut = rows /d' 'phase=complete & rows/=cut'
damage oneWay 's/^  confirmed = SIDE /  \\# confirmed = 1 /' 'phase=complete & card(confirmed)=1'
witness oneWay Acknowledge Finish
damage ignoreConflict '/^  evidence = clear /d' 'phase=complete & evidence=conflict'

# The fifth check_model argument disables deadlock detection. Pass the
# unsafe goal through PROB_EXTRA instead so both checks run together.
PROB_EXTRA=(-goal "$unsafe")
check_model 4 "$LOG_DIR/mesh.tex" safety-and-deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' safety-and-deadlock.log || fail coverage safety-and-deadlock.log

# Freeze can follow a write or conflict. Removing each way out must now
# strand a repair, even though the environment can always act before Freeze.
deadlock() {
  local name=without$1
  sed "/schema}{$1}/,/end{schema}/d" mesh.tex > "$name.tex"
  fuzz -t "$name.tex" > "$name.types"
  "$PROBCLI" "$name.tex" -model_check -p MAXINT 4 > "$name.log" 2>&1 || fail "$name ProB" "$name.log"
  if ! grep -q '^! deadlock' "$name.log" || [[ $(prob_error_count "$name.log") != 1 ]]; then
    fail "expected deadlock without $1" "$name.log"
  fi
  witness "$name" "$2" Freeze
  echo "PASS: deadlock without $1"
}
deadlock Finish Connect
deadlock Repeat Append
deadlock Restore DetectConflict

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

trace interruptedWrite <<'TRACE'
'Connect'
'Append'(east)
'Freeze'
'Repeat'
'Commit'(east,blue,blue)
'Acknowledge'(east,blue,blue,[east])
'Acknowledge'(west,blue,blue,[east])
'Finish'
TRACE
trace interruptedConflict <<'TRACE'
'Connect'
'DetectConflict'
'Freeze'
'Restore'
'Connect'
'Acknowledge'(east,red,red,[])
'Acknowledge'(west,red,red,[])
'Finish'
TRACE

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
'Acknowledge'(east,red,red,[east,west])
'Commit'(west,red,red)
'Acknowledge'(west,red,red,[east,west])
'Finish'
TRACE

trace recovery <<'TRACE'
'Append'(east)
'Connect'
'Commit'(east,blue,red)
'ToggleDisplay'
'Acknowledge'(east,blue,red,[east])
'Split'
'Connect'
'Acknowledge'(east,red,red,[east])
'Append'(west)
'Repeat'
'Commit'(west,red,blue)
'Acknowledge'(west,red,blue,[east,west])
'Acknowledge'(east,red,blue,[east,west])
'Finish'
'ToggleDisplay'
'Remove'
'Reintroduce'
'Connect'
'Acknowledge'(east,blue,red,[east,west])
'Acknowledge'(west,blue,red,[east,west])
'DetectConflict'
'Split'
'Restore'
'Connect'
'Acknowledge'(east,red,red,[east,west])
'Acknowledge'(west,red,red,[east,west])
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
'Acknowledge'(east,blue,red,[])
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
'Acknowledge'(east,blue,red,[])
'Split'
'Connect'
'Acknowledge'(east,blue,red,[])
TRACE
# Supply the current inventory so only the round tag is wrong.
refuse repeated Acknowledge oldRound <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red,[])
'Append'(west)
'Repeat'
'Acknowledge'(east,blue,red,[west])
TRACE
# Replay the original confirmation when the round returns to red. Change only
# its inventory in the positive control, then complete the comparison.
refuse wrapped Acknowledge oldInventory <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red,[])
'Append'(east)
'Repeat'
'Append'(west)
'Repeat'
'Commit'(east,blue,red)
'Acknowledge'(east,blue,red,[])
TRACE
{
  sed '$d' wrapped.steps
  cat <<'TRACE'
'Acknowledge'(east,blue,red,[east,west])
'Commit'(west,blue,red)
'Acknowledge'(west,blue,red,[east,west])
'Finish'
TRACE
} | trace wrappedFresh
refuse intervening Finish staleCut <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red,[])
'Acknowledge'(west,blue,red,[])
'Append'(east)
'Finish'
TRACE
refuse disputed Finish ignoreConflict <<'TRACE'
'Connect'
'Acknowledge'(east,blue,red,[])
'Acknowledge'(west,blue,red,[])
'DetectConflict'
'Finish'
TRACE
