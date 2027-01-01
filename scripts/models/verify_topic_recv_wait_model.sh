#!/usr/bin/env bash
# Verify the topic_recv wait model (docs/specs/topic_recv_wait.tex): every invariant
# and deadlock freedom at set sizes 2 and 3, reachability of each operation, and
# the five fidelity variants, each of which must violate an invariant. Each probcli
# run is classified goal-found, no-goal or invalid (scripts/models/probcli_outcome.sh);
# the intact model passes only on no-goal and a variant only on goal-found.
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
command -v "$FUZZ" >/dev/null || {
  echo "ERROR: fuzz not found: $FUZZ; set FUZZ or add fuzz to PATH." >&2
  exit 1
}
# shellcheck source=scripts/models/probcli_outcome.sh
source "$ROOT/scripts/models/probcli_outcome.sh"
# MODEL_LOG_ROOT moves the scratch directory, so a test can have it cleaned up.
LOG_ROOT="${MODEL_LOG_ROOT:-$ROOT/.tmp}"
mkdir -p "$LOG_ROOT"
LOG_DIR="$(mktemp -d "$LOG_ROOT/topic-recv-wait-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"

MODEL=docs/specs/topic_recv_wait.tex
VARIANTS=(
  docs/specs/topic_recv_wait_orphan_buggy.tex
  docs/specs/topic_recv_wait_cancel_drops_buggy.tex
  docs/specs/topic_recv_wait_close_strands_buggy.tex
  docs/specs/topic_recv_wait_taken_cancel_buggy.tex
  docs/specs/topic_recv_wait_requeue_drops_buggy.tex
)

for spec in "$MODEL" "${VARIANTS[@]}"; do
  fuzz_log="$LOG_DIR/fuzz-$(basename "$spec").log"
  "$FUZZ" -t "$spec" >"$fuzz_log" 2>&1 || {
    echo "FAIL: fuzz rejected $spec" >&2
    cat "$fuzz_log" >&2
    exit 1
  }
  echo "fuzz clean: $spec"
done

# The invariants as B predicates over the spec's variables, the same text as the
# Safe schema. An invariant holds when its negation is unreachable.
LIVE='ran({w|w:WAIT & ws(w)=wholding} <| held)'
TAKEN='ran({w|w:WAIT & ws(w)=wtaken} <| taken)'
I1="(ran(queued)/\\ran(held)={} & ran(queued)/\\ran(taken)={} & ran(held)/\\ran(taken)={} & ran(taken)/\\consumed={} & ran(taken)/\\discarded={} & ran(queued)/\\consumed={} & ran(queued)/\\discarded={} & ran(held)/\\consumed={} & ran(held)/\\discarded={} & consumed/\\discarded={} & overflowed/\\(ran(queued)\\/ran(held)\\/ran(taken)\\/consumed\\/discarded)={} & published = ran(queued) \\/ $LIVE \\/ $TAKEN \\/ consumed \\/ discarded \\/ overflowed)"
I2='(dom(held)={w|w:WAIT & ws(w)=wholding} & dom(taken)={w|w:WAIT & ws(w)=wtaken})'
I3='(ran(waiters)={w|w:WAIT & ws(w)=wparked} & size(waiters)=card(ran(waiters)))'
I4='(queued/=<> => waiters=<>)'
I5='(closed=ztrue => (waiters=<> & queued=<>))'
I6='(size(queued)<=cap)'
I7='(selfLost={})'

# run_goal LOG SPEC SETSIZE GOAL: one goal search, log kept.
run_goal() {
  local log="$1" spec="$2" size="$3" goal="$4"
  "$PROBCLI" "$spec" -model_check -nodead -p DEFAULT_SETSIZE "$size" \
    -goal "$goal" >"$log" 2>&1 || true
}

# holds NAME PRED SPEC SIZE: the negation of PRED must be unreachable, the whole
# state space visited.
holds() {
  local name="$1" pred="$2" spec="$3" size="$4" log
  log="$LOG_DIR/goal-$(basename "$spec" .tex)-$name-$size.log"
  run_goal "$log" "$spec" "$size" "not($pred)"
  prob_expect "$log" no-goal "$name at setsize $size" || exit 1
}

# Deadlock freedom: the state space has no state without an enabled operation.
for size in 2 3; do
  log="$LOG_DIR/deadlock-$size.log"
  "$PROBCLI" "$MODEL" -model_check -p DEFAULT_SETSIZE "$size" >"$log" 2>&1 || true
  prob_expect "$log" no-goal "deadlock freedom at setsize $size" || exit 1
  states="$(grep 'States analysed' "$log" || echo "(no state count in $log)")"
  echo "no deadlock at setsize $size: $states"
done

# Each invariant holds at both set sizes.
for size in 2 3; do
  for inv in I1 I2 I3 I4 I5 I6 I7; do
    holds "$inv" "${!inv}" "$MODEL" "$size"
    echo "$inv holds at setsize $size"
  done
done

# reach NAME GOAL [SPEC]: the situation is reachable.
reach() {
  local name="$1" goal="$2" spec="${3:-$MODEL}" log
  log="$LOG_DIR/reach-$(basename "$spec" .tex)-$name.log"
  run_goal "$log" "$spec" "${GOAL_SIZE:-2}" "$goal"
  prob_expect "$log" goal-found "reachability of $name" || exit 1
  echo "reachable: $name"
}
# unreachable NAME GOAL SPEC: the goal is not reachable in a mutant of the model.
unreachable() {
  local name="$1" goal="$2" spec="$3" log
  log="$LOG_DIR/unreachable-$(basename "$spec" .tex)-$name.log"
  run_goal "$log" "$spec" "${GOAL_SIZE:-2}" "$goal"
  prob_expect "$log" no-goal "unreachability of $name in $(basename "$spec")" || exit 1
  echo "unreachable in mutant: $name"
}

# Non-vacuity: each situation the invariants guard is reachable.
reach parked 'waiters /= <>'
reach holding '#w.(w:WAIT & ws(w) = wholding)'
reach queued 'queued /= <>'
reach full-queue 'size(queued) = cap'
GOAL_SIZE=3 reach overflowed 'overflowed /= {}'
reach taken '#w.(w:WAIT & ws(w) = wtaken)'
reach ended '#w.(w:WAIT & ws(w) = wended)'
reach timedout '#w.(w:WAIT & ws(w) = wtimedout)'
reach discarded-after-close 'discarded /= {} & closed = ztrue'
# The recovery paths. `fired` is set only by the cancel operations that give an
# event back, so these goals cannot be met by an unrelated later publish.
reach requeue-after-cancel 'wrequeue : fired'
reach handoff-after-cancel 'whandoff : fired'
GOAL_SIZE=3 reach requeue-evicts-newest 'wevict : fired'

# Each recovery goal fails when its operation can no longer fire. The mutants add
# an unsatisfiable conjunct to the guard of the operation under test.
mutate() {
  local out="$1"; shift
  sed "$@" "$MODEL" >"$out"
  cmp -s "$MODEL" "$out" && {
    echo "FAIL: mutation left $MODEL unchanged: $*" >&2
    exit 1
  }
  "$FUZZ" -t "$out" >"$out.fuzz.log" 2>&1 || {
    echo "FAIL: mutant does not type-check: $out" >&2
    cat "$out.fuzz.log" >&2
    exit 1
  }
}
mutate "$LOG_DIR/no_requeue.tex" \
  -e '/\\begin{schema}{CancelHoldingRequeue}/,/\\end{schema}/s/\\land closed = zfalse \\land/\\land closed = zfalse \\land closed = ztrue \\land/'
mutate "$LOG_DIR/no_requeue_full.tex" \
  -e '/\\begin{schema}{CancelHoldingRequeueFull}/,/\\end{schema}/s/\\land closed = zfalse \\land/\\land closed = zfalse \\land closed = ztrue \\land/'
mutate "$LOG_DIR/no_handoff.tex" \
  -e '/\\begin{schema}{CancelHoldingHandOff}/,/\\end{schema}/s/waiters \\neq \\langle \\rangle \\\\/waiters \\neq \\langle \\rangle \\land zfalse = ztrue \\\\/'
unreachable requeue-after-cancel 'wrequeue : fired' "$LOG_DIR/no_requeue.tex"
GOAL_SIZE=3 unreachable requeue-evicts-newest 'wevict : fired' "$LOG_DIR/no_requeue_full.tex"
unreachable handoff-after-cancel 'whandoff : fired' "$LOG_DIR/no_handoff.tex"
# A mutant that removes only the room-case requeue still reaches the full case's
# witness, so a goal on `fired` tells the two operations apart.
GOAL_SIZE=3 reach full-requeue-without-room-case 'wevict : fired' "$LOG_DIR/no_requeue.tex"

# Fidelity: each variant breaks the named invariant, which the model keeps.
fidelity() {
  local spec="$1" name="$2" pred="$3" log
  log="$LOG_DIR/fidelity-$(basename "$spec" .tex)-$name.log"
  run_goal "$log" "$spec" "${GOAL_SIZE:-2}" "not($pred)"
  prob_expect "$log" goal-found "$spec violates $name" || exit 1
  echo "fidelity reproduced: $spec violates $name"
}
fidelity docs/specs/topic_recv_wait_orphan_buggy.tex I1 "$I1"
fidelity docs/specs/topic_recv_wait_cancel_drops_buggy.tex I1 "$I1"
fidelity docs/specs/topic_recv_wait_close_strands_buggy.tex I5 "$I5"
fidelity docs/specs/topic_recv_wait_taken_cancel_buggy.tex I1 "$I1"
GOAL_SIZE=3 fidelity docs/specs/topic_recv_wait_requeue_drops_buggy.tex I7 "$I7"
echo "topic_recv wait model: OK"
