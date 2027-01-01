#!/usr/bin/env bash
# Check the frame lifecycle models: fuzz, invariants, deadlock freedom, the
# fidelity variants, and the End/OwnerEnd trace replays.
#
# Two models, two bounds. The split model (visibility and end requests only)
# is exhausted at two frames. The full model, with the owner's side, is
# exhausted at one frame. MODEL_JOBS (default 4) sets how many ProB runs go at
# once.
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
LOG_DIR="$(mktemp -d "$OUTPUT_DIR/frame-visibility-model.XXXXXX")"
echo "Verification logs: $LOG_DIR"
MODEL="$ROOT/docs/specs/frame-visibility-lifecycle.tex"
SPLIT="$ROOT/docs/specs/frame-visibility-end-requests.tex"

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


CURRENT="$SPLIT"
mutate PushNewFrame "  focus' = focus \\\\" "  focus' = \\{ f? \\} \\\\"
mutate PushNewFrame "  autoFocused' = autoFocused \\\\" "  autoFocused' = autoFocused \\cup \\{ f? \\} \\\\"
mutate PushNewScene "  vis' = vis \\\\" "  vis' = vis \\oplus \\{ f? \\mapsto vOnScreen \\} \\\\"
mutate PushNewScene "  activeTab' = activeTab \\\\" "  activeTab' = activeTab \\oplus \\{ f? \\mapsto s? \\} \\\\"
mutate PushNewScene "  focus' = focus \\\\" "  focus' = \\{ f? \\} \\\\"
mutate PushNewScene "  autoFocused' = autoFocused \\\\" "  autoFocused' = autoFocused \\cup \\{ f? \\} \\\\"
mutate PushNewScene "  tabStolen' = tabStolen" "  tabStolen' = tabStolen \\cup \\{ f? \\}"
variant push-arrival

CURRENT="$SPLIT"
mutate End "  f? \\in handler \\\\" "  f? \\in frames \\\\"
variant end-no-handler

CURRENT="$SPLIT"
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

# The library's generation check and the Hub's dropping of older notices each
# prevent a stale end alone: the check variant reaches nothing by itself, and is
# found only with the Hub's defence removed as well.
CURRENT="$MODEL"
mutate HandleAct "  \\lnot ((o?, f?) \\in held \\land genctr~f? > g?) \\\\" \
  "  g? \\in 1 \\upto 2 \\\\"
variant replay_ignores_generation_buggy
mutate PushOwnedFrame "  owed' = owed \\setminus (OWNER \\cross (\\{ f? \\} \\cross (1 \\upto 2))) \\\\" \
  "  owed' = owed \\\\"
mutate PushOwnedFrame "  ended' = ended \\setminus (OWNER \\cross (\\{ f? \\} \\cross (1 \\upto 2))) \\\\" \
  "  ended' = ended \\\\"
variant replay_and_stale_buggy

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
mutate OnConnect "  \\dom (owner \\rres \\{ o? \\}) \\cap (unsent \\setminus parked) = \\emptyset \\\\" \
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
mutate ReplayApply "  f? \\notin newbuf \\implies (unsent' = unsent \\setminus \\{ f? \\} \\land stale' = stale \\setminus \\{ f? \\}) \\\\" \
  "  f? \\notin newbuf \\implies (unsent' = unsent \\setminus \\{ f? \\} \\land stale' = (stale \\setminus \\{ f? \\}) \\cup (\\{ f? \\} \\cap newer)) \\\\"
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



CURRENT="$MODEL"
mutate UpdateOk "  applied = 1 \\iff (f? \\in foreign \\lor libNo~o? + 1 > hubNo~f?) \\\\" \
  "  applied = 1 \\iff libNo~o? + 1 > hubNo~f? \\\\"
variant push_number_survives_restart_buggy

CURRENT="$MODEL"
mutate ReplayRefused "  f? \\notin newbuf \\implies (unsent' = unsent \\setminus \\{ f? \\} \\land stale' = stale \\setminus \\{ f? \\}) \\\\" \
  "  f? \\notin newbuf \\implies (unsent' = unsent \\land stale' = stale) \\\\"
variant replay_refusal_kept_buggy

# A newer push that reached nobody (buffered or refused) does not stop the replay
# from being applied; the old rule treated it like an applied push, left the
# held number at the old process's value, and still cleared the foreign mark.
CURRENT="$MODEL"
mutate ReplayApply "  f? \\notin newer \\implies hubNo' = hubNo \\oplus \\{ f? \\mapsto libNo~o? \\} \\\\" \
  "  (f? \\notin newer \\land f? \\notin newbuf) \\implies hubNo' = hubNo \\oplus \\{ f? \\mapsto libNo~o? \\} \\\\"
mutate ReplayApply "  f? \\in newer \\implies hubNo' = hubNo \\\\" \
  "  (f? \\in newer \\lor f? \\in newbuf) \\implies hubNo' = hubNo \\\\"
variant replay_buffered_newer_keeps_number_buggy

for model in "$MODEL" "$SPLIT" "$LOG_DIR"/*.tex; do
  label="$(basename "$model" .tex)"
  log="$LOG_DIR/$label-fuzz.log"
  # fuzz -t traps on a long absolute path: run it beside the model by basename.
  (cd "${model%/*}" && "$FUZZ" -t "./${model##*/}") > "$log" 2>&1 || fail "$label fuzz" "$log"
  echo "PASS: $label fuzz"
done

# schema_core SCHEMA FILE: the body of SCHEMA with every line that names an
# owner-side component removed and the trailing line separators dropped. What
# remains is the part the two models share.
schema_core() {
  awk -v name="$1" '
    BEGIN {
      owned = "(owner|declOwned|genctr|legs|ready|gate|scheduled|held|owed|inbox|handled|ended|asked|inflight|showReq|pendOwn|lapsed|settledOk|settledDrop|unsent|stale|replaying|newer|newbuf|parked|libNo|hubNo|foreign|ran|viol)"
      pat = "(^|[^A-Za-z])" owned "([^A-Za-z]|$)"
    }
    $0 == "\\begin{schema}{" name "}" { inside = 1; print; next }
    inside && $0 == "\\end{schema}" { inside = 0; print; exit }
    inside && $0 !~ pat { sub(/[ ]*\\\\[ ]*$/, ""); print }
  ' "$2"
}

# The thirteen schemas of the split model must be the full model's, less the
# owner-side lines. A change to one file that the other does not follow fails here.
for schema in PushNewFrame PushNewScene PushRepeat DisposeScene DisposeFrame \
  RegisterEndHandler OwnerEnd Minimize SetDockState Raise End SelectTab ConsumeFocus; do
  schema_core "$schema" "$MODEL" > "$LOG_DIR/core-full.txt"
  schema_core "$schema" "$SPLIT" > "$LOG_DIR/core-split.txt"
  [[ -s "$LOG_DIR/core-full.txt" ]] || fail "schema $schema is missing from the full model" "$LOG_DIR/core-full.txt"
  diff -u "$LOG_DIR/core-full.txt" "$LOG_DIR/core-split.txt" > "$LOG_DIR/core-$schema.diff" ||
    fail "schema $schema drifted between the full and the split model" "$LOG_DIR/core-$schema.diff"
done
echo "PASS: the 13 shared schemas agree between the full and the split model"

# shellcheck source=scripts/models/prob_model_check.sh
source "$ROOT/scripts/models/prob_model_check.sh"

# Goals, each the negation of an invariant.
AUTOFOCUS='autoFocused /= {}'
TABSTEAL='tabStolen /= {}'
UNDOCKED='card({f|f:FRAME & f:frames & f:userDocked & vis(f)=vOnScreen})>0'
NOHANDLER='not(endPending <: handler)'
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
STALEOWED='{o,f,g | (o,(f,g)):owed & f:frames} /= {}'
GENCOVER='{o,f,g | (o,(f,g)):owed & g>genctr(f)} /= {}'
INSTALL='not(dom(showReq) <: dom(pendOwn)) or dom(settledDrop) /\ dom(showReq) /= {} or dom(settledOk) /\ dom(showReq) /= {} or vAppliedAsDropped : viol'
# Invariant 22, per frame: a ready owner holds every frame it owns, except the
# one frame its own pending show is for.
UNAWARE='{f | f:dom(owner) & owner(f):ready & (owner(f),f)/:held & not(#s.(s:SCENE & (owner(f)|->(f|->s)):pendOwn))} /= {}'
READYSTALE='vUnsentAtReady : viol'
STALEBUF='not(stale <: unsent)'
RANTWICE='vRanTwice : viol'
REVIVED='vRevived : viol'
LOSTPUSH='vLostPush : viol'
REFUSEDSTUCK='vRefusedStuck : viol'
ANYINV="($AUTOFOCUS) or ($TABSTEAL) or ($UNDOCKED) or ($NOHANDLER) or ($LOSTDETACHED) or ($WIPEDEARLY) or ($NOTCANCELLED) or ($DECLCHANGED) or ($OWNERGONE) or ($NOTICELOST) or ($UNCLEANED) or ($ACKEARLY) or ($RESTOREFIRST) or ($REPLAYENDS) or ($BLINDSKIP) or ($DUPASK) or ($LOSTMARK) or ($STALEOWED) or ($GENCOVER) or ($INSTALL) or ($UNAWARE) or ($READYSTALE) or ($STALEBUF) or ($RANTWICE) or ($REVIVED) or ($LOSTPUSH) or ($REFUSEDSTUCK)"

# pcheck ARGS...: check_model in the background, at most MODEL_JOBS at a time.
# The exit status of every job is collected; one failure fails the script.
MODEL_JOBS="${MODEL_JOBS:-4}"
FAILED=0
PIDS=()
pcheck() {
  while (( $(jobs -rp | wc -l) >= MODEL_JOBS )); do
    wait -n || FAILED=1
  done
  # Each run stages its own copy: ProB writes a .fuzz file beside its input.
  local maxint="$1" model="$2" label="$3"
  shift 3
  mkdir -p "$LOG_DIR/$label.d"
  cp -- "$model" "$LOG_DIR/$label.d/${model##*/}"
  check_model "$maxint" "$LOG_DIR/$label.d/${model##*/}" "$label" "$@" &
  PIDS+=("$!")
}
pwait() {
  local pid
  for pid in "${PIDS[@]}"; do
    wait "$pid" || FAILED=1
  done
  PIDS=()
  if (( FAILED )); then
    echo "FAIL: at least one model check failed; see $LOG_DIR" >&2
    exit 1
  fi
}

# Run one: the split model, two frames and two scenes, no symmetry reduction
# (so the exploration is exact). Invariants 1 to 5, and the three controls.
PROB_EXTRA=()
check_model 3 "$SPLIT" split-content-never-focuses 'not found' "$AUTOFOCUS"
check_model 3 "$SPLIT" split-content-never-steals-tab 'not found' "$TABSTEAL"
check_model 3 "$SPLIT" split-content-never-undocks 'not found' "$UNDOCKED"
check_model 3 "$SPLIT" split-end-needs-handler 'not found' "$NOHANDLER"
check_model 3 "$SPLIT" split-deadlock 'not found'
grep -Fq 'ALL OPERATIONS COVERED' "$LOG_DIR/split-deadlock.log" ||
  fail "split-deadlock did not cover every operation" "$LOG_DIR/split-deadlock.log"
check_model 3 "$LOG_DIR/push-arrival.tex" push-arrival-focus-fidelity found "$AUTOFOCUS"
check_model 3 "$LOG_DIR/push-arrival.tex" push-arrival-tab-fidelity found "$TABSTEAL"
check_model 3 "$LOG_DIR/push-arrival.tex" push-arrival-undock-fidelity found "$UNDOCKED"
check_model 3 "$LOG_DIR/end-no-handler.tex" end-no-handler-fidelity found "$NOHANDLER"
check_model 3 "$LOG_DIR/end-writes-visibility.tex" end-writes-visibility-fidelity found "$UNDOCKED"

# Run two: the full model, one frame, one owner. The intact model with every
# operation: the deadlock check, and every invariant in one disjunctive goal
# (a goal that is not found means no disjunct is reachable).
# shellcheck disable=SC2034  # read by check_model in prob_model_check.sh
PROB_EXTRA=(-card OWNER 1 -card FRAME 1 -p SYMMETRY_MODE hash)
pcheck 3 "$MODEL" one-frame-deadlock 'not found'
pcheck 3 "$MODEL" one-frame-all-invariants 'not found' "$ANYINV"

check_model_found() { pcheck 3 "$LOG_DIR/$1.tex" "$1-fidelity" found "$2"; }
check_model_found detached_removed_on_departure_buggy "$LOSTDETACHED"
check_model_found no_grace_buggy "$WIPEDEARLY"
check_model_found reconnect_does_not_cancel_buggy "$NOTCANCELLED"
check_model_found declaration_changes_buggy "$DECLCHANGED"
check_model_found owner_action_after_departure_buggy "$OWNERGONE"
check_model_found owed_end_dropped_buggy "$NOTICELOST"
check_model_found owed_end_cleared_on_send_buggy "$NOTICELOST"
check_model_found owned_without_leg_buggy "$UNCLEANED"
check_model_found ack_on_receipt_buggy "$ACKEARLY"
check_model_found restore_before_end_buggy "$RESTOREFIRST"
check_model_found replay_and_stale_buggy "$REPLAYENDS"
check_model_found restart_skips_notice_buggy "$BLINDSKIP"
check_model_found owned_gate_not_atomic_buggy "$UNCLEANED"
check_model_found answer_ignores_generation_buggy "$DUPASK"
check_model_found stale_owed_kept_buggy "$STALEOWED"
check_model_found generation_reset_buggy "$GENCOVER"
check_model_found resolve_keeps_request_buggy "$INSTALL"
check_model_found depart_keeps_request_buggy "$INSTALL"
check_model_found request_id_no_nonce_buggy "$INSTALL"
check_model_found unknown_means_dropped_buggy "$INSTALL"
check_model_found no_adopt_buggy "$UNAWARE"
check_model_found refusal_always_gone_buggy "$UNAWARE"
check_model_found reconnect_waits_buggy "$READYSTALE"
check_model_found push_not_buffered_buggy "$STALEBUF"
check_model_found refusal_not_buffered_buggy "$STALEBUF"
check_model_found replay_overwrites_buggy "$STALEBUF"
check_model_found handler_twice_buggy "$RANTWICE"
check_model_found update_undocks_buggy "$UNDOCKED"
check_model_found restart_revives_buggy "$REVIVED"
check_model_found push_number_survives_restart_buggy "$LOSTPUSH"
check_model_found replay_refusal_kept_buggy "$REFUSEDSTUCK"
check_model_found replay_buffered_newer_keeps_number_buggy "$LOSTPUSH"
# The retryable branch is reachable: a ready owner holding a parked frame.
pcheck 3 "$MODEL" parked-frame-reachable found 'parked /= {} & ready /= {}'
# The library's generation check alone reaches no stale end: the Hub's own
# dropping of older notices stands behind it.
pcheck 3 "$LOG_DIR/replay_ignores_generation_buggy.tex" replay_ignores_generation_buggy-masked 'not found' "$REPLAYENDS"
answer_mark() { pcheck 3 "$LOG_DIR/answer_ignores_generation_buggy.tex" answer_ignores_generation_buggy-mark-fidelity found "$LOSTMARK"; }
answer_mark
pwait

# ALL OPERATIONS COVERED on the intact model rules out a vacuous pass: every
# invariant held while every operation was exercised.
for label in one-frame-deadlock one-frame-all-invariants; do
  grep -Fq 'ALL OPERATIONS COVERED' "$LOG_DIR/$label.log" ||
    fail "$label did not cover every operation" "$LOG_DIR/$label.log"
done
echo "PASS: every operation covered on the intact model"

# replay NAME EXPECTED STEP...: run the steps as a probcli trace. probcli exits 0
# for a failed replay, so the verdict is read from its output.
replay() {
  local name="$1" expected="$2"
  shift 2
  local dir="$LOG_DIR/replay-$REPLAY_LABEL-$name"
  mkdir -p "$dir"
  cp "$REPLAY_MODEL" "$dir/m.tex"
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
  echo "PASS: replay $REPLAY_LABEL $name $expected"
}

NEW="'PushNewFrame'(fd(1,'FRAME'),fd(1,'SCENE'))."
HANDLER="'RegisterEndHandler'(fd(1,'FRAME'))."
END="'End'(fd(1,'FRAME'))."
OWNER="'OwnerEnd'(fd(1,'FRAME'))."
# The four replays run against both models: they use only operations the two share.
for REPLAY_LABEL in full split; do
  if [[ "$REPLAY_LABEL" == full ]]; then REPLAY_MODEL="$MODEL"; else REPLAY_MODEL="$SPLIT"; fi
  replay end-then-owner-ends replays "$NEW" "$HANDLER" "$END" "$OWNER"
  replay end-without-handler End "$NEW" "$END"
  replay owner-end-without-request OwnerEnd "$NEW" "$HANDLER" "$OWNER"
  replay menu-click-raises-docked-frame replays "$NEW" "'Minimize'(fd(1,'FRAME'))" "'Raise'(fd(1,'FRAME'))"
done
echo 'PASS: all frame visibility model checks'
