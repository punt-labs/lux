#!/usr/bin/env bash
# Verify the terminal input hold model and its five fidelity mutants.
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
LOG_DIR="$(mktemp -d "$ROOT/.tmp/terminal-input-hold-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

MODEL="$ROOT/docs/specs/terminal_input_hold.tex"
NO_HOLD="$ROOT/docs/specs/terminal_input_hold_no_hold_buggy.tex"
RESEND_DROPS="$ROOT/docs/specs/terminal_input_hold_resend_drops_buggy.tex"
FORGETS="$ROOT/docs/specs/terminal_input_hold_forget_restart_buggy.tex"
RESUME_ALL="$ROOT/docs/specs/terminal_input_hold_resume_all_buggy.tex"
HUB_REJUDGE="$ROOT/docs/specs/terminal_input_hold_hub_rejudge_buggy.tex"

for model in "$MODEL" "$NO_HOLD" "$RESEND_DROPS" "$FORGETS" "$RESUME_ALL" \
  "$HUB_REJUDGE"; do
  label="$(basename "$model" .tex)"
  log="$LOG_DIR/$label-fuzz.log"
  (cd "${model%/*}" && "$FUZZ" -t "./${model##*/}") >"$log" 2>&1 || fail "$label fuzz" "$log"
  echo "PASS: $label fuzz"
done

# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"
check_model 3 "$NO_HOLD" no-hold-fidelity found 'leaked=ztrue'
check_model 3 "$RESEND_DROPS" resend-drops-fidelity found 'leaked=ztrue'
check_model 3 "$FORGETS" forget-restart-fidelity found 'leaked=ztrue'
check_model 3 "$RESUME_ALL" resume-all-fidelity found 'leaked=ztrue'
check_model 3 "$HUB_REJUDGE" hub-rejudge-fidelity found 'leaked=ztrue'
check_model 3 "$MODEL" input-hold-safety 'not found' 'leaked=ztrue'
check_model 3 "$MODEL" input-hold-deadlock 'not found'
# Every terminal's pause can always be lifted.
log="$LOG_DIR/input-resumes.log"
(cd "${MODEL%/*}" && "$PROBCLI" "./${MODEL##*/}" -p DEFAULT_SETSIZE 2 \
  -ctlformula 'AG(EF({held = {}}))') >"$log" 2>&1 || true
grep -q '^CTL Formula TRUE' "$log" || fail 'a held Display cannot resume' "$log"
echo 'PASS: input-resumes CTL holds'
echo 'PASS: all terminal input hold model checks'
