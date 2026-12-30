#!/bin/sh
# Install punt-lux — visual output surface for your AI coding assistant.
# Usage: curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/<SHA>/install.sh | sh
set -eu

# --- Colors (disabled when not a terminal) ---
if [ -t 1 ]; then
  BOLD='\033[1m' GREEN='\033[32m' YELLOW='\033[33m' NC='\033[0m'
else
  BOLD='' GREEN='' YELLOW='' NC=''
fi

info() { printf '%b▶%b %s\n' "$BOLD" "$NC" "$1"; }
ok()   { printf '  %b✓%b %s\n' "$GREEN" "$NC" "$1"; }
warn() { printf '  %b!%b %s\n' "$YELLOW" "$NC" "$1"; }
fail() { printf '  %b✗%b %s\n' "$YELLOW" "$NC" "$1"; exit 1; }

skip_legacy_lux_trust() {
  [ "$VERSION" = 0.41.0 ] || return 1
  info "Lux v$VERSION did not ship lux-trust; leaving it unchanged."
}

MARKETPLACE_REPO="https://github.com/punt-labs/claude-plugins.git"
PLUGIN_NAME="lux"
PACKAGE="punt-lux"
EXTRAS="display"
VERSION="0.41.0"
BINARY="lux"

# --- Step 1: Prerequisites ---

invalid() { printf 'install.sh: %s\n' "$1" >&2; exit 2; }
selection=${LUX_PLUGINS-}
explicit=0
automatic=0
dry=0
local_display=1
legacy=${LUX_NO_PLUGIN-0}
case "$legacy" in 0|1) ;; *) invalid 'Set LUX_NO_PLUGIN to 0 or 1' ;; esac
while [ "$#" -gt 0 ]; do
  case "$1" in
    --plugins|--plugins=*)
      [ "$explicit" = 0 ] || invalid 'Specify --plugins only once'
      explicit=1
      if [ "$1" = --plugins ]; then
        shift
        [ "$#" -gt 0 ] || invalid 'Expected a plugin list'
        selection=$1
      else
        selection=${1#--plugins=}
      fi ;;
    --no-plugin) legacy=1 ;;
    --no-display) local_display=0 ;;
    --dry-run) dry=1 ;;
    --non-interactive) export GIT_TERMINAL_PROMPT=0 UV_NO_PROGRESS=1 ;;
    -h|--help)
      printf '%s\n' 'install.sh [--plugins claude,pi,opencode,devin|none] [--no-plugin] [--no-display] [--dry-run] [--non-interactive]' \
        '  --no-display  Skip local Display setup when using a forwarded Display.'
      exit 0 ;;
    *) invalid "Unknown option: $1" ;;
  esac
  shift
done
if [ "$legacy" = 1 ]; then
  if [ "$explicit" = 1 ] && [ "$selection" != none ]; then invalid 'Conflicting plugin selections'; fi
  selection=none
fi
if [ -z "$selection" ]; then
  automatic=1
  if [ "$explicit" = 1 ] || [ -n "${LUX_PLUGINS+x}" ]; then invalid 'Empty plugin list'; fi
  for host in claude pi opencode devin; do
    if command -v "$host" >/dev/null 2>&1; then selection=${selection:+$selection,}$host; fi
  done
  selection=${selection:-none}
elif [ "$selection" != none ]; then
  remaining=$selection,
  seen=,
  while [ -n "$remaining" ]; do
    host=${remaining%%,*}
    remaining=${remaining#*,}
    case "$host" in claude|pi|opencode|devin) ;; *) invalid "Unknown plugin: $host" ;; esac
    case "$seen" in *",$host,"*) invalid "Duplicate plugin: $host" ;; esac
    seen=$seen$host,
  done
fi
if [ "$local_display" = 0 ]; then
  info 'Using an external Display: skip local Display installation and restart.'
fi
if [ "$dry" = 1 ]; then
  info "Lux $VERSION · plugins: $selection"
  if ! skip_legacy_lux_trust; then
    info 'Install the matching lux-trust binary on supported platforms.'
    if [ "$local_display" = 1 ]; then
      info 'Provision loopback mTLS via lux-trust local.'
    fi
  fi
  info 'Dry run: no changes. Host eligibility is checked during installation.'
  exit 0
fi

info "Checking prerequisites..."

if [ "$selection" != none ]; then
  remaining=$selection,
  while [ -n "$remaining" ]; do
    host=${remaining%%,*}
    remaining=${remaining#*,}
    command -v "$host" >/dev/null 2>&1 || fail "Selected host $host is missing"
  done
fi

# --- Step 2: uv ---

info "Checking uv..."

if command -v uv >/dev/null 2>&1; then
  ok "uv already installed"
else
  info "Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  if [ -f "$HOME/.local/bin/env" ]; then
    # shellcheck source=/dev/null
    . "$HOME/.local/bin/env"
  elif [ -f "$HOME/.cargo/env" ]; then
    # shellcheck source=/dev/null
    . "$HOME/.cargo/env"
  fi
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v uv >/dev/null 2>&1; then
    fail "uv install succeeded but 'uv' not found on PATH. Restart your shell and re-run."
  fi
  ok "uv installed"
fi

# --- Step 3: Python 3.13+ ---

info "Checking Python..."

PYTHON_FLAG=""
HAVE_PYTHON=0
if command -v python3 >/dev/null 2>&1; then
  PY_MAJOR=$(python3 -c 'import sys; print(sys.version_info.major)')
  PY_MINOR=$(python3 -c 'import sys; print(sys.version_info.minor)')
  if [ "$PY_MAJOR" -gt 3 ] || { [ "$PY_MAJOR" -eq 3 ] && [ "$PY_MINOR" -ge 13 ]; }; then
    ok "Python ${PY_MAJOR}.${PY_MINOR}"
    HAVE_PYTHON=1
  fi
fi

if [ "$HAVE_PYTHON" = "0" ]; then
  info "Installing Python 3.13 via uv..."
  uv python install 3.13 || fail "Failed to install Python 3.13"
  ok "Python 3.13 (uv-managed)"
  PYTHON_FLAG="--python 3.13"
fi

# --- Step 4: Install lux CLI ---

info "Installing $PACKAGE..."

# Files, the repository browser, ships as its own package in the same tool
# environment. A version that published none must still install.
FILES_PIN="punt-lux-files==${VERSION}"
files_included=1
files_warning=''
case "$(uv tool install --help 2>&1)" in
  *--with-executables-from*) ;;
  *)
    files_included=0
    files_warning="Files needs a newer uv; installed without it. Update uv with: curl -LsSf https://astral.sh/uv/install.sh | sh
    Then run this installer again." ;;
esac
# uv writes to the terminal, so a long download shows its progress. A failure is
# tried once more, captured, to read the reason.
# shellcheck disable=SC2086
if [ "$files_included" = 1 ] && ! uv tool install --force $PYTHON_FLAG --with-executables-from "$FILES_PIN" "${PACKAGE}[${EXTRAS}]==${VERSION}"; then
  # shellcheck disable=SC2086
  if said=$(uv tool install --force --color never $PYTHON_FLAG --with-executables-from "$FILES_PIN" "${PACKAGE}[${EXTRAS}]==${VERSION}" 2>&1); then
    printf '%s\n' "$said"
  else
    printf '%s\n' "$said" >&2
    # Installing without Files removes an installed one, so only uv saying this
    # version published none allows it. uv wraps its message across lines.
    case "$(printf '%s' "$said" | tr -s '[:space:]' ' ')" in
      *"punt-lux-files was not found in the package registry"*) ;;
      *"there is no version of punt-lux-files==${VERSION} and"*) ;;
      *) fail "Failed to install ${PACKAGE}[${EXTRAS}]==${VERSION}" ;;
    esac
    files_included=0
    files_warning="Files is not part of ${PACKAGE} ${VERSION}; installed without it."
  fi
fi
if [ "$files_included" = 0 ]; then
  # shellcheck disable=SC2086
  uv tool install --force $PYTHON_FLAG "${PACKAGE}[${EXTRAS}]==${VERSION}" || fail "Failed to install ${PACKAGE}[${EXTRAS}]==${VERSION}"
fi
ok "$PACKAGE installed"
if [ -n "$files_warning" ]; then
  warn "$files_warning"
fi

bin_dir=$(uv tool dir --bin) || fail 'Cannot locate uv tool executables'
tool_dir=$(uv tool dir) || fail 'Cannot locate uv tool environments'
TOOL_PYTHON=$tool_dir/$PACKAGE/bin/python
case "$bin_dir" in /*) ;; *) fail 'Expected an absolute uv tool directory' ;; esac
BINARY=$bin_dir/lux
[ -x "$BINARY" ] || fail "Missing $BINARY"
ok "$BINARY"
FILES_BINARY=''
if [ "$files_included" = 1 ]; then FILES_BINARY=$bin_dir/lux-files; fi
help=$(NO_COLOR=1 "$BINARY" install --help </dev/null) || fail 'Lux CLI could not start'
case "$help:$selection" in
  *--plugins*:*|*:claude|*:none) ;;
  *)
    if [ "$automatic" = 0 ]; then
      fail 'This release only supports Claude Code. Install a Lux wheel with --plugins support.'
    fi
    case ",$selection," in *,claude,*) selection=claude ;; *) selection=none ;; esac
    warn "Older Lux wheel: limiting automatic plugin selection to $selection." ;;
esac

# --- Install lux-trust ---

install_lux_trust() (
  if skip_legacy_lux_trust; then exit 0; fi
  case "$(uname -s)" in
    Darwin) os=darwin ;;
    Linux) os=linux ;;
    *) warn 'No lux-trust binary for this operating system'; exit 0 ;;
  esac
  case "$(uname -m)" in
    x86_64) arch=amd64 ;;
    arm64|aarch64) arch=arm64 ;;
    *) warn 'No lux-trust binary for this processor'; exit 0 ;;
  esac

  asset=lux-trust-$os-$arch
  release=https://github.com/punt-labs/lux/releases/download/v$VERSION
  stage=$(mktemp -d "$bin_dir/.lux-trust.XXXXXXXX") || fail 'Cannot stage lux-trust'
  trap 'rm -rf "$stage"' EXIT
  trap 'exit 1' HUP INT TERM

  curl --proto '=https' --proto-redir '=https' -fsSL "$release/checksums.txt" -o "$stage/checksums.txt" || fail 'Could not download lux-trust checksums.txt'
  expected=$(awk -v asset="$asset" '
    $2 == asset { hash = $1; count++; if (NF != 2) invalid = 1 }
    END {
      if (invalid || count != 1 || length(hash) != 64 || hash ~ /[^0-9a-fA-F]/) exit 1
      print tolower(hash)
    }
  ' "$stage/checksums.txt") || fail "Missing or invalid SHA-256 checksum for $asset"
  curl --proto '=https' --proto-redir '=https' -fsSL "$release/$asset" -o "$stage/lux-trust" || fail "Could not download $asset"
  if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$stage/lux-trust") || fail "Could not hash $asset"
  elif command -v shasum >/dev/null 2>&1; then
    actual=$(shasum -a 256 "$stage/lux-trust") || fail "Could not hash $asset"
  else
    fail 'Install sha256sum or shasum to verify lux-trust'
  fi
  [ "$expected" = "${actual%% *}" ] || fail "SHA-256 mismatch for $asset"
  chmod 0755 "$stage/lux-trust" || fail "Cannot make $asset executable"
  actual_version=$("$stage/lux-trust" version </dev/null) || fail 'lux-trust version could not run'
  [ "$actual_version" = "lux-trust $VERSION" ] || fail "lux-trust version does not match $VERSION"
  [ ! -d "$bin_dir/lux-trust" ] || fail "$bin_dir/lux-trust is a directory"
  mv -f "$stage/lux-trust" "$bin_dir/lux-trust" || fail 'Could not install lux-trust'
  ok "$bin_dir/lux-trust ($VERSION)"
)

install_lux_trust

provision_loopback_mtls() {
  [ "$local_display" = 1 ] || return 0
  if skip_legacy_lux_trust >/dev/null || [ ! -x "$bin_dir/lux-trust" ]; then
    return 0
  fi

  trust_dir=${LUX_TRUST_DIR:-$HOME/.punt-labs/lux/direct}
  if [ ! -f "$trust_dir/loopback.json" ]; then
    for credential in ca.pem ca.key display.pem display.key hub.pem hub.key; do
      if [ -e "$trust_dir/$credential" ] || [ -L "$trust_dir/$credential" ]; then
        info 'Existing Lux trust credentials found; leaving direct mTLS configuration unchanged.'
        return 0
      fi
    done
  fi

  hub_host=$("$TOOL_PYTHON" -I -c '
from punt_lux.wire.model.machine_name import MachineName
print(MachineName.resolve())
' </dev/null 2>/dev/null) || hub_host=''
  set -- local
  case "${hub_host%.}" in
    ''|*[!A-Za-z0-9.-]*|.*|*.|*..*|-*|*-|*.-*|*-.*) ;;
    *) set -- "$@" --host "$hub_host" ;;
  esac
  "$bin_dir/lux-trust" "$@" </dev/null || fail 'Failed to provision loopback mTLS'
  ok 'Loopback mTLS ready'
}

provision_loopback_mtls

# --- Step 5: Register luxd service ---
# 'hub install' is idempotent under launchd — it compares the plist it would
# write against what's already registered, and leaves an active, unchanged
# service alone rather than booting it out just to bootstrap the same thing
# back. The resolved binary path and args it writes are stable across
# versions, so a same-plist install() never touches a running daemon, and a
# bare install on an upgrade leaves the previous luxd process running with
# the previous bytecode. Restart afterwards so the running daemon matches
# the newly-installed wheel — but only on an upgrade. On a fresh install the
# daemon we would restart is the one 'hub install' just started, so the
# restart is redundant AND races the cold-load import of the [display]
# extras (imgui-bundle, numpy, Pillow) that pushes the ready-window past the
# restart's own timeout.

hub_was_running=0
if pgrep -x luxd-hub >/dev/null 2>&1; then
  hub_was_running=1
fi

display_was_running=0
display_restarted=0
if pgrep -x luxd-display >/dev/null 2>&1; then
  display_was_running=1
fi

info "Registering luxd service..."
"$BINARY" hub install || fail "Failed to register luxd service -- the plugin cannot reach luxd until it runs"
if [ "$hub_was_running" = "1" ]; then
  "$BINARY" hub restart || fail "Failed to restart luxd -- the running daemon still holds the previous bytecode"
fi

# --- Step 5b: Register the display service ---

if [ "$selection" != none ] && [ "$local_display" = 1 ]; then
  # On macOS 'display restart' also registers what changed, so the window closes
  # once. It fails when a Display runs that was never registered: register it then.
  if [ "$display_was_running" = "1" ] && [ "$(uname -s 2>/dev/null)" = Darwin ] && "$BINARY" display restart; then
    display_restarted=1
  else
    info "Registering display service..."
    "$BINARY" display install || fail "Failed to register display service -- the window will not appear until it runs"
    if [ "$display_was_running" = "1" ]; then
      "$BINARY" display restart || fail "Failed to restart the display -- the running window still holds the previous bytecode"
      display_restarted=1
    fi
  fi
fi

# --- Step 5c: Update a running terminal daemon ---
# It takes the new code in place and its programs keep running. It is restarted
# only when the installed package says it can do that: an older daemon, or an
# older package, would end the programs.

# The daemon is found by its socket: on macOS pgrep leaves out the processes it
# runs under, so in a Lux terminal it does not list the daemon.

terminal_refusal=''
terminal_state=$("$TOOL_PYTHON" -I -c '
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.service.running_daemon import RunningDaemon
daemon = RunningDaemon(LuxHome.resolve().pty_socket)
print("updatable" if daemon.takes_signal else "running" if daemon.pid else "none")
' </dev/null 2>/dev/null) || terminal_state=unknown
if [ "$terminal_state" = unknown ] && pgrep -x luxd-pty >/dev/null 2>&1; then
  terminal_state=running
fi
if [ "$terminal_state" = updatable ]; then
  info "Updating the terminal daemon..."
  # Without the override, the command acts on the daemon asked about above.
  if said=$(unset LUX_PTY_SOCKET; "$BINARY" terminal restart </dev/null 2>&1); then
    ok "$said"
  else
    terminal_refusal=$said
    warn "$said"
  fi
fi

# --- Step 5d: Set up Files ---
# 'upgrade' registers Files, or moves a running one to the new code, and leaves
# it off for someone who uninstalled it. Files waits for the Hub by itself, and
# its failure never stops the install.

if [ -n "${FILES_BINARY:-}" ]; then
  info "Setting up Files..."
  # lux-files keeps the limit itself: macOS has no timeout command.
  files_seconds=60
  if said=$("$FILES_BINARY" upgrade --within "$files_seconds" </dev/null 2>&1); then
    ok "$said"
  else
    files_warning="Files did not start: $said
    Run this installer again to retry."
    warn "$files_warning"
  fi
fi

# --- Step 6: Health-check luxd ---

info "Waiting for luxd..."
_i=0
while [ $_i -lt 10 ]; do
  if curl -fs --max-time 3 http://127.0.0.1:8430/health >/dev/null 2>&1; then
    ok "luxd running"
    break
  fi
  sleep 2
  _i=$((_i + 1))
done
if [ $_i -eq 10 ]; then
  warn "luxd did not respond after 20s -- the plugin's HTTP endpoint may be unavailable until it starts"
fi

# Older published wheels only know the Claude marketplace command.
wake_warning=''
case "$help" in
  *--plugins*)
    # Kept to be said again at the end. Errors still go straight to stderr.
    hosts_ok=1
    if [ "$automatic" = 1 ]; then
      said=$("$BINARY" install --non-interactive </dev/null) || hosts_ok=0
    else
      said=$("$BINARY" install --plugins "$selection" --non-interactive </dev/null) || hosts_ok=0
    fi
    printf '%s\n' "$said"
    [ "$hosts_ok" = 1 ] || exit 1
    wake_warning=$(printf '%s\n' "$said" | grep '^Wake is off' || true) ;;
  *) if [ "$selection" = claude ]; then
       if ! claude plugin marketplace list </dev/null | grep -q 'punt-labs'; then
         claude plugin marketplace add "$MARKETPLACE_REPO" </dev/null
       fi
       "$BINARY" install </dev/null
     fi ;;
esac

set --
case "$help" in
  *--plugins*)
    case ",$selection," in
      *,claude,*,opencode,*|*,opencode,*,claude,*|*,claude,opencode,*|*,opencode,claude,*) host=both ;;
      *,opencode,*) host=opencode ;;
      *,claude,*) host=claude ;;
      *) host=none ;;
    esac
    set -- --host "$host" ;;
esac

# --- Step 10: Verify ---

info "Verifying installation..."
printf '\n'
"$BINARY" version || true
# OpenCode loads its plugins after it starts, which can take over half a minute.
checks=1
while ! report=$("$BINARY" doctor "$@" 2>&1); do
  case "$report" in *"✗ OpenCode"*) ;; *) checks=5 ;; esac
  if [ "$checks" -ge 5 ]; then
    printf '%s\n' "$report"
    fail "lux doctor reported a failed check above; fix it and run lux doctor again"
  fi
  checks=$((checks + 1))
  info "OpenCode is still loading Lux. Checking again..."
  sleep 5
done
printf '%s\n' "$report"
printf '\n'

# --- Done ---

printf '%b%b%s is ready!%b\n\n' "$GREEN" "$BOLD" "$PLUGIN_NAME" "$NC"
if [ "${selection:-none}" != none ]; then
  printf 'Restart selected hosts to activate Lux: %s\n' "$selection"
fi
if [ "${display_was_running:-0}" = 1 ] && [ "${display_restarted:-0}" = 0 ]; then
  # shellcheck disable=SC2016
  warn 'The Display was not restarted. Run `lux display restart` to update it.'
fi
# Said again here: the lines since are long enough to bury it.
if [ -n "${files_warning:-}" ]; then
  warn "$files_warning"
fi
if [ -n "${wake_warning:-}" ]; then
  warn "$wake_warning"
fi
# A daemon that cannot hand over is left alone: its restart ends programs.
if [ -n "${terminal_refusal:-}" ]; then
  warn "$terminal_refusal"
elif [ "${terminal_state:-none}" = running ]; then
  # shellcheck disable=SC2016
  warn 'The terminal daemon was not restarted. Run `lux terminal restart` to update it. This ends the programs in your open terminals.'
fi
