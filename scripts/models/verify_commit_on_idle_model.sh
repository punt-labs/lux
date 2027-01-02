#!/usr/bin/env bash
# Fidelity harness for docs/specs/commit_on_idle_reconciliation.tex: the corrected
# model passes every check, and each buggy variant violates its own invariant.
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
OUTPUT_DIR="${MODEL_OUTPUT_DIR:-$ROOT/.tmp}"
mkdir -p "$OUTPUT_DIR"
LOG_DIR="$(mktemp -d "$OUTPUT_DIR/commit-on-idle-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"
MODEL="$ROOT/docs/specs/commit_on_idle_reconciliation.tex"
VARIANTS="$ROOT/docs/specs/commit_on_idle_variants"

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"

# check_ctl <model> <label> <true|false> <formula> <setsize>
check_ctl() {
  local model="$1" label="$2" expected="$3" formula="$4" size="$5"
  local log="$LOG_DIR/$label.log"
  # ProB writes the Fuzz AST beside its input, so run on a staged copy.
  if [[ $model != "$LOG_DIR/"* ]]; then
    local staged="$LOG_DIR/${model##*/}"
    cp -- "$model" "$staged"
    model=$staged
  fi
  (cd "${model%/*}" && "$PROBCLI" "./${model##*/}" -model_check -nodead \
    -ctlformula "$formula" -p DEFAULT_SETSIZE "$size") > "$log" 2>&1 || fail "$label ProB" "$log"
  if [[ "$expected" == true ]]; then
    grep -Eq '(CTL )?Formula TRUE' "$log" || fail "$label expected formula true" "$log"
  else
    grep -Eq '^(CTL )?Formula FALSE' "$log" || fail "$label expected formula false" "$log"
  fi
  echo "PASS: $label formula $expected"
}

# Build every variant from its patch against the corrected model.
for patch_file in "$VARIANTS"/*.patch; do
  name="$(basename "$patch_file" .patch)"
  patch -s -o "$LOG_DIR/$name.tex" "$MODEL" < "$patch_file" || fail "$name patch" "$patch_file"
done

for model in "$MODEL" "$LOG_DIR"/*.tex; do
  label="$(basename "$model" .tex)"
  log="$LOG_DIR/$label-fuzz.log"
  # fuzz -t traps on a long absolute path: run it beside the model by basename.
  (cd "${model%/*}" && "$FUZZ" -t "./${model##*/}") > "$log" 2>&1 || fail "$label fuzz" "$log"
  echo "PASS: $label fuzz"
done

LOST='lost=ztrue'
DEFER='editing=ztrue & edited=zfalse'
CLOBBER='clobbered=ztrue'
REFIRE='live=zfalse & fires>1'
DROPPED='dropped=ztrue'
EARLY='early=ztrue'
SUFFIX='card(hq)>card(q) or #i.(i:1..card(hq) & hq(i)/=q(card(q)-card(hq)+i))'
STUCK='hq=[] & q/=[] & hub=exp & hub/=last(q) & editing=zfalse'
DRAIN='AG(({q/=[] & hq=[] & hub=exp & editing=zfalse}) => (EX[Idle]{idle>0} or EX[Drain]{q=[]}))'
CLOSED='AG(({q=[] & hub/=disp & focused=zfalse & editing=zfalse}) => EX[IdleHonour]{disp=hub})'

# The corrected model, at the two set sizes that exhibit every interleaving.
for size in 2 3; do
  PROB_EXTRA=(-p DEFAULT_SETSIZE "$size")
  check_model 3 "$MODEL" "model-deadlock-$size" 'not found'
  check_model 3 "$MODEL" "model-lost-$size" 'not found' "$LOST"
  check_model 3 "$MODEL" "model-defer-$size" 'not found' "$DEFER"
  check_model 3 "$MODEL" "model-clobber-$size" 'not found' "$CLOBBER"
  check_model 3 "$MODEL" "model-refire-$size" 'not found' "$REFIRE"
  check_model 3 "$MODEL" "model-dropped-$size" 'not found' "$DROPPED"
  check_model 3 "$MODEL" "model-early-$size" 'not found' "$EARLY"
  check_model 3 "$MODEL" "model-suffix-$size" 'not found' "$SUFFIX"
  check_model 3 "$MODEL" "model-stuck-$size" found "$STUCK"
  check_ctl "$MODEL" "model-drain-$size" true "$DRAIN" "$size"
  check_ctl "$MODEL" "model-closed-$size" true "$CLOSED" "$size"
done

# Each buggy variant reproduces its defect.
PROB_EXTRA=(-p DEFAULT_SETSIZE 2)
check_model 3 "$LOG_DIR/no_debounce.tex" no-debounce-fidelity found "$EARLY"
check_model 3 "$LOG_DIR/echo_over_live_text.tex" echo-over-live-text-fidelity found "$CLOBBER"
check_model 3 "$LOG_DIR/blur_discards_edit.tex" blur-discards-edit-fidelity found "$DROPPED"
check_model 3 "$LOG_DIR/blur_ignores_same_frame_edit.tex" same-frame-edit-fidelity found "$DROPPED"
check_model 3 "$LOG_DIR/honour_raw_hub.tex" honour-raw-hub-fidelity found "$LOST"
check_model 3 "$LOG_DIR/defer_on_focus.tex" defer-on-focus-fidelity found "$DEFER"
check_model 3 "$LOG_DIR/retire_on_unmoved_hub.tex" unmoved-retire-fidelity found "$SUFFIX"
check_ctl "$LOG_DIR/no_drain.tex" no-drain-fidelity false "$DRAIN" 2
check_ctl "$LOG_DIR/idle_needs_last.tex" idle-needs-last-fidelity false "$DRAIN" 2
check_ctl "$LOG_DIR/idle_no_increment.tex" idle-no-increment-fidelity false "$DRAIN" 2
check_ctl "$LOG_DIR/idle_keeps_display.tex" idle-keeps-display-fidelity false "$CLOSED" 2
echo 'PASS: all commit-on-idle model checks'
