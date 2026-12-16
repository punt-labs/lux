#!/usr/bin/env bash

# prob_error_count <log>: the error count ProB printed, one value per distinct report.
prob_error_count() {
  sed -nE \
    -e 's/.*[Tt]otal[[:space:]]+[Ee]rrors[[:space:]]*:[[:space:]]*([0-9]+)([[:space:]]*,.*|[[:space:]]*)$/\1/p' \
    -e 's/.*Finished[[:space:]]+model_check[[:space:]]*\(errors=([0-9]+),[[:space:]]*warnings=[0-9]+,[[:space:]]*expected_errors=[0-9]+\)[[:space:]]*$/\1/p' \
    "$1" | sort -u
}

check_model() {
  local maxint="$1" model="$2" label="$3" expected="$4" goal="${5:-}"
  # ProB writes the Fuzz AST beside its input.
  if [[ $model != "$LOG_DIR/"* ]]; then
    local staged="$LOG_DIR/${model##*/}"
    cp -- "$model" "$staged"
    model=$staged
  fi
  local log="$LOG_DIR/$label.log"
  local args=("./${model##*/}" -model_check -v -p DEFAULT_SETSIZE 2 -p MAXINT "$maxint")
  args+=(-p TIME_OUT 60000)
  # PROB_EXTRA, when the calling script sets it, adds probcli arguments.
  args+=(${PROB_EXTRA[@]+"${PROB_EXTRA[@]}"})
  if [[ -n "$goal" ]]; then
    args+=(-nodead -goal "$goal")
  fi
  (cd "${model%/*}" && "$PROBCLI" "${args[@]}") > "$log" 2>&1 || fail "$label ProB" "$log"
  local errors
  errors="$(prob_error_count "$log")"
  if [[ "$expected" == found ]]; then
    if ! { grep -Eq 'Found[[:space:]]+GOAL[[:space:]]+in[[:space:]]+state' "$log" &&
      [[ "$errors" == 1 ]] &&
      grep -Eq '![[:space:]]*goal_found' "$log"; }; then
      fail "$label expected defect witness" "$log"
    fi
  elif ! { [[ "$errors" == 0 ]] &&
    grep -Eq 'No counter[ -]?example found.*ALL states visited' "$log"; }; then
    fail "$label incomplete or unsafe" "$log"
  fi
  echo "PASS: $label $expected ($(sed -n 's/^States analysed: //p' "$log") states)"
}
