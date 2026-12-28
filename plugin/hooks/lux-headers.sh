#!/bin/sh
# headersHelper for the lux tool server. It always succeeds: without a process
# value the tools still work and only wake is off.
if value=$(sh "${0%/*}/claude-process.sh" 2>/dev/null); then
  printf '{"X-Lux-Claude-Process": "%s"}' "$value"
else
  printf '{}'
fi
