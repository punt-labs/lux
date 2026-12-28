#!/bin/sh
# The lux-notices server: bridge Claude Code to the Hub's /wake socket, named for
# this Claude Code process. Usage: lux-notices.sh <wake url>
if ! command -v mcp-proxy >/dev/null 2>&1; then
  echo "lux: mcp-proxy is not installed, so a click cannot wake this session" >&2
  exit 1
fi
if ! value=$(sh "${0%/*}/claude-process.sh" 2>/dev/null); then
  echo "lux: cannot find the Claude Code process, so a click cannot wake this session" >&2
  exit 1
fi
exec mcp-proxy "$1?process=$value"
