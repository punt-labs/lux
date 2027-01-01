#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
PROBCLI=${PROBCLI:-$HOME/Applications/ProB/probcli}
PROB_EXTRA=(-bf -p MAX_OPERATIONS 100)
fail() { echo "FAIL: $1" >&2; cat "$2" >&2; exit 1; }
# shellcheck source=scripts/models/prob_model_check.sh
source "$root/scripts/models/prob_model_check.sh"
mkdir -p "$root/.tmp"
LOG_DIR=$(mktemp -d "$root/.tmp/inbox-notices.XXXXXX")
echo "Verification logs: $LOG_DIR"
cp "$root/docs/specs/inbox_notices.tex" "$LOG_DIR/model.tex"
cd "$LOG_DIR"
sed 's/p? \\notin seen/p? \\in wire/' model.tex > duplicate.tex
sed 's/p? \\in (armed \\cross queue)/p? \\in wire/' model.tex > stale.tex
sed 's/token \\cap armed/token \\cup \\{peer\\}/' model.tex > leak.tex
sed "s/queue'=held/queue'=\\\\emptyset/" model.tex > lost.tex
for model in model duplicate stale leak lost; do
  fuzz -t "./$model.tex" > "$model-fuzz.log" 2>&1 || fail "$model" "$model-fuzz.log"
done
check_model 3 "$LOG_DIR/model.tex" deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' deadlock.log || fail 'coverage' deadlock.log
check_model 3 "$LOG_DIR/model.tex" concurrent found 'peer:live & original:dom(wire) & peer:dom(wire)'
leak='not(wire[{peer}] <: {other}) or other:wire[{original,replacement}]'
unsafe='bad/={} or not(token <: armed) or card(token)>1 or (queue /\ taken)/={}'
loss='live/={peer} & (queue \/ held \/ taken \/ fresh)/={one,two}'
check_model 3 "$LOG_DIR/model.tex" safety 'not found' "($unsafe) or ($loss) or ($leak)"
check_model 3 "$LOG_DIR/model.tex" recovery found 'replacement:dom(seen) & original:dom(wire)'
check_model 3 "$LOG_DIR/model.tex" drain found 'wire/={} & queue={} & taken/={}'
check_model 3 "$LOG_DIR/duplicate.tex" duplicate found 'bad/={}'
check_model 3 "$LOG_DIR/stale.tex" stale found 'bad/={}'
check_model 3 "$LOG_DIR/leak.tex" leak found "$leak"
check_model 3 "$LOG_DIR/lost.tex" lost found "$loss"
