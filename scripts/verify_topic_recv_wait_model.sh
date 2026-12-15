#!/usr/bin/env bash
# Verify the topic_recv wait model (docs/topic_recv_wait.tex): every invariant
# and deadlock freedom at set sizes 2 and 3, reachability of each operation, and
# the four fidelity variants, each of which must violate an invariant.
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
mkdir -p "$ROOT/.tmp"
LOG_DIR="$(mktemp -d "$ROOT/.tmp/topic-recv-wait-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"

MODEL=docs/topic_recv_wait.tex
VARIANTS=(
  docs/topic_recv_wait_orphan_buggy.tex
  docs/topic_recv_wait_cancel_drops_buggy.tex
  docs/topic_recv_wait_close_strands_buggy.tex
  docs/topic_recv_wait_taken_cancel_buggy.tex
)

for spec in "$MODEL" "${VARIANTS[@]}"; do
  "$FUZZ" -t "$spec" >"$LOG_DIR/fuzz-$(basename "$spec").log" 2>&1
  echo "fuzz clean: $spec"
done

# The invariants as B predicates over the spec's variables, the same text as the
# Safe schema. An invariant holds when its negation is unreachable.
LIVE='ran({w|w:WAIT & ws(w)=wholding} <| held)'
TAKEN='ran({w|w:WAIT & ws(w)=wtaken} <| taken)'
I1="(ran(queued)/\\ran(held)={} & ran(queued)/\\ran(taken)={} & ran(held)/\\ran(taken)={} & ran(taken)/\\consumed={} & ran(taken)/\\discarded={} & ran(queued)/\\consumed={} & ran(queued)/\\discarded={} & ran(held)/\\consumed={} & ran(held)/\\discarded={} & consumed/\\discarded={} & published = ran(queued) \\/ $LIVE \\/ $TAKEN \\/ consumed \\/ discarded)"
I2='(dom(held)={w|w:WAIT & ws(w)=wholding} & dom(taken)={w|w:WAIT & ws(w)=wtaken})'
I3='(ran(waiters)={w|w:WAIT & ws(w)=wparked} & size(waiters)=card(ran(waiters)))'
I4='(queued/=<> => waiters=<>)'
I5='(closed=ztrue => (waiters=<> & queued=<>))'

# violated NAME PRED SPEC: true when a state falsifying PRED is reachable in SPEC.
violated() {
  local name="$1" pred="$2" spec="$3" log
  log="$LOG_DIR/goal-$(basename "$spec" .tex)-$name.log"
  "$PROBCLI" "$spec" -model_check -nodead -p DEFAULT_SETSIZE "${SETSIZE:-2}" \
    -goal "not($pred)" >"$log" 2>&1 || true
  grep -q "Found GOAL" "$log"
}

# Deadlock freedom: the state space has no state without an enabled operation.
for size in 2 3; do
  log="$LOG_DIR/deadlock-$size.log"
  "$PROBCLI" "$MODEL" -model_check -p DEFAULT_SETSIZE "$size" >"$log" 2>&1
  grep -q "No counter example found. ALL states visited." "$log"
  echo "no deadlock at setsize $size: $(grep 'States analysed' "$log")"
done

# Each invariant holds at both set sizes.
for size in 2 3; do
  for inv in I1 I2 I3 I4 I5; do
    pred="${!inv}"
    if SETSIZE=$size violated "$inv" "$pred" "$MODEL"; then
      echo "FAIL: $inv violated at setsize $size" >&2
      exit 1
    fi
    echo "$inv holds at setsize $size"
  done
done

# Non-vacuity: each situation the invariants guard is reachable.
reach() {
  local name="$1" goal="$2" log="$LOG_DIR/reach-$1.log"
  "$PROBCLI" "$MODEL" -model_check -nodead -p DEFAULT_SETSIZE 2 \
    -goal "$goal" >"$log" 2>&1 || true
  grep -q "Found GOAL" "$log" || {
    echo "FAIL: goal not reachable: $name" >&2
    exit 1
  }
  echo "reachable: $name"
}
reach parked 'waiters /= <>'
reach holding '#w.(w:WAIT & ws(w) = wholding)'
reach queued 'queued /= <>'
reach requeued-after-cancel '#w.(w:WAIT & ws(w) = wcancelled & queued /= <>)'
reach handed-off-after-cancel '#(a,b).(a:WAIT & b:WAIT & a/=b & ws(a) = wcancelled & ws(b) = wholding)'
reach taken '#w.(w:WAIT & ws(w) = wtaken)'
reach ended '#w.(w:WAIT & ws(w) = wended)'
reach timedout '#w.(w:WAIT & ws(w) = wtimedout)'
reach discarded-after-close 'discarded /= {} & closed = ztrue'

# Fidelity: each variant breaks the named invariant, which the model keeps.
fidelity() {
  local spec="$1" name="$2" pred="$3"
  violated "$name" "$pred" "$spec" || {
    echo "FAIL: $spec does not violate $name" >&2
    exit 1
  }
  echo "fidelity reproduced: $spec violates $name"
}
fidelity docs/topic_recv_wait_orphan_buggy.tex I1 "$I1"
fidelity docs/topic_recv_wait_cancel_drops_buggy.tex I1 "$I1"
fidelity docs/topic_recv_wait_close_strands_buggy.tex I5 "$I5"
fidelity docs/topic_recv_wait_taken_cancel_buggy.tex I1 "$I1"
echo "topic_recv wait model: OK"
