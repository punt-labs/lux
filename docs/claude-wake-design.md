# Lux wake in Claude Code

A user starts Claude Code with the Lux plugin's channel on. A click in a window
that session showed wakes it when idle, and it calls `topic_recv`.

## Pairing: by Claude Code process

The plugin has two MCP connections to the Hub: the existing direct HTTP one for
tools, and a new notice connection. Both are labelled with the Claude Code
process that started them, written `<pid>.<start time>`.

- **Tools:** a `headersHelper` script sends `X-Lux-Claude-Process`. It runs when
  the connection opens, not per call.
- **Notices:** a launch script puts the same value in the proxy's URL.

The Hub uses `claude-<pid>.<start time>` as the tool session's connection id.
The notice connection names that id, so the Hub needs no pairing table. The
start time stops a reused pid from inheriting an old inbox.

**Evidence** ([spike](../spikes/claude-wake/README.md), Claude Code 2.1.358).
Every case was woken by a click named for one process: idle, a second session
in the same checkout, after `/clear`, after the HTTP server forgot its sessions,
and after `--resume`.

| Alternative | What the run showed |
|-------------|---------------------|
| `${CLAUDE_CODE_SESSION_ID}` in headers | not expanded |
| Session id from the channel server | keeps the old id after `/clear`; after `--resume`, two live servers reported one id |
| `headersHelper` environment | no session id and no process id; the parent processes give it |
| PostToolUse hook | correct ids, but adds a request per tool call |

The spike recorded only the pid. The start time, macOS and `mcp-proxy` are not
yet proven.

| Case | What happens |
|------|--------------|
| `/clear` | Same process, so same inbox and subscriptions. A click on an older window wakes the cleared conversation |
| `--resume`, `--continue` | New process and empty inbox. It shows its window again |
| Two sessions, one checkout | Two processes, two inboxes |
| Hub restart | Both connections come back under the same id: notices at once, tools on the next call |

## Who owns what

| Part | Responsibility |
|------|----------------|
| `plugin/hooks/claude-process.sh` | Print the first non-shell parent as `<pid>.<start>` |
| `plugin/hooks/lux-headers.sh`, `lux-notices.sh` | Put that value in a header, or in the `mcp-proxy` URL |
| `ClaudeProcess` (kernel, new) | Validate the value and give its connection id |
| `McpAsgiApp` (changed) | Take the connection id from the header when present |
| `WakeAsgiApp` (new, `/wake`) | Accept the notice WebSocket |
| `WakeChannel` (new) | Speak MCP as a channel server with no tools; send notices |
| `NoticeSchedule` (new) | Say when to send or repeat; takes a clock |
| `InboxRegistry`, `InboxNotice` (unchanged) | Report "this inbox has unread input", one signal per burst |

**Hub.** The `/wake` route and the header. Nothing else: publish, menu clicks
and `topic_recv` already feed and drain the inbox.

**Plugin.** `headersHelper` on the `lux` server, a second `lux-notices` server,
and three scripts.

**Installer.** `lux install` makes sure `mcp-proxy` is present. `lux doctor`
reports a missing proxy and how many notice connections the Hub holds.

**Cost.** Tool calls stay direct. Painting is untouched. The Hub reads one more
header per request. Each session gains one small proxy process. Time tool calls
before and after; a measurable slowdown blocks the merge.

## Notices

The text is fixed: "Lux: input is waiting. Call the lux `topic_recv` tool until
it returns none." It carries no content.

- Send at once when the inbox goes from empty to unread. There is no minimum
  gap, so a game played by clicks moves at Claude's pace.
- A burst gives one notice. The next needs the inbox read first.
- While unread, repeat after 60 s, doubling to 10 minutes, with no give-up.
- A `topic_recv` call already waiting takes the click, so no notice is sent.

**On and off.** Claude Code drops notices unless the channel is named at launch.
The Hub cannot see which, so the install text must say so plainly. The proxy
retries forever, with its delay capped at 5 s.

**Hub restart with a click waiting.** The inbox is in memory, so the click is
lost, along with the scene and the subscription. No wake is sent. The next
`topic_recv` reports that the session never subscribed.

## Decisions

- **Amends DES-063 (1):** the plugin gains a per-session process, for notices
  only. The tool path stays direct HTTP.
- **Keeps DES-109:** a notice connection is not a listen connection and does not
  permit `lifetime: owned`.
- **Keeps DES-128:** OpenCode is unchanged.
- **Keeps DES-057, DES-094:** one trusted local user. Any local process can
  already name a connection id.

## Tests

- `ClaudeProcess`: valid, malformed and reused-pid values.
- `NoticeSchedule` with a fake clock: burst, repeat, cap, settled on read.
- `WakeChannel`: notice before and after the tool session subscribes; reconnect.
- Two processes: a click reaches only its own notice connection.
- Scripts on Linux and macOS, run through `sh -c` and directly.
- Real Claude Code: the spike's five cases against a demo stack.
- Still to prove there: `mcp-proxy` starting while the Hub is down, and notices
  after it reconnects without a new `initialize`.

## Commits

1. **A button click wakes a real idle session:** header, `/wake`, both scripts,
   plugin entry, one notice. Proven on a demo stack with its own port.
2. Repeat and settle (`NoticeSchedule`).
3. Hub restart and proxy-down recovery.
4. Installer, `lux doctor`, user documentation and the ADR.

## For the operator

**How does a user turn it on?** `--channels` accepts only approved plugins. A
plugin that is not approved needs `--dangerously-load-development-channels` and
a confirmation at every start, as the spike did. **Recommendation:** get Lux
onto the organisation's allowed channel plugins, and document the development
flag until then. Whether the allow list covers this plugin is unverified.
