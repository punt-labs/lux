#!/usr/bin/env bash
set -euo pipefail

PLUGIN_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
COMMANDS_DIR="$HOME/.claude/commands"
PLUGIN_JSON="${PLUGIN_ROOT}/.claude-plugin/plugin.json"

# A missing plugin.json means PLUGIN_ROOT is wrong, not that this is prod.
# Suppressing grep's error and letting DEV_MODE default to false made a
# wrong-root hook silently take the prod branch: it would deploy commands from
# a directory that may not exist while a dev plugin was actually loaded. Fail loudly
# — this hook is registered async, so exiting non-zero surfaces the error
# without taking the session down.
if [[ ! -f "$PLUGIN_JSON" ]]; then
  echo "session-start: no plugin.json at ${PLUGIN_JSON} — refusing to guess dev vs prod" >&2
  exit 1
fi

# Detect dev mode: plugin.json name contains "lux-dev"
DEV_MODE=false
if grep -q '"lux-dev"' "$PLUGIN_JSON"; then
  DEV_MODE=true
fi

deploy_command() {
  local src="$1" dest="$COMMANDS_DIR/${1##*/}"
  mkdir -p "$COMMANDS_DIR"
  # cp onto a directory copies into it and succeeds, installing nothing.
  if [[ -e "$dest" || -L "$dest" ]] && [[ ! -f "$dest" ]]; then
    echo "session-start: ${dest} is not a regular file" >&2
    return 1
  fi
  if [[ ! -f "$dest" ]] || ! cmp -s "$src" "$dest"; then
    cp "$src" "$dest"
  fi
}

if command -v sha256sum >/dev/null 2>&1; then
  SHA256_COMMAND=(sha256sum --)
elif command -v shasum >/dev/null 2>&1; then
  SHA256_COMMAND=(shasum -a 256 --)
else
  SHA256_COMMAND=()
fi

file_sha256() {
  "${SHA256_COMMAND[@]}" "$1" | cut -d' ' -f1
}

# Remove copies an earlier hook made. A file goes only when its name and its
# exact bytes match a version some release shipped, so a user's own or edited
# command stays. Every outcome is reported on stderr; nothing here may fail the
# session.
remove_legacy_commands() {
  local entry name want path have
  if [[ -z "${LUX_LEGACY_COMMAND_HASHES[*]-}" ]]; then
    echo "session-start: no command list, old lux command copies stay" >&2
    return 0
  fi
  if [[ -z "${SHA256_COMMAND[*]-}" ]]; then
    echo "session-start: no sha256 tool (sha256sum or shasum), old lux command copies stay" >&2
    return 0
  fi
  for entry in "${LUX_LEGACY_COMMAND_HASHES[@]}"; do
    want="${entry%% *}"
    name="${entry##* }"
    path="$COMMANDS_DIR/$name"
    [[ -L "$path" ]] && continue
    [[ -f "$path" ]] || continue
    if [[ ! -r "$path" ]] || ! have="$(file_sha256 "$path")"; then
      echo "session-start: cannot read ${path}, left in place" >&2
      continue
    fi
    [[ "$have" == "$want" ]] || continue
    if rm -f -- "$path" && [[ ! -e "$path" ]]; then
      echo "session-start: removed old lux command copy ${path}" >&2
    else
      echo "session-start: cannot remove old lux command copy ${path}" >&2
    fi
  done
}

if [[ "$DEV_MODE" == "false" ]]; then
  deploy_command "$PLUGIN_ROOT/commands/lux.md" ||
    echo "session-start: cannot install lux.md in ${COMMANDS_DIR}" >&2
  # bash 3.2, the macOS system bash, ends a set -e script when source fails,
  # even inside an if. Turn errexit off around the load and read its status.
  set +e
  # shellcheck source=plugin/hooks/legacy-commands.sh
  source "$(dirname "$0")/legacy-commands.sh"
  list_status=$?
  set -e
  if [[ $list_status -eq 0 ]]; then
    # Called on the left of || so errexit stays off inside it: the function
    # reports each outcome itself, and nothing in it may end the session.
    remove_legacy_commands || true
  else
    echo "session-start: cannot load legacy-commands.sh, old copies stay" >&2
  fi
fi

# Lux learns here of a checkout enabled only by its committed marker. The
# display text this prints belongs to other hosts, not to a Claude session.
if command -v lux >/dev/null 2>&1; then
  lux hook session-start >/dev/null ||
    echo "session-start: lux hook session-start failed" >&2
fi

exit 0
