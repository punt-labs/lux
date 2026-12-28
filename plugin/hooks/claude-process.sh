#!/bin/sh
# Print this session's Claude Code process as claude-<plugin>.<pid>.<start>.
# The tool header and the notice connection both carry the value, so both must
# derive it here. Needs only sh and ps.
set -eu
LC_ALL=C
TZ=UTC0
export LC_ALL TZ

# The first "name" in the manifest is the plugin's own, so lux and lux-dev
# loaded into one process get different values.
plugin=
while IFS= read -r line || [ -n "$line" ]; do
  case $line in
    *'"name"'*)
      plugin=${line#*'"name"'*'"'}
      plugin=${plugin%%'"'*}
      break
      ;;
  esac
done <"${0%/*}/../.claude-plugin/plugin.json"
if [ -z "$plugin" ]; then
  echo "lux: no plugin name in plugin.json" >&2
  exit 1
fi

# Claude Code is the first ancestor that is not a shell.
pid=$PPID
while [ "$pid" -gt 1 ]; do
  name=$(ps -o comm= -p "$pid")
  name=${name##*/}
  case ${name#-} in
    sh | bash | dash | zsh | ksh | ash | fish)
      pid=$(($(ps -o ppid= -p "$pid")))
      ;;
    *) break ;;
  esac
done
if [ "$pid" -le 1 ]; then
  echo "lux: every parent process is a shell" >&2
  exit 1
fi

if [ -r "/proc/$pid/stat" ]; then
  # ps derives lstart from the boot time, which moves when the clock is stepped;
  # the start ticks since boot do not. The command name may hold spaces, newlines
  # and parentheses, so count the fields from the last ")".
  stat=
  while IFS= read -r line || [ -n "$line" ]; do
    stat="$stat $line"
  done <"/proc/$pid/stat"
  set -f
  # shellcheck disable=SC2086
  set -- ${stat##*\)}
  start=${20}
else
  # The start time, with its separators removed.
  started=$(ps -o lstart= -p "$pid")
  IFS=' :'
  set -f
  # shellcheck disable=SC2086
  set -- $started
  IFS=
  start="$*"
fi
if [ -z "$start" ]; then
  echo "lux: cannot read the start time of process $pid" >&2
  exit 1
fi

printf 'claude-%s.%s.%s\n' "$plugin" "$pid" "$start"
