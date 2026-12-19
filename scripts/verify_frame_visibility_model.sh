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


# The two-frame run keeps invariants 1 to 18 with a bystander frame. Seven
# operations of the owner's side are given a guard no state satisfies in it,
# because with them the two-frame space is not exhausted in 28 minutes; the
# one-frame run below checks the intact model with every operation. `core`
# starts a mutation chain from the model with those operations off.
core() {
  CURRENT="$MODEL"
  mutate ShowTimeout "  o? \\in \\dom pendOwn \\\\" \
    "  o? \\in \\dom pendOwn \\land o? \\notin OWNER \\\\"
  mutate EvictOutcome "  o? \\in \\dom settledOk \\lor o? \\in \\dom settledDrop \\\\" \
    "  (o? \\in \\dom settledOk \\lor o? \\in \\dom settledDrop) \\land o? \\notin OWNER \\\\"
  mutate PushUnsent "  o? \\notin ready \\\\" \
    "  o? \\notin ready \\land o? \\notin OWNER \\\\"
  mutate ReplaySend "  o? \\in legs \\\\" \
    "  o? \\in legs \\land o? \\notin OWNER \\\\"
  mutate UpdateRefused "  o? \\in ready \\\\" \
    "  o? \\in ready \\land o? \\notin OWNER \\\\"
  mutate HandleDup "  (o?, (f?, g?)) \\in ran \\\\" \
    "  (o?, (f?, g?)) \\in ran \\land o? \\notin OWNER \\\\"
  mutate HubRestart "  frames' = \\emptyset \\\\" \
    "  frames' = \\emptyset \\land frames \\neq \\emptyset \\land frames = \\emptyset \\\\"
}

core
mutate PushNewFrame "  focus' = focus \\\\" "  focus' = \\{ f? \\} \\\\"
mutate PushNewFrame "  autoFocused' = autoFocused \\\\" "  autoFocused' = autoFocused \\cup \\{ f? \\} \\\\"
mutate PushNewScene "  vis' = vis \\\\" "  vis' = vis \\oplus \\{ f? \\mapsto vOnScreen \\} \\\\"
mutate PushNewScene "  activeTab' = activeTab \\\\" "  activeTab' = activeTab \\oplus \\{ f? \\mapsto s? \\} \\\\"
mutate PushNewScene "  focus' = focus \\\\" "  focus' = \\{ f? \\} \\\\"
mutate PushNewScene "  autoFocused' = autoFocused \\\\" "  autoFocused' = autoFocused \\cup \\{ f? \\} \\\\"
mutate PushNewScene "  tabStolen' = tabStolen \\\\" "  tabStolen' = tabStolen \\cup \\{ f? \\} \\\\"
variant push-arrival

core
mutate End "  f? \\in handler \\\\" "  f? \\in frames \\\\"
variant end-no-handler

core
mutate OwnerEnd "  vis' = \\{ f? \\} \\ndres vis \\\\" \
  "  vis' = (\\{ f? \\} \\ndres vis) \\oplus ((frames \\setminus \\{ f? \\}) \\cross \\{ vOnScreen \\}) \\\\"
variant end-writes-visibility

# DES-109 owned-lifetime variants: one named defect each.
core
mutate Depart "  scheduled' = (scheduled \\cup \\dom (owner \\rres \\{ o? \\})) \\setminus gone? \\\\" \
  "  scheduled' = (scheduled \\cup frames) \\setminus gone? \\\\"
variant detached_removed_on_departure_buggy

core
mutate Depart "  gone? = \\emptyset \\\\" "  gone? = \\dom (owner \\rres \\{ o? \\}) \\\\"
variant no_grace_buggy

core
mutate Attach "  scheduled' = scheduled \\setminus \\dom (owner \\rres \\{ o? \\}) \\\\" \
  "  scheduled' = scheduled \\\\"
variant reconnect_does_not_cancel_buggy

core
mutate ShowInto "  (l? = owned) \\iff (f? \\in \\dom owner) \\\\" "  f? \\in frames \\\\"
mutate ShowInto "  l? = owned \\implies owner~f? = o? \\\\" "  o? \\in OWNER \\\\"
mutate ShowInto "  owner' = owner \\\\" \
  "  owner' = (\\{ f? \\} \\ndres owner) \\cup \\{ x : \\{ f? \\mapsto o? \\} | l? = owned @ x \\} \\\\"
variant declaration_changes_buggy

core
mutate End "  f? \\in \\dom owner \\implies owner~f? \\in legs \\\\" "  f? \\in frames \\\\"
variant owner_action_after_departure_buggy

core
mutate AwayEnd "  owed' = owed \\cup \\{ owner~f? \\mapsto (f?, genctr~f?) \\} \\\\" "  owed' = owed \\\\"
variant owed_end_dropped_buggy

core
mutate Attach "  owed' = owed \\\\" "  owed' = \\{ o? \\} \\ndres owed \\\\"
variant owed_end_cleared_on_send_buggy

core
mutate OwnerGate "  o? \\in ready \\\\" "  o? \\in OWNER \\\\"
variant owned_without_leg_buggy

core
mutate Ack "  (o?, (f?, g?)) \\in handled \\\\" "  (o?, (f?, g?)) \\in inbox \\\\"
variant ack_on_receipt_buggy

core
mutate OnConnect "  \\{ o? \\} \\dres inbox = \\emptyset \\\\" "  o? \\in legs \\\\"
variant restore_before_end_buggy

# The library's generation check and the Hub's dropping of older notices each
# prevent a stale end alone: the check variant reaches nothing by itself, and is
# found only with the Hub's defence removed as well.
core
mutate HandleAct "  \\lnot ((o?, f?) \\in held \\land genctr~f? > g?) \\\\" \
  "  g? \\in 1 \\upto 2 \\\\"
variant replay_ignores_generation_buggy
mutate PushOwnedFrame "  owed' = owed \\setminus (OWNER \\cross (\\{ f? \\} \\cross (1 \\upto 2))) \\\\" \
  "  owed' = owed \\\\"
mutate PushOwnedFrame "  ended' = ended \\setminus (OWNER \\cross (\\{ f? \\} \\cross (1 \\upto 2))) \\\\" \
  "  ended' = ended \\\\"
variant replay_and_stale_buggy

core
mutate HandleSkip "  (o?, f?) \\in held \\\\" "  ((o?, f?) \\notin held \\lor genctr~f? > g?) \\\\"
mutate HandleSkip "  genctr~f? > g? \\\\" "  g? \\in 1 \\upto 2 \\\\"
variant restart_skips_notice_buggy

core
mutate Depart "  o? \\notin gate \\\\" "  o? \\in legs \\\\"
variant owned_gate_not_atomic_buggy

core
mutate AnswerOwner "  (f? \\in \\dom asked \\land asked~f? = g?) \\implies asked' = \\{ f? \\} \\ndres asked \\\\" \
  "  f? \\in \\dom asked \\implies asked' = \\{ f? \\} \\ndres asked \\\\"
mutate AnswerOwner "  \\lnot (f? \\in \\dom asked \\land asked~f? = g?) \\implies asked' = asked \\\\" \
  "  f? \\notin \\dom asked \\implies asked' = asked \\\\"
variant answer_ignores_generation_buggy


core
variant core_two_frames

# PL-2244 variants, one frame: each removes one rule Lux keeps for an owner-ended frame.
CURRENT="$MODEL"
mutate PushOwnedFrame "  owed' = owed \\setminus (OWNER \\cross (\\{ f? \\} \\cross (1 \\upto 2))) \\\\" \
  "  owed' = owed \\\\"
mutate PushOwnedFrame "  ended' = ended \\setminus (OWNER \\cross (\\{ f? \\} \\cross (1 \\upto 2))) \\\\" \
  "  ended' = ended \\\\"
variant stale_owed_kept_buggy

CURRENT="$MODEL"
mutate AwayEnd "  genctr' = genctr \\\\" \
  "  genctr' = genctr \\oplus \\{ f? \\mapsto 0 \\} \\\\"
variant generation_reset_buggy

CURRENT="$MODEL"
mutate Resolve "  showReq' = \\{ o? \\} \\ndres showReq \\\\" \
  "  showReq' = showReq \\\\"
variant resolve_keeps_request_buggy

CURRENT="$MODEL"
mutate Depart "  showReq' = \\{ o? \\} \\ndres showReq \\\\" \
  "  showReq' = showReq \\\\"
variant depart_keeps_request_buggy

CURRENT="$MODEL"
mutate Attach "  o? \\notin \\dom pendOwn \\implies settledOk' = \\{ o? \\} \\ndres settledOk \\\\" \
  "  o? \\notin \\dom pendOwn \\implies settledOk' = settledOk \\\\"
mutate Attach "  o? \\notin \\dom pendOwn \\implies settledDrop' = \\{ o? \\} \\ndres settledDrop \\\\" \
  "  o? \\notin \\dom pendOwn \\implies settledDrop' = settledDrop \\\\"
mutate SendShow "  o? \\notin \\dom settledOk \\\\" \
  "  o? \\in OWNER \\\\"
mutate SendShow "  o? \\notin \\dom settledDrop \\\\" \
  "  o? \\in OWNER \\\\"
variant request_id_no_nonce_buggy

CURRENT="$MODEL"
mutate ResolveUnknown "  (f? \\in frames \\land f? \\in \\dom owner \\land owner~f? = o?) \\implies held' = held \\cup \\{ o? \\mapsto f? \\} \\\\" \
  "  (f? \\in frames \\land f? \\in \\dom owner \\land owner~f? = o?) \\implies held' = held \\\\"
variant unknown_means_dropped_buggy

CURRENT="$MODEL"
mutate OnConnect "  \\dom (owner \\rres \\{ o? \\}) \\subseteq held \\limg \\{ o? \\} \\rimg \\\\" \
  "  o? \\in legs \\\\"
variant no_adopt_buggy

CURRENT="$MODEL"
mutate UpdateRefused "  (f? \\in frames \\land f? \\in \\dom owner \\land owner~f? = o?)" \
  "  code! = sceneGone \\\\"
mutate UpdateRefused "    \\iff code! = refusedShown \\\\" \
  "  o? \\in ready \\\\"
variant refusal_always_gone_buggy

CURRENT="$MODEL"
mutate OnConnect "  \\dom (owner \\rres \\{ o? \\}) \\cap unsent = \\emptyset \\\\" \
  "  o? \\in legs \\\\"
variant reconnect_waits_buggy

CURRENT="$MODEL"
mutate PushUnsent "  unsent' = unsent \\cup \\{ f? \\} \\\\" \
  "  unsent' = unsent \\\\"
variant push_not_buffered_buggy

CURRENT="$MODEL"
mutate UpdateRefused "  code! = refusedShown \\implies unsent' = unsent \\cup \\{ f? \\} \\\\" \
  "  code! = refusedShown \\implies unsent' = unsent \\\\"
variant refusal_not_buffered_buggy

CURRENT="$MODEL"
mutate ReplayApply "  f? \\in newer \\implies (unsent' = unsent \\land stale' = stale) \\\\" \
  "  f? \\in newer \\implies (unsent' = unsent \\setminus \\{ f? \\} \\land stale' = stale \\cup \\{ f? \\}) \\\\"
variant replay_overwrites_buggy

CURRENT="$MODEL"
mutate HandleAct "  (o?, (f?, g?)) \\notin ran \\\\" \
  "  g? \\in 1 \\upto 2 \\\\"
variant handler_twice_buggy

CURRENT="$MODEL"
mutate UpdateOk "  vis' = vis \\\\" \
  "  vis' = vis \\oplus \\{ f? \\mapsto vOnScreen \\} \\\\"
variant update_undocks_buggy

CURRENT="$MODEL"
mutate HubRestart "  frames' = \\emptyset \\\\" \
  "  frames' = frames \\\\"
mutate HubRestart "  content' = \\emptyset \\\\" \
  "  content' = content \\\\"
mutate HubRestart "  sceneFrame' = \\emptyset \\\\" \
  "  sceneFrame' = sceneFrame \\\\"
mutate HubRestart "  vis' = \\emptyset \\\\" \
  "  vis' = vis \\\\"
mutate HubRestart "  activeTab' = \\emptyset \\\\" \
  "  activeTab' = activeTab \\\\"
mutate HubRestart "  owner' = \\emptyset \\\\" \
  "  owner' = owner \\\\"
mutate HubRestart "  declOwned' = \\emptyset \\\\" \
  "  declOwned' = declOwned \\\\"
variant restart_revives_buggy


for model in "$MODEL" "$LOG_DIR"/*.tex; do
  label="$(basename "$model" .tex)"
  log="$LOG_DIR/$label-fuzz.log"
  # fuzz -t traps on a long absolute path: run it beside the model by basename.
  (cd "${model%/*}" && "$FUZZ" -t "./${model##*/}") > "$log" 2>&1 || fail "$label fuzz" "$log"
  echo "PASS: $label fuzz"
done

# shellcheck source=scripts/prob_model_check.sh
source "$ROOT/scripts/prob_model_check.sh"

# ProB runs: two frames for the invariants that need a bystander, one frame for
# the rules of the owner's side.
TWO_FRAMES=(-card OWNER 1 -p SYMMETRY_MODE hash)
ONE_FRAME=(-card OWNER 1 -card FRAME 1 -p SYMMETRY_MODE hash)
CORE="$LOG_DIR/core_two_frames.tex"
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
# PL-2244 invariants 19 to 25, as the negated goal of each.
STALEOWED='{o,f,g | (o,(f,g)):owed & f:frames} /= {}'
GENCOVER='{o,f,g | (o,(f,g)):owed & g>genctr(f)} /= {}'
INSTALL='not(dom(showReq) <: dom(pendOwn)) or dom(settledDrop) /\ dom(showReq) /= {} or dom(settledOk) /\ dom(showReq) /= {} or vAppliedAsDropped : viol'
UNAWARE='{f | f:dom(owner) & owner(f):ready & (owner(f),f)/:held & not(owner(f):dom(settledOk) & settledOk(owner(f))=f)} /= {}'
READYSTALE='vUnsentAtReady : viol'
STALEBUF='not(stale <: unsent)'
RANTWICE='vRanTwice : viol'
REVIVED='vRevived : viol'
ANYNEW="($STALEOWED) or ($GENCOVER) or ($INSTALL) or ($UNAWARE) or ($READYSTALE) or ($STALEBUF) or ($RANTWICE) or ($REVIVED)"

# Run one: two frames, invariants 1 to 18, on the model with the owner's side
# of Section "What Lux Owns" partly off.
PROB_EXTRA=("${TWO_FRAMES[@]}")
check_model 3 "$CORE" two-frames-content-never-focuses 'not found' "$AUTOFOCUS"
check_model 3 "$CORE" two-frames-content-never-steals-tab 'not found' "$TABSTEAL"
check_model 3 "$CORE" two-frames-content-never-undocks 'not found' "$UNDOCKED"
check_model 3 "$CORE" two-frames-end-needs-handler 'not found' "$NOHANDLER"
check_model 3 "$CORE" two-frames-deadlock 'not found'
check_model 3 "$CORE" two-frames-owned-lifetime-invariants 'not found' "$ANYOWNED"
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
check_model 3 "$LOG_DIR/replay_and_stale_buggy.tex" replay_and_stale_buggy-fidelity found "$REPLAYENDS"
check_model 3 "$LOG_DIR/restart_skips_notice_buggy.tex" restart_skips_notice_buggy-fidelity found "$BLINDSKIP"
check_model 3 "$LOG_DIR/owned_gate_not_atomic_buggy.tex" owned_gate_not_atomic_buggy-fidelity found "$UNCLEANED"
check_model 3 "$LOG_DIR/answer_ignores_generation_buggy.tex" answer_ignores_generation_buggy-dup-fidelity found "$DUPASK"
check_model 3 "$LOG_DIR/answer_ignores_generation_buggy.tex" answer_ignores_generation_buggy-mark-fidelity found "$LOSTMARK"
# The library's generation check alone reaches no stale end: the Hub's own
# dropping of older notices stands behind it.
check_model 3 "$LOG_DIR/replay_ignores_generation_buggy.tex" replay_ignores_generation_buggy-masked 'not found' "$REPLAYENDS"

# Run two: one frame, the intact model with every operation. Invariants 1 to 18
# again (a frame the Hub shows and ends is the case the new operations touch),
# and invariants 19 to 25.
PROB_EXTRA=("${ONE_FRAME[@]}")
check_model 3 "$MODEL" one-frame-content-never-focuses 'not found' "$AUTOFOCUS"
check_model 3 "$MODEL" one-frame-content-never-steals-tab 'not found' "$TABSTEAL"
check_model 3 "$MODEL" one-frame-content-never-undocks 'not found' "$UNDOCKED"
check_model 3 "$MODEL" one-frame-end-needs-handler 'not found' "$NOHANDLER"
check_model 3 "$MODEL" one-frame-deadlock 'not found'
check_model 3 "$MODEL" one-frame-owned-lifetime-invariants 'not found' "$ANYOWNED"
check_model 3 "$MODEL" one-frame-stale-ends 'not found' "$STALEOWED"
check_model 3 "$MODEL" one-frame-generations 'not found' "$GENCOVER"
check_model 3 "$MODEL" one-frame-install-outcomes 'not found' "$INSTALL"
check_model 3 "$MODEL" one-frame-owners-know-frames 'not found' "$UNAWARE"
check_model 3 "$MODEL" one-frame-reconnect-ready 'not found' "$READYSTALE"
check_model 3 "$MODEL" one-frame-buffer-holds-latest 'not found' "$STALEBUF"
check_model 3 "$MODEL" one-frame-handled-once 'not found' "$RANTWICE"
check_model 3 "$MODEL" one-frame-restart-revives-nothing 'not found' "$REVIVED"

# ALL OPERATIONS COVERED on the intact model rules out a vacuous pass: every
# invariant above held while every operation was exercised.
for label in one-frame-content-never-focuses one-frame-content-never-steals-tab \
  one-frame-content-never-undocks one-frame-end-needs-handler one-frame-deadlock \
  one-frame-owned-lifetime-invariants one-frame-stale-ends one-frame-generations \
  one-frame-install-outcomes one-frame-owners-know-frames one-frame-reconnect-ready \
  one-frame-buffer-holds-latest one-frame-handled-once one-frame-restart-revives-nothing; do
  grep -Fq 'ALL OPERATIONS COVERED' "$LOG_DIR/$label.log" ||
    fail "$label did not cover every operation" "$LOG_DIR/$label.log"
done
echo "PASS: every operation covered on the intact model"

check_model 3 "$LOG_DIR/stale_owed_kept_buggy.tex" stale_owed_kept_buggy-fidelity found "$STALEOWED"
check_model 3 "$LOG_DIR/generation_reset_buggy.tex" generation_reset_buggy-fidelity found "$GENCOVER"
check_model 3 "$LOG_DIR/resolve_keeps_request_buggy.tex" resolve_keeps_request_buggy-fidelity found "$INSTALL"
check_model 3 "$LOG_DIR/depart_keeps_request_buggy.tex" depart_keeps_request_buggy-fidelity found "$INSTALL"
check_model 3 "$LOG_DIR/request_id_no_nonce_buggy.tex" request_id_no_nonce_buggy-fidelity found "$INSTALL"
check_model 3 "$LOG_DIR/unknown_means_dropped_buggy.tex" unknown_means_dropped_buggy-fidelity found "$INSTALL"
check_model 3 "$LOG_DIR/no_adopt_buggy.tex" no_adopt_buggy-fidelity found "$UNAWARE"
check_model 3 "$LOG_DIR/refusal_always_gone_buggy.tex" refusal_always_gone_buggy-fidelity found "$UNAWARE"
check_model 3 "$LOG_DIR/reconnect_waits_buggy.tex" reconnect_waits_buggy-fidelity found "$READYSTALE"
check_model 3 "$LOG_DIR/push_not_buffered_buggy.tex" push_not_buffered_buggy-fidelity found "$STALEBUF"
check_model 3 "$LOG_DIR/refusal_not_buffered_buggy.tex" refusal_not_buffered_buggy-fidelity found "$STALEBUF"
check_model 3 "$LOG_DIR/replay_overwrites_buggy.tex" replay_overwrites_buggy-fidelity found "$STALEBUF"
check_model 3 "$LOG_DIR/handler_twice_buggy.tex" handler_twice_buggy-fidelity found "$RANTWICE"
check_model 3 "$LOG_DIR/update_undocks_buggy.tex" update_undocks_buggy-fidelity found "$UNDOCKED"
check_model 3 "$LOG_DIR/restart_revives_buggy.tex" restart_revives_buggy-fidelity found "$REVIVED"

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
replay menu-click-raises-docked-frame replays "$NEW" "'Minimize'(fd(1,'FRAME'))" "'Raise'(fd(1,'FRAME'))"
echo 'PASS: all frame visibility model checks'
