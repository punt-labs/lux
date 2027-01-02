#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
PROBCLI=${PROBCLI:-$HOME/Applications/ProB/probcli}
PROB_EXTRA=(-bf -p MAX_OPERATIONS 100)
fail() { echo "FAIL: $1" >&2; cat "$2" >&2; exit 1; }
# shellcheck source=scripts/models/prob_model_check.sh
source "$root/scripts/models/prob_model_check.sh"
mkdir -p "$root/.tmp"
LOG_DIR=$(mktemp -d "$root/.tmp/hub-connections.XXXXXX")
echo "Verification logs: $LOG_DIR"
cp "$root/docs/specs/hub_connections.tex" "$LOG_DIR/model.tex"
cd "$LOG_DIR"

sed '/claim?=h?/s/auth?=verified /auth? \\in AUTH /' model.tex > unauthenticated.tex
sed 's/claim?=h?/claim? \\in HUB/' model.tex > spoof.tex
sed '/^h? .*issued /d' model.tex > unidentified.tex
sed '/^h? .*issued /s/in live/in issued/' model.tex > late.tex
sed 's/rows \\oplus //' model.tex > hostname.tex
# Keeping row zero when firstHub appears switches the selection to firstHub.
sed "/{Identify}/,/{Snapshot}/s/selected'=selected /selected'=\\\\dom (\\\\{firstHub\\\\} \\\\cross selected) /" model.tex > index.tex
sed "/{Disconnect}/,/{Restart}/s/rows'=.*$/rows'=rows \\\\\\\\/" model.tex > retained.tex
sed "/{Disconnect}/,/{Restart}/s/inventory'=.*$/inventory'=\\\\emptyset \\\\\\\\/" model.tex > wipe.tex
sed '/{Disconnect}/,/{Restart}/s/in live/in issued/' model.tex > lateclose.tex

for model in model unauthenticated spoof unidentified late hostname index retained wipe lateclose; do
  fuzz -t "./$model.tex" > "$model-fuzz.log" 2>&1 || fail "$model" "$model-fuzz.log"
done
check_model 3 "$LOG_DIR/model.tex" deadlock 'not found'
grep -q 'ALL OPERATIONS COVERED' deadlock.log || fail 'coverage' deadlock.log
unsafe='rows/=live or inventory/=expected or not(inventory <: live) or selected/=wanted or not(selected <: dom(rows)) or card(selected)>1'
check_model 3 "$LOG_DIR/model.tex" safety 'not found' "$unsafe"
check_model 3 "$LOG_DIR/model.tex" coexist found 'ran(inventory)={replacement,peer} & selected={secondHub}'
check_model 3 "$LOG_DIR/model.tex" survivor found 'ran(issued)={original,replacement,peer} & ran(rows)={peer} & ran(inventory)={peer} & selected={secondHub}'
check_model 3 "$LOG_DIR/unauthenticated.tex" unauthenticated found 'inventory/=expected'
check_model 3 "$LOG_DIR/unidentified.tex" unidentified found 'issued={} & inventory/={}'
check_model 3 "$LOG_DIR/spoof.tex" spoof found 'card(live)=2 & not(inventory <: live)'
check_model 3 "$LOG_DIR/late.tex" late found 'replacement:ran(expected) & original:ran(inventory)'
check_model 3 "$LOG_DIR/hostname.tex" hostname found 'card(live)=2 & card(rows)=1'
check_model 3 "$LOG_DIR/index.tex" index found 'wanted={secondHub} & selected={firstHub} & ran(rows)={original,peer}'
check_model 3 "$LOG_DIR/retained.tex" retained found 'live={} & rows/={}'
check_model 3 "$LOG_DIR/wipe.tex" wipe found 'peer:ran(expected) & inventory={}'
check_model 3 "$LOG_DIR/lateclose.tex" lateclose found 'replacement:ran(live) & replacement/:ran(rows)'
