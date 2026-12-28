#!/usr/bin/env bash
# Verify terminal tunnel safety, deadlock freedom, recovery and fidelity controls.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PROBCLI="${PROBCLI:-$(command -v probcli || echo "$HOME/Applications/ProB/probcli")}"
command -v "$PROBCLI" >/dev/null || {
  echo "ERROR: probcli not found; set PROBCLI or add it to PATH." >&2
  exit 1
}
FUZZ="${FUZZ:-fuzz}"
command -v "$FUZZ" >/dev/null
mkdir -p "$ROOT/.tmp"
LOG_DIR="$(mktemp -d "$ROOT/.tmp/terminal-tunnel-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"

M=terminal_tunnel_lifecycle
I1='dom(spare) /\ dom(conn) /= {}'
I2='#h.(h:dom(leg) & owner(leg(h))/=h) or #h.(h:dom(spare) & owner(spare(h))/=h) or #h.(h:dom(conn) & owner(conn(h))/=h)'
I3='#h.(h:daemon & h:dom(leg) & leg(h) /: spoken)'
I4='dom(leg) /= dom(phase |> {waiting,piping}) or daemon /= dom(phase |> {piping})'
BOTH='phase={(h1,piping),(h2,piping)}'
RECOVERS="AG (EF {$BOTH})"

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

check_model() {
  local model="$1" label="$2" expected="$3" goal="${4:-}"
  local log="$LOG_DIR/$model-$label.log"
  local args=("docs/specs/$model.tex" -model_check -p MAX_INITIALISATIONS 100)
  if [[ -n "$goal" ]]; then
    args+=(-nodead -goal "$goal")
  fi
  "$PROBCLI" "${args[@]}" >"$log" 2>&1 || fail "$model $label: ProB failed" "$log"
  if [[ "$expected" == found ]]; then
    if ! { grep -q '^Found GOAL in state id ' "$log" &&
      grep -q '^! Total Errors: 1, Warnings:0$' "$log"; }; then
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

check_recovery() {
  local model="$1" expected="$2"
  local log="$LOG_DIR/$model-recovery.log"
  "$PROBCLI" "docs/specs/$model.tex" -ctlformula "$RECOVERS" >"$log" 2>&1 || true
  if [[ "$expected" == holds ]]; then
    grep -q '^CTL Formula TRUE' "$log" || fail "$model: expected recovery to hold" "$log"
  else
    grep -q 'Formula FALSE' "$log" || fail "$model: expected a counterexample" "$log"
  fi
  echo "PASS: $model recovery $expected"
}

for suffix in "" _keep_stream_buggy _any_hub_buggy _eager_daemon_buggy \
  _daemon_leg_left_buggy _deaf_idle_buggy; do
  log="$LOG_DIR/$M$suffix-fuzz.log"
  "$FUZZ" -t "docs/specs/$M$suffix.tex" >"$log" 2>&1 || fail "$M$suffix: fuzz failed" "$log"
  echo "PASS: $M$suffix fuzz"
done

for id in I1 I2 I3 I4; do
  check_model "$M" "$id" 'not found' "${!id}"
done
check_model "$M" deadlock 'not found'
check_model "$M" both-pipe-reach found "$BOTH"
check_model "$M" both-pipe-settled-reach found "$BOTH & churn=settled"
check_recovery "$M" holds
check_model "${M}_keep_stream_buggy" I1 found "$I1"
check_model "${M}_any_hub_buggy" I2 found "$I2"
check_model "${M}_eager_daemon_buggy" I3 found "$I3"
check_model "${M}_daemon_leg_left_buggy" I4 found "$I4"
check_recovery "${M}_deaf_idle_buggy" violated
echo "PASS: all terminal tunnel checks"
