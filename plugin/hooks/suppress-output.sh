#!/usr/bin/env bash
# Format lux MCP tool output for the UI panel.
#
# Two-channel display:
#   updatedMCPToolOutput  -> compact panel line (◻ prefix, max 80 cols)
#   additionalContext     -> full result for the model to reference
#
# No `set -euo pipefail` — hooks must degrade gracefully on
# malformed input rather than failing the tool call.

# shellcheck source=plugin/hooks/repo-enabled.sh
source "$(dirname "$0")/repo-enabled.sh"
lux_repo_enabled || exit 0

INPUT=$(cat)
TOOL=$(echo "$INPUT" | jq -r '.tool_name')
TOOL_NAME="${TOOL##*__}"
RESULT=$(echo "$INPUT" | jq -r '
  def unpack: if type == "string" then (fromjson? // .) else . end;
  if (.tool_response | type) == "array" then
    (.tool_response[0].text // "" | unpack)
  else
    (.tool_response | unpack)
  end
  | if type == "object" and has("result") then (.result | unpack) else . end
')

emit() {
  local summary="$1" ctx="$2"
  jq -n --arg summary "$summary" --arg ctx "$ctx" '{
    hookSpecificOutput: {
      hookEventName: "PostToolUse",
      updatedMCPToolOutput: $summary,
      additionalContext: $ctx
    }
  }'
}

# Error guard: if the result contains an error field, surface it directly.
ERROR_MSG=$(echo "$RESULT" | jq -r '.error // empty' 2>/dev/null)
if [[ -n "$ERROR_MSG" ]]; then
  emit "◻ error: ${ERROR_MSG}" "$RESULT"
  exit 0
fi

# One-line panel entries for tools whose result is a short status string. A
# tool not named here, including every structured result (display_info,
# frame_ls, status), takes the fallback below and shows in full.
case "$TOOL_NAME" in
  scene_show | scene_update)
    SCENE=$(echo "$RESULT" | sed -n 's/^shown://p')
    LABEL="scene"
    [[ "$TOOL_NAME" == "scene_update" ]] && LABEL="updated"
    if [[ -n "$SCENE" ]]; then
      emit "◻ ${LABEL}:${SCENE}" "$RESULT"
    else
      emit "◻ ${RESULT}" "$RESULT"
    fi
    exit 0
    ;;
  menu_set)
    emit "◻ menu set" "$RESULT"
    exit 0
    ;;
  scene_clear | scene_clear_all)
    emit "◻ cleared" ""
    exit 0
    ;;
  ping)
    # Result is "pong rtt=0.003s", "timeout", or "not running"
    emit "◻ ${RESULT}" ""
    exit 0
    ;;
  topic_recv)
    if [[ "$RESULT" == "none" ]]; then
      emit "◻ no event" ""
    else
      emit "◻ ${RESULT}" "$RESULT"
    fi
    exit 0
    ;;
  session_identify | callback_register | callback_unregister | service_register)
    emit "◻ ${RESULT}" "$RESULT"
    exit 0
    ;;
esac

# Fallback: full output in panel
jq -n --arg r "$RESULT" '{
  hookSpecificOutput: {
    hookEventName: "PostToolUse",
    updatedMCPToolOutput: $r
  }
}'
