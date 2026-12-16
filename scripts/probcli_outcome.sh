#!/usr/bin/env bash
# Classify a probcli model-check log into one of three outcomes, so no caller can
# read a broken or incomplete run as a verdict:
#   goal-found  probcli reached the -goal state and reported exactly that finding
#   no-goal     the search finished, visiting every state, with no goal, no
#               counter-example, no error and no warning
#   invalid     anything else: a crash, a timeout, a partial search, other errors
# An intact model must be no-goal for each invariant; a fidelity variant must be
# goal-found for the invariant it breaks. Source this file; it defines functions.

prob_outcome() {
  local log="$1"
  if grep -q '^Found GOAL in state id ' "$log" &&
    grep -Eq '^! Total Errors: *1, *Warnings: *0$' "$log" &&
    grep -q '^! goal_found$' "$log" &&
    # probcli reports a reached goal as an error; any other "!" line is a real one.
    [[ "$(grep -c '^! ' "$log")" -eq 3 ]]; then
    echo goal-found
  elif grep -Eq 'No counter ?-?example found\. ALL states visited\.' "$log" &&
    # A clean search prints no "!" line: any error or warning makes the run invalid.
    ! grep -q '^! ' "$log"; then
    echo no-goal
  else
    echo invalid
  fi
}

# prob_expect LOG EXPECTED LABEL: succeed only when LOG classifies as EXPECTED;
# otherwise print what was found and the whole log, and fail.
prob_expect() {
  local log="$1" expected="$2" label="$3" actual
  actual="$(prob_outcome "$log")"
  if [[ "$actual" != "$expected" ]]; then
    echo "FAIL: $label: expected $expected, found $actual" >&2
    cat "$log" >&2
    return 1
  fi
}
