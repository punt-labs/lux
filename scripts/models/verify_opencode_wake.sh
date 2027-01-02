#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
PROBCLI=${PROBCLI:-$HOME/Applications/ProB/probcli}
PROB_EXTRA=(-bf -p MAX_OPERATIONS 100)
fail() { echo "FAIL: $1" >&2; cat "$2" >&2; exit 1; }
# shellcheck source=scripts/models/prob_model_check.sh
source "$root/scripts/models/prob_model_check.sh"
mkdir -p "$root/.tmp"
LOG_DIR=$(mktemp -d "$root/.tmp/wake.XXXXXX")
echo "Verification logs: $LOG_DIR"
cp "$root/plugins/opencode/test/wake.tex" "$LOG_DIR/model.tex"
cd "$LOG_DIR"
sed 's/^mode=idle /mode \\neq ended /' model.tex > busy.tex
sed 's/who?=client/who?=peer/' model.tex > peer.tex
sed 's/ job=queue \\\\$/ job=job \\\\/' model.tex > stale.tex
sed "/mode'=blocked/s/job'=\\\\emptyset/job'=job/" model.tex > repeat.tex
for model in model busy peer stale repeat; do
  fuzz -t "./$model.tex" > "$model-fuzz.log" 2>&1 || fail "$model" "$model-fuzz.log"
done
check_model 3 "$LOG_DIR/model.tex" deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' deadlock.log || fail 'coverage' deadlock.log
unsafe='bad/={} or peer:targets or card(job)>1 or (mode: {disabled,ended} & job/={})'
check_model 3 "$LOG_DIR/model.tex" safety 'not found' "$unsafe"
check_model 3 "$LOG_DIR/model.tex" delivered found 'card(sent)=2 & client:targets'
for mutant in busy peer stale repeat; do
  check_model 3 "$LOG_DIR/$mutant.tex" "$mutant" found "$unsafe"
done
