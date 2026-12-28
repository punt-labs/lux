# Lux wake in Claude Code

A user starts Claude Code with the Lux plugin's channel on. A click in a window
that session showed wakes it when idle, and it calls `topic_recv`.

## Pairing: by Claude Code process

The plugin has two MCP connections to the Hub: the direct HTTP one for tools,
and a notice connection. Both are labelled with the Claude Code process that
started them, written `claude-<plugin>.<pid>.<start time>`.

- **Tools:** a `headersHelper` script sends `X-Lux-Claude-Process`. It runs when
  the connection opens, not per call.
- **Notices:** a launch script puts the same value in the `mcp-proxy` URL as
  `?process=`. `mcp-proxy` drops `session_key` from a URL, so the name differs.

The value is the tool session's connection id. The notice connection names it,
so the Hub needs no pairing table. The plugin name keeps `lux` and `lux-dev` in
one process apart. The start time stops a reused pid from inheriting an inbox.

The Hub checks the value's shape. A malformed header is logged and ignored, and
a malformed `?process=` closes the socket.

**Why the process** ([spike](../../spikes/claude-wake/README.md)):

| Alternative | What the run showed |
|-------------|---------------------|
| `${CLAUDE_CODE_SESSION_ID}` in headers | not expanded |
| Session id from the channel server | keeps the old id after `/clear`; after `--resume`, two live servers reported one id |
| `headersHelper` environment | no session id and no process id; the parent processes give it |
| PostToolUse hook | correct ids, but adds a request per tool call |

| Case | What happens |
|------|--------------|
| `/clear` | Same process, so same inbox and subscriptions. A click on an older window wakes the cleared conversation |
| `--resume`, `--continue` | New process and empty inbox. It shows its window again |
| Two sessions, one checkout | Two processes, two inboxes |

## Who owns what

| Part | Responsibility |
|------|----------------|
| `plugin/hooks/claude-process.sh` | Print the value for the first non-shell parent, or say why it cannot. Needs `sh` and `ps` |
| `plugin/hooks/lux-headers.sh` | Print the header, or `{}` when there is no value |
| `plugin/hooks/lux-notices.sh` | Run `mcp-proxy` with the value, or exit with one line saying why not |
| `ClaudeProcess` (kernel) | Validate the value and give its connection id |
| `McpAsgiApp` | Take the connection id from the header when present |
| `WakeTransport` | Serve `/wake`; close the socket if it fails |
| `WakeLease` | Renew the session's lease while the socket is open |
| `WakeChannel` | Speak MCP as a channel server with no tools; send notices |
| `WakePairing` | Warn when no tool session shares the socket's id |
| `NoticeSchedule` | Say when an unread notice is sent again |
| `InboxRegistry` | Keep a socket's watch across the inboxes of one connection |

Publish, menu clicks and `topic_recv` feed and drain the inbox.

The start time is field 22 of `/proc/<pid>/stat` (ticks since boot), or the
`lstart` column of `ps` where there is no `/proc`. On Linux `lstart` is derived
from the boot time, so stepping the clock would change the value.

A session makes no tool calls while idle, so its lease would lapse and take the
inbox with it. `WakeLease` renews it every 15 s. The MCP library's 30-minute
idle reap does not end the tool session: Claude Code holds its event stream
open, which the library counts as a request in flight.

**Cost.** Tool calls stay direct. Painting is untouched. The Hub reads one more
header per request. Each session gains one small proxy process.

## Notices

The text is fixed: "Lux: input is waiting. Call the lux `topic_recv` tool until
it returns none." It carries no content.

- Send at once when the inbox goes from empty to unread. There is no minimum
  gap, so a game played by clicks moves at Claude's pace.
- A burst with no read gives one notice.
- Any read answers it. The next click sends a notice at once, even with older
  input still unread.
- While unread, repeat after 60 s, doubling to 10 minutes, with no give-up. A
  read returns the delay to 60 s.
- A `topic_recv` call already waiting takes the click, so no notice is sent.

## When something is missing

| Case | What happens |
|------|--------------|
| No channel flag | Claude Code drops notices silently. The user sees no prompt or error, and `/mcp` shows both servers connected |
| No `mcp-proxy` | `/mcp` shows `lux-notices` failed. The Lux tools work |
| `headersHelper` fails, hangs or is missing | The Lux tools work. A hang delays them about 9 s. No wake |
| Hub restarted | `mcp-proxy` reconnects and replays its handshake. The tools and wake work again |
| Hub down at session start | Claude Code fails both Lux connections and does not retry them. `/mcp reconnect` of each restores wake |

**Hub restart with a click waiting.** The inbox is in memory, so the click is
lost, along with the scene and the subscription. No wake is sent.

**In the log.** The Hub logs each `/wake` connection at INFO. If no tool session
shares its id after two renewals (30 s), it logs one WARNING naming the likely
cause, a failed `headersHelper`, and the `/mcp` reconnect. A Hub restart can
raise it falsely when the session makes no tool call for 30 s, because the tool
connection returns only on the next call.

The Hub cannot see whether the channel flag was used. `lux doctor` prints the
flag, reports an `mcp-proxy` that wake cannot use and says to reconnect with
`/mcp`.

**Proven:** a click wakes the right one of two real sessions on Linux, with the
released 0.7.0 that the installer downloads. **Not proven:** macOS, and the
`/clear` and `--resume` cases with the shipped scripts.

## Installing `mcp-proxy`

`lux install` adds it when Claude Code is one of the hosts, and so does
`install.sh`, which runs `lux install`.

1. **On PATH already:** it is used and never replaced, because other tools share
   it. `mcp-proxy version` tells it from another program of the same name.
2. **Homebrew present:** `brew install punt-labs/tap/mcp-proxy`.
3. **Otherwise:** the pinned 0.7.0 release is downloaded over HTTPS and compared
   with a SHA-256 kept in Lux's source before it is written or run. It goes to
   `~/.local/bin/mcp-proxy`.

A failure is one line, "Wake is off: ...", with the reason and the fix. It never
fails the rest of the install, and the next `lux install` tries again. That line
never copies an error message, an address or a server's reply, because those can
carry a proxy password. `ProxyState` judges what is installed, and both
`lux install` and `lux doctor` read it, so they agree.

## Decisions

Recorded as DES-162.

- **Amends DES-063 (1):** the plugin has a per-session process, for notices
  only. The tool path stays direct HTTP.
- **Keeps DES-109:** a notice connection is not a listen connection and does not
  permit `lifetime: owned`.
- **Keeps DES-128:** OpenCode is unchanged.
- **Keeps DES-057, DES-094:** one trusted local user. Any local process can
  already name a connection id.

## Open

- Whether an organization's list of allowed channel plugins accepts Lux has not
  been tried. Until it does, each start needs the development flag and a
  confirmation.
