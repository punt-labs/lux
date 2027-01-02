#!/usr/bin/env bash
# Focused ProB checks for the Room design, including deliberate defects.
set -euo pipefail
ROOT=$(git rev-parse --show-toplevel)
if [[ -z ${PROBCLI:-} ]]; then
  PROBCLI=$(command -v probcli) || PROBCLI="$HOME/Applications/ProB/probcli"
fi
mkdir -p "$ROOT/.tmp"
LOG_DIR=$(mktemp -d "$ROOT/.tmp/rooms.XXXXXX")
echo "Evidence: $LOG_DIR"
fail() { echo "FAIL: $1" >&2; cat "$2" >&2; exit 1; }
# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"

require_replay() {
  local name=$1 log=$2
  (cd "$LOG_DIR" && "$PROBCLI" "$name.tex" -t) > "$log" 2>&1 || fail "$name trace" "$log"
  if grep -Eq 'safe_read|error occurred|Total Errors: [1-9]|trace_checking_fails' "$log"; then
    fail "$name malformed trace" "$log"
  fi
  grep -q 'Trace checking successful' "$log" || fail "$name replay" "$log"
}

replay() {
  local name=$1
  cp "$ROOT/docs/specs/room_$name.tex" "$LOG_DIR/$name.tex"
  cat > "$LOG_DIR/$name.trace"
  require_replay "$name" "$LOG_DIR/$name.trace.log"
  echo "PASS: $name replay"
}

# ProB also reports trace_checking_fails for an invalid argument or wrong
# expected result. Replay the identical trace with only the intended guard
# relaxed. Keep the input domains intact, including the publication key.
control() {
  local op=$1 tag=$2 spec=$3 edit
  case "$tag" in
    foreign-frame|unplaced-reader) edit='s/f? \\in \\dom (place \\rres reader)/f? \\in FRAME/' ;;
    stale-deadline) edit='s/f? \\in aging \\land/f? \\in \\dom body \\land/' ;;
    expired-publication|wrong-frame|revoked-token) edit='s/(f? \\mapsto key?) \\in grant /key? \\in TOKEN /' ;;
    interactive-refresh) edit='s/data? \\neq interactive/data? \\in BODY/' ;;
    delayed-reply) edit='s/id? \\in pending/id? \\in ID/' ;;
    stale-write) edit='s/match? = sameRequest/match? = staleRequest/' ;;
    owner-left|panel-moved) edit='s/(child \\mapsto seat~caller?) \\in saved/child \\in \\dom saved/' ;;
    client-reassignment) edit='s/source? = human \\land maker/source? \\in SOURCE \\land maker/' ;;
    *) fail "missing control for $tag" "$LOG_DIR/refuse.trace" ;;
  esac
  sed "/^\\\\begin{schema}{$op}$/,/^\\\\end{schema}$/{$edit; }" "$spec" > "$LOG_DIR/refuse.tex"
  if cmp -s "$spec" "$LOG_DIR/refuse.tex"; then fail "missing guard for $tag" "$spec"; fi
  require_replay refuse "$LOG_DIR/$tag-control.log"
}

reject() {
  local op=$1 tag=${2:-$1} model=${3:-frames}
  local spec="$ROOT/docs/specs/room_$model.tex" log="$LOG_DIR/$tag.log" last
  cp "$spec" "$LOG_DIR/refuse.tex"
  cat > "$LOG_DIR/refuse.trace"
  # Each line after the machine header is one step, numbered from zero.
  last=$(awk 'END {print NR-2}' "$LOG_DIR/refuse.trace")
  (cd "$LOG_DIR" && "$PROBCLI" refuse.tex -t) > "$log" 2>&1 || fail "$op replay" "$log"
  if grep -q 'safe_read' "$log" || ! grep -q 'source: trace_checking_fails' "$log" ||
    ! grep -Fq "OPERATION:$op," "$log" || ! grep -Fq "<- $last: $op(" "$log" ||
    ! grep -Fxq "Starting trace check of length $((last+1))" "$log" ||
    ! grep -Eq '^! Total Errors: 1, Warnings: *0$' "$log"; then
    fail "expected a single refusal at final $op" "$log"
  fi
  control "$op" "$tag" "$spec"
  echo "PASS: refused $tag"
}

replay inspection <<'TRACE'
machine('inspection').
'$initialise_machine'.
'Place'(tests,blue).
'Seat'(blue).
'Minimize'(tests).
'Screenshot' --> [[]].
'ToggleDisplay'.
'FrameInspect'(tests) --> [results,((okinos,alice),(lux,active))].
'Place'(sales,blue).
'Refresh'.
'FrameInspect'(sales) --> [updated,((pembroke,cron),(unspecified,passive))].
TRACE

reject FrameInspect foreign-frame inspection <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Seat'(blue).
'Place'(tests,blue).
'Place'(tests,gold).
'FrameInspect'(tests) --> [results,((okinos,alice),(lux,active))].
TRACE

reject FrameInspect unplaced-reader inspection <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Place'(tests,blue).
'FrameInspect'(tests) --> [results,((okinos,alice),(lux,active))].
TRACE

reject Expire stale-deadline publications <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Submit'(report) --> [sales,alpha].
'Age'(sales).
'Refresh'(revised,sales,alpha).
'Expire'(sales).
TRACE

reject Refresh expired-publication publications <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Submit'(report) --> [sales,alpha].
'Age'(sales).
'Expire'(sales).
'Submit'(report) --> [sales,beta].
'Refresh'(revised,sales,alpha).
TRACE

replay publications <<'TRACE'
machine('publications').
'$initialise_machine'.
'Submit'(report) --> [sales,alpha].
'Refresh'(revised,sales,alpha).
'UserPlace'(sales,blue).
'Refresh'(report,sales,alpha).
'UserMinimize'(sales).
'Refresh'(revised,sales,alpha).
'UserPlace'(sales,gold).
'Age'(sales).
'Refresh'(report,sales,alpha).
'UserClose'(sales).
TRACE

reject Refresh wrong-frame publications <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Submit'(report) --> [sales,alpha].
'Submit'(report) --> [costs,beta].
'Refresh'(revised,costs,alpha).
TRACE

reject Refresh revoked-token publications <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Submit'(report) --> [sales,alpha].
'UserClose'(sales).
'Submit'(report) --> [sales,beta].
'Refresh'(revised,sales,alpha).
TRACE

reject Refresh interactive-refresh publications <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Submit'(report) --> [sales,alpha].
'Refresh'(interactive,sales,alpha).
TRACE

reject Consume delayed-reply requests <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Relocate'(blue).
'BeginRequest'(older).
'Relocate'(gold).
'Relocate'(blue).
'BeginRequest'(newer).
'Consume'(older).
TRACE

reject CreateScene stale-write access <<'TRACE'
machine('refuse').
'$initialise_machine'.
'Connect'(alice).
'Place'(alice,blue).
'BeginRequest'(alice).
'Place'(alice,gold).
'Place'(alice,blue).
'BeginRequest'(alice).
'CreateScene'(alice,staleRequest,blue).
TRACE

reject UpdateBoard owner-left <<'TRACE'
machine('refuse').
'$initialise_machine'.
'PlaceFrame'(terminal,blue,human).
'CreateChild'(terminal).
'Dock'(child,human).
'PlaceFrame'(terminal,gold,human).
'UpdateBoard'(terminal).
TRACE

reject UpdateBoard panel-moved <<'TRACE'
machine('refuse').
'$initialise_machine'.
'PlaceFrame'(filesA,blue,human).
'CreateChild'(filesA).
'Dock'(child,human).
'PlaceFrame'(child,gold,human).
'UpdateBoard'(filesA).
TRACE

reject PlaceFrame client-reassignment <<'TRACE'
machine('refuse').
'$initialise_machine'.
'PlaceFrame'(filesB,blue,human).
'CreateChild'(filesB).
'PlaceFrame'(child,gold,client).
TRACE

replay frames <<'TRACE'
machine('frames').
'$initialise_machine'.
'PlaceFrame'(terminal,blue,human).
'CreateChild'(terminal).
'Dock'(child,human).
'UpdateBoard'(terminal).
'PlaceFrame'(terminal,gold,human).
'PlaceFrame'(terminal,blue,human).
'UpdateBoard'(terminal).
'PlaceFrame'(filesA,blue,human).
'Dock'(filesA,human).
'Maintain'(filesA).
'RequestEnd'(filesA).
'PlaceFrame'(filesB,gold,human).
'LoseHub'.
'Dock'(terminal,human).
'PlaceFrame'(filesA,gold,human).
'CloseFrame'(filesB).
'RestartDisplay'.
'Restore'.
'PlaceFrame'(terminal,blue,human).
'UpdateBoard'(terminal).
'PlaceFrame'(child,gold,human).
'PlaceFrame'(terminal,gold,human).
'UpdateBoard'(terminal).
TRACE

replay access <<'TRACE'
machine('access').
'$initialise_machine'.
'Connect'(alice).
'Place'(alice,blue).
'BeginRequest'(alice).
'CreateScene'(alice,sameRequest,blue).
'Unseat'(alice).
'ClearScene'(alice,blue).
TRACE

replay rows <<'TRACE'
machine('rows').
'$initialise_machine'.
'Arrival'(alice).
'Arrival'(bob).
'Append'(alice,firstRow,original).
'Retry'(alice,firstRow,original).
'Departure'(alice).
'Append'(bob,secondRow,correction).
TRACE

replay board <<'TRACE'
machine('board').
'$initialise_machine'.
'Place'(pembroke,blue).
'Place'(okinos,blue).
'Partition'.
'Post'(pembroke,blue).
'Post'(okinos,blue).
'Place'(pembroke,gold).
'Reconnect'.
'Repair'.
'Repair'.
TRACE

fidelity() {
  local name=$1 goal=$2 mutation=$3 label=${4:-$1}
  local spec="$ROOT/docs/specs/room_$name.tex" broken="$LOG_DIR/${label}_buggy.tex"
  sed "$mutation" "$spec" > "$broken"
  if cmp -s "$spec" "$broken"; then fail "missing mutation" "$broken"; fi
  fuzz -t "$broken" > "$LOG_DIR/$label-buggy.types"
  check_model 8 "$broken" "$label-fidelity" found "$goal"
}

verify() {
  local name=$1 goal=$2 mutation=$3
  local spec="$ROOT/docs/specs/room_$name.tex"
  fuzz -t "$spec" > "$LOG_DIR/$name.types"
  fidelity "$name" "$goal" "$mutation"
  # Keep the deadlock check enabled in the same run as the safety goal.
  PROB_EXTRA=(-goal "$goal")
  check_model 8 "$spec" "$name-safety" 'not found'
  grep -q 'ALL OPERATIONS COVERED' "$LOG_DIR/$name-safety.log" ||
    fail "$name coverage" "$LOG_DIR/$name-safety.log"
  PROB_EXTRA=()
}

verify inspection 'bad=1' 's/f? \\in \\dom (place \\rres reader)/f? \\in \\dom place/'
fidelity inspection 'bad=1' '/^  pixels! = /s/ \\setminus minimized//' minimized-leak
fidelity inspection 'bad=1' '/^  sources! = /s/(place \\rres reader)/place/' foreign-list
fidelity inspection 'bad=1' "/schema}{Refresh}/,/end{schema}/s/origin' = origin /origin' = origin \\\\oplus \\\\{sales \\\\mapsto origin~tests\\\\} /" replaced-origin
verify publications 'bad=1 or interactive:ran(body) or (dom(place) \/ dock) /= dom(body) or card(ran(grant)) /= card(dom(grant))' \
  '/^  (f? .*key?) .*in grant /d'
verify requests 'bad=1' '/^  id? .*in pending /d'
# Permit a changed payload or author at an existing ID. Identical retries
# still go through Retry, so only a real overwrite can witness the defect.
verify rows 'bad=1' 's/id? \\notin \\dom rows/(id? \\mapsto (c?, text?)) \\notin rows/'
verify frames 'wrong=1 or (hub=running & seat/=saved) or (hub=offline & seat/={})' \
  "/schema}{Restore}/,/end{schema}/s/seat' = saved/seat' = seat/"
verify board 'bad=1' "s/b' = a \\\\cup b /b' = b /"
verify access 'fault/=clean or not(ticket <: seat)' \
  "/schema}{Place}/,/end{schema}/s/ticket' = .*ticket /ticket' = ticket /"
verify moves 'max({p,q}) /= max(dom(history)) or error=1 or (repaired=1 & (p/=q or leftLog/=rightLog))' \
  "s/p' = .*stamp? .*ELSE p /p' = stamp? /"
