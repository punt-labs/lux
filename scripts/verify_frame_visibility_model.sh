#!/usr/bin/env bash
# Check the frame lifecycle model: fuzz, invariants, deadlock freedom, the
# fidelity variants, and the End/OwnerEnd trace replays.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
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
LOG_DIR="$(mktemp -d "$OUTPUT_DIR/frame-visibility-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"
MODEL="$ROOT/docs/frame-visibility-lifecycle.tex"

fail() {
  echo "FAIL: $1" >&2
  cat "$2" >&2
  exit 1
}

# mutate SCHEMA OLD NEW: print the model with every line of SCHEMA equal to OLD
# replaced by NEW. Exact line match; the awk reads both strings from the
# environment so backslashes survive. A mutation that changes nothing is an
# error, so a variant cannot silently become a copy of the intact model.
mutate() {
  local schema="$1" old="$2" new="$3" out
  out="$(OLD="$old" NEW="$new" SCHEMA="$schema" awk '
    BEGIN { old = ENVIRON["OLD"]; new = ENVIRON["NEW"]; start = "\\begin{schema}{" ENVIRON["SCHEMA"] "}" }
    $0 == start { inside = 1 }
    inside && $0 == old { print new; changed++; next }
    inside && $0 == "\\end{schema}" { inside = 0 }
    { print }
    END { if (!changed) exit 3 }
  ' "$CURRENT")" || {
    echo "FAIL: mutation of $schema matched no line: $old" >&2
    exit 1
  }
  CURRENT="$LOG_DIR/.step.tex"
  printf '%s\n' "$out" > "$CURRENT"
}

# variant NAME: finish the mutation chain begun with CURRENT=$MODEL.
variant() {
  cp "$CURRENT" "$LOG_DIR/$1.tex"
}

CURRENT="$MODEL"
mutate PushNewFrame "  focus' = focus \\\\" "  focus' = \\{ f? \\} \\\\"
mutate PushNewFrame "  autoFocused' = autoFocused \\\\" "  autoFocused' = autoFocused \\cup \\{ f? \\} \\\\"
mutate PushNewScene "  vis' = vis \\\\" "  vis' = vis \\oplus \\{ f? \\mapsto vOnScreen \\} \\\\"
mutate PushNewScene "  activeTab' = activeTab \\\\" "  activeTab' = activeTab \\oplus \\{ f? \\mapsto s? \\} \\\\"
mutate PushNewScene "  focus' = focus \\\\" "  focus' = \\{ f? \\} \\\\"
mutate PushNewScene "  autoFocused' = autoFocused \\\\" "  autoFocused' = autoFocused \\cup \\{ f? \\} \\\\"
mutate PushNewScene "  tabStolen' = tabStolen \\\\" "  tabStolen' = tabStolen \\cup \\{ f? \\} \\\\"
variant push-arrival

CURRENT="$MODEL"
mutate End "  f? \\in handler \\\\" "  f? \\in frames \\\\"
variant end-no-handler

CURRENT="$MODEL"
mutate OwnerEnd "  vis' = \\{ f? \\} \\ndres vis \\\\" \
  "  vis' = (\\{ f? \\} \\ndres vis) \\oplus ((frames \\setminus \\{ f? \\}) \\cross \\{ vOnScreen \\}) \\\\"
variant end-writes-visibility

# DES-109 owned-lifetime variants: one named defect each.
CURRENT="$MODEL"
mutate Depart "  scheduled' = (scheduled \\cup \\dom (owner \\rres \\{ o? \\})) \\setminus gone? \\\\" \
  "  scheduled' = (scheduled \\cup frames) \\setminus gone? \\\\"
variant detached_removed_on_departure_buggy

CURRENT="$MODEL"
mutate Depart "  gone? = \\emptyset \\\\" "  gone? = \\dom (owner \\rres \\{ o? \\}) \\\\"
variant no_grace_buggy

CURRENT="$MODEL"
mutate Attach "  scheduled' = scheduled \\setminus \\dom (owner \\rres \\{ o? \\}) \\\\" \
  "  scheduled' = scheduled \\\\"
variant reconnect_does_not_cancel_buggy

CURRENT="$MODEL"
mutate ShowInto "  (l? = owned) \\iff (f? \\in \\dom owner) \\\\" "  f? \\in frames \\\\"
mutate ShowInto "  l? = owned \\implies owner~f? = o? \\\\" "  o? \\in OWNER \\\\"
mutate ShowInto "  owner' = owner \\\\" \
  "  owner' = (\\{ f? \\} \\ndres owner) \\cup \\{ x : \\{ f? \\mapsto o? \\} | l? = owned @ x \\} \\\\"
variant declaration_changes_buggy

CURRENT="$MODEL"
mutate End "  f? \\in \\dom owner \\implies owner~f? \\in legs \\\\" "  f? \\in frames \\\\"
variant owner_action_after_departure_buggy

CURRENT="$MODEL"
mutate AwayEnd "  owed' = owed \\cup \\{ owner~f? \\mapsto (f?, genctr~f?) \\} \\\\" "  owed' = owed \\\\"
variant owed_end_dropped_buggy

CURRENT="$MODEL"
mutate Attach "  owed' = owed \\\\" "  owed' = \\{ o? \\} \\ndres owed \\\\"
variant owed_end_cleared_on_send_buggy

CURRENT="$MODEL"
mutate OwnerGate "  o? \\in ready \\\\" "  o? \\in OWNER \\\\"
variant owned_without_leg_buggy

CURRENT="$MODEL"
mutate Ack "  (o?, (f?, g?)) \\in handled \\\\" "  (o?, (f?, g?)) \\in inbox \\\\"
variant ack_on_receipt_buggy

CURRENT="$MODEL"
mutate OnConnect "  \\{ o? \\} \\dres inbox = \\emptyset \\\\" "  o? \\in legs \\\\"
variant restore_before_end_buggy

CURRENT="$MODEL"
mutate HandleAct "  \\lnot ((o?, f?) \\in held \\land genctr~f? > g?) \\\\" "  g? \\in 1 \\upto 2 \\\\"
variant replay_ignores_generation_buggy

CURRENT="$MODEL"
mutate HandleSkip "  (o?, f?) \\in held \\\\" "  ((o?, f?) \\notin held \\lor genctr~f? > g?) \\\\"
mutate HandleSkip "  genctr~f? > g? \\\\" "  g? \\in 1 \\upto 2 \\\\"
variant restart_skips_notice_buggy

CURRENT="$MODEL"
mutate Depart "  o? \\notin gate \\\\" "  o? \\in legs \\\\"
variant owned_gate_not_atomic_buggy

CURRENT="$MODEL"
mutate AnswerOwner "  (f? \\in \\dom asked \\land asked~f? = g?) \\implies asked' = \\{ f? \\} \\ndres asked \\\\" \
  "  f? \\in \\dom asked \\implies asked' = \\{ f? \\} \\ndres asked \\\\"
mutate AnswerOwner "  \\lnot (f? \\in \\dom asked \\land asked~f? = g?) \\implies asked' = asked \\\\" \
  "  f? \\notin \\dom asked \\implies asked' = asked \\\\"
variant answer_ignores_generation_buggy

for model in "$MODEL" "$LOG_DIR"/*.tex; do
  label="$(basename "$model" .tex)"
  log="$LOG_DIR/$label-fuzz.log"
  # fuzz -t traps on a long absolute path: run it beside the model by basename.
  (cd "${model%/*}" && "$FUZZ" -t "./${model##*/}") > "$log" 2>&1 || fail "$label fuzz" "$log"
  echo "PASS: $label fuzz"
done

# shellcheck source=scripts/prob_model_check.sh
source "$ROOT/scripts/prob_model_check.sh"

# One owner identity and hash symmetry keep the owned-lifetime state space small.
PROB_EXTRA=(-card OWNER 1 -p SYMMETRY_MODE hash)
AUTOFOCUS='autoFocused /= {}'
TABSTEAL='tabStolen /= {}'
UNDOCKED='card({f|f:FRAME & f:frames & f:userDocked & vis(f)=vOnScreen})>0'
NOHANDLER='not(endPending <: handler)'
# DES-109 invariants, as the negated goal of each.
LOSTDETACHED='vLostDetached : viol'
WIPEDEARLY='vWipedEarly : viol'
NOTCANCELLED='scheduled /\ dom(owner |> legs) /= {}'
DECLCHANGED='declOwned /= dom(owner)'
OWNERGONE='endPending /\ dom(owner |> (OWNER - legs)) /= {}'
NOTICELOST='not(ended <: owed)'
UNCLEANED='{f|f:dom(owner) & owner(f)/:legs & f/:scheduled} /= {}'
ACKEARLY='vAckEarly : viol'
RESTOREFIRST='ready /\ dom(inbox) /= {}'
REPLAYENDS='vEndedLater : viol'
BLINDSKIP='vSkippedBlind : viol'
DUPASK='vDupAsk : viol'
LOSTMARK='{f|f:frames & (f,genctr(f)):inflight & (f/:dom(asked) or asked(f)/=genctr(f))} /= {}'
ANYOWNED="($LOSTDETACHED) or ($WIPEDEARLY) or ($NOTCANCELLED) or ($DECLCHANGED) or ($OWNERGONE) or ($NOTICELOST) or ($UNCLEANED) or ($ACKEARLY) or ($RESTOREFIRST) or ($REPLAYENDS) or ($BLINDSKIP) or ($DUPASK) or ($LOSTMARK)"
check_model 3 "$MODEL" content-never-focuses 'not found' "$AUTOFOCUS"
check_model 3 "$MODEL" content-never-steals-tab 'not found' "$TABSTEAL"
check_model 3 "$MODEL" content-never-undocks 'not found' "$UNDOCKED"
check_model 3 "$MODEL" end-needs-handler 'not found' "$NOHANDLER"
check_model 3 "$MODEL" lifecycle-deadlock 'not found'
check_model 3 "$MODEL" owned-lifetime-invariants 'not found' "$ANYOWNED"

# ALL OPERATIONS COVERED on the intact model rules out a vacuous pass: every
# invariant above held while every operation was exercised.
for label in content-never-focuses content-never-steals-tab content-never-undocks \
  end-needs-handler lifecycle-deadlock owned-lifetime-invariants; do
  grep -Fq 'ALL OPERATIONS COVERED' "$LOG_DIR/$label.log" ||
    fail "$label did not cover every operation" "$LOG_DIR/$label.log"
done
echo "PASS: every operation covered on the intact model"
check_model 3 "$LOG_DIR/push-arrival.tex" push-arrival-focus-fidelity found "$AUTOFOCUS"
check_model 3 "$LOG_DIR/push-arrival.tex" push-arrival-tab-fidelity found "$TABSTEAL"
check_model 3 "$LOG_DIR/push-arrival.tex" push-arrival-undock-fidelity found "$UNDOCKED"
check_model 3 "$LOG_DIR/end-no-handler.tex" end-no-handler-fidelity found "$NOHANDLER"
check_model 3 "$LOG_DIR/end-writes-visibility.tex" end-writes-visibility-fidelity found "$UNDOCKED"
check_model 3 "$LOG_DIR/detached_removed_on_departure_buggy.tex" detached_removed_on_departure_buggy-fidelity found "$LOSTDETACHED"
check_model 3 "$LOG_DIR/no_grace_buggy.tex" no_grace_buggy-fidelity found "$WIPEDEARLY"
check_model 3 "$LOG_DIR/reconnect_does_not_cancel_buggy.tex" reconnect_does_not_cancel_buggy-fidelity found "$NOTCANCELLED"
check_model 3 "$LOG_DIR/declaration_changes_buggy.tex" declaration_changes_buggy-fidelity found "$DECLCHANGED"
check_model 3 "$LOG_DIR/owner_action_after_departure_buggy.tex" owner_action_after_departure_buggy-fidelity found "$OWNERGONE"
check_model 3 "$LOG_DIR/owed_end_dropped_buggy.tex" owed_end_dropped_buggy-fidelity found "$NOTICELOST"
check_model 3 "$LOG_DIR/owed_end_cleared_on_send_buggy.tex" owed_end_cleared_on_send_buggy-fidelity found "$NOTICELOST"
check_model 3 "$LOG_DIR/owned_without_leg_buggy.tex" owned_without_leg_buggy-fidelity found "$UNCLEANED"
check_model 3 "$LOG_DIR/ack_on_receipt_buggy.tex" ack_on_receipt_buggy-fidelity found "$ACKEARLY"
check_model 3 "$LOG_DIR/restore_before_end_buggy.tex" restore_before_end_buggy-fidelity found "$RESTOREFIRST"
check_model 3 "$LOG_DIR/replay_ignores_generation_buggy.tex" replay_ignores_generation_buggy-fidelity found "$REPLAYENDS"
check_model 3 "$LOG_DIR/restart_skips_notice_buggy.tex" restart_skips_notice_buggy-fidelity found "$BLINDSKIP"
check_model 3 "$LOG_DIR/owned_gate_not_atomic_buggy.tex" owned_gate_not_atomic_buggy-fidelity found "$UNCLEANED"
check_model 3 "$LOG_DIR/answer_ignores_generation_buggy.tex" answer_ignores_generation_buggy-dup-fidelity found "$DUPASK"
check_model 3 "$LOG_DIR/answer_ignores_generation_buggy.tex" answer_ignores_generation_buggy-mark-fidelity found "$LOSTMARK"

# replay NAME EXPECTED STEP...: run the steps as a probcli trace. probcli exits 0
# for a failed replay, so the verdict is read from its output.
replay() {
  local name="$1" expected="$2"
  shift 2
  local dir="$LOG_DIR/replay-$name"
  mkdir -p "$dir"
  cp "$MODEL" "$dir/m.tex"
  {
    echo "machine('m')."
    echo "'\$initialise_machine'."
    local step
    for step in "$@"; do echo "$step"; done
  } > "$dir/m.trace"
  (cd "$dir" && "$PROBCLI" m.tex -t -p DEFAULT_SETSIZE 2) > "$dir/replay.log" 2>&1 || fail "replay $name ProB" "$dir/replay.log"
  if [[ "$expected" == replays ]]; then
    grep -q 'Trace checking successful' "$dir/replay.log" || fail "replay $name should replay" "$dir/replay.log"
  else
    grep -q "trace_checking_fails" "$dir/replay.log" || fail "replay $name should fail" "$dir/replay.log"
    grep -q "OPERATION:$expected," "$dir/replay.log" || fail "replay $name should fail at $expected" "$dir/replay.log"
  fi
  echo "PASS: replay $name $expected"
}

NEW="'PushNewFrame'(fd(1,'FRAME'),fd(1,'SCENE'))."
HANDLER="'RegisterEndHandler'(fd(1,'FRAME'))."
END="'End'(fd(1,'FRAME'))."
OWNER="'OwnerEnd'(fd(1,'FRAME'))."
replay end-then-owner-ends replays "$NEW" "$HANDLER" "$END" "$OWNER"
replay end-without-handler End "$NEW" "$END"
replay owner-end-without-request OwnerEnd "$NEW" "$HANDLER" "$OWNER"
echo 'PASS: all frame visibility model checks'
