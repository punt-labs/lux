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
  # shellcheck source=plugin/hooks/legacy-commands.sh
  if source "$(dirname "$0")/legacy-commands.sh"; then
    # Called on the left of || so errexit stays off inside it: the function
    # reports each outcome itself, and nothing in it may end the session.
    remove_legacy_commands || true
  else
    echo "session-start: cannot load legacy-commands.sh, old copies stay" >&2
  fi
fi

# shellcheck source=plugin/hooks/repo-enabled.sh
source "$(dirname "$0")/repo-enabled.sh"
lux_repo_enabled || exit 0

# ── Launch this session's applets ────────────────────────────────────
# An applet is a session-bound program that owns an entry in the Lux menu and
# services its clicks directly — in milliseconds, with no poll and no turn of the
# model. luxd cannot do this work itself: launchd starts it with no PATH, no
# repository, and no credentials, while this session has all three.
#
# $PPID is NOT the Claude Code process that ran this hook — it is a short-lived
# `sh` wrapper that Claude Code interposes to invoke SessionStart hooks, and that
# wrapper exits within seconds of this script finishing. Watching $PPID means the
# applet's own liveness check (SessionWatch, in punt_lux.applets.watch) sees the
# wrapper vanish almost immediately and leaves before ever reaching the Hub — the
# applet never registers in the menu. The genuinely persistent `claude` process
# is the wrapper's *parent*, i.e. $PPID's grandparent from here. Resolve it, but
# verify its command name is exactly Claude Code's process name before trusting
# it: `ps -o comm=` reports a process's basename (per execve/comm semantics),
# and the real `claude` binary reports exactly "claude" — so the match is an
# exact string, not a substring. A substring match (`*claude*`) would also
# accept an unrelated process that merely has "claude" somewhere in its name
# (`not-claude`, `claude-imposter`), which is exactly the untrustworthy
# ancestor this check exists to reject. A differently-shaped process tree (a
# future Claude Code version with no wrapper, a different OS's process model,
# a renamed binary) must fail safe — an applet that exits too early, same as
# today — rather than silently watching an unrelated long-lived ancestor (a
# login shell, systemd) forever, which would leak the applet process past the
# actual session's end.
#
# The applet watches $SESSION_WATCH_PID and exits when it goes, so an applet
# never outlives its session — including when the session is killed rather than
# closed, which is the case a SessionEnd hook would miss. The Hub's lease sweeps
# the menu entry regardless.
#
# SessionStart fires more than once for one session — /resume and /clear both
# fire it again against the same process — and a session gets one applet: a
# second one would take the first's callbacks and the menu entry would flap
# between them. The applet refuses a second start itself, under a lock on
# ~/.punt-labs/lux/sessions/lux-beads-$SESSION_WATCH_PID.pid; this check saves the
# pointless spawn. The applet writes its own durable diagnostics.
# Both `ps` calls are allowed to fail — a vanished parent between resolving the
# pid and querying its comm is a real race, however rare, and under `set -e` an
# unguarded failure here would abort the whole hook (no menu setup, no applet
# at all) rather than falling back to $PPID as intended.
_grandparent_pid="$(ps -o ppid= -p "$PPID" 2>/dev/null | tr -d '[:space:]')" || true
_grandparent_comm=""
if [[ -n "$_grandparent_pid" ]]; then
  _grandparent_comm="$(ps -o comm= -p "$_grandparent_pid" 2>/dev/null)" || true
fi
case "$_grandparent_comm" in
claude) SESSION_WATCH_PID="$_grandparent_pid" ;;
*) SESSION_WATCH_PID="$PPID" ;;
esac

log_applet_event() {
  if command -v lux &>/dev/null; then
    (
      if [[ "$1" == launched || "$1" == spawn-error ]]; then
        lux hook applet-event intent || true
      fi
      lux hook applet-event "$@" || true
    ) </dev/null >/dev/null 2>&1 &
    disown
  fi
}

if ! command -v lux-beads &>/dev/null; then
  log_applet_event missing
elif pgrep -f "lux-beads --session-pid ${SESSION_WATCH_PID}\$" >/dev/null 2>&1; then
  log_applet_event already-running
else
  probe_status=$?
  if [[ "$probe_status" != 1 ]]; then
    log_applet_event probe-error
  else
    nohup lux-beads --session-pid "$SESSION_WATCH_PID" </dev/null >/dev/null 2>&1 &
    child_pid=$!
    disown
    if kill -0 "$child_pid" 2>/dev/null; then
      log_applet_event launched --child-pid "$child_pid"
    else
      log_applet_event spawn-error --child-pid "$child_pid"
    fi
  fi
fi

exit 0
