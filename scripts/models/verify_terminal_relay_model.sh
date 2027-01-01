#!/usr/bin/env bash
# Verify the terminal relay lifecycle and the orphan-leg fidelity mutant.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
FUZZ="${FUZZ:-fuzz}"
PROBCLI="${PROBCLI:-$HOME/Applications/ProB/probcli}"
for binary in "$FUZZ" "$PROBCLI"; do
  if ! command -v "$binary" >/dev/null 2>&1; then
    echo "ERROR: required verification binary not found: $binary (set FUZZ or PROBCLI)" >&2
    exit 1
  fi
done
mkdir -p "$ROOT/.tmp"
LOG_DIR="$(mktemp -d "$ROOT/.tmp/terminal-relay-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"
MODEL="$ROOT/docs/specs/terminal_relay_lifecycle.tex"
MUTANT="$LOG_DIR/terminal_relay_lifecycle_orphan_leg_buggy.tex"
sed 's/^  CLOSEPEER = yes$/  CLOSEPEER = no/' "$MODEL" > "$MUTANT"

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

for model in "$MODEL" "$MUTANT"; do
  label="$(basename "$model" .tex)"
  log="$LOG_DIR/$label-fuzz.log"
  (cd "${model%/*}" && "$FUZZ" -t "./${model##*/}") > "$log" 2>&1 || fail "$label fuzz" "$log"
  echo "PASS: $label fuzz"
done

# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"
SAFETY='tasks/=clients or clients/=(pending \/ upstream) or pending /\ upstream /= {} or (listener=stopped & tasks/={})'
check_model 3 "$MODEL" relay-safety 'not found' "$SAFETY"
check_model 3 "$MODEL" relay-deadlock 'not found'
check_model 3 "$MODEL" two-paired-links found 'card(upstream)=2'
check_model 3 "$MUTANT" orphan-leg-fidelity found 'not(upstream <: tasks)'
echo 'PASS: all terminal relay model checks'
