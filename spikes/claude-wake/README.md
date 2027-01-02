# Spike: pairing a Claude Code notice connection with its tool session

Run on Claude Code 2.1.358, Haiku, on Linux:

```bash
uv run --frozen python spikes/claude-wake/run.py <empty dir> <free port>
```

It loads only a throwaway plugin (an HTTP tool server and a stdio channel
server) and no user settings. It answers the start-up dialogs itself.

## What each side is told

| Sender | Session id | Claude Code process id |
|--------|------------|------------------------|
| HTTP headers with `${VAR}` | unset | unset |
| `headersHelper` | none | its first non-shell ancestor |
| stdio channel server | the one at start-up, kept after `/clear` | its parent |
| SessionStart and PostToolUse hooks | current | `CLAUDE_PID` |
| `tools/call` metadata | none, only `claudecode/toolUseId` | none |

## Recorded run

Each click was a file named for one process id. Every one woke that session,
which then called the tool.

| Case | Claude pid | Helper header | Stdio session id | Current session id |
|------|------------|---------------|------------------|--------------------|
| A, idle | 4060167 | 4060167 | a409acaf | a409acaf |
| B, same checkout | 4063487 | 4063487 | 24941349 | 24941349 |
| A after `/clear` | 4060167 | 4060167 | a409acaf | b2063d62 |
| A after the HTTP server forgot it | 4060167 | 4060167 (helper ran again) | a409acaf | b2063d62 |
| C, `--resume a409acaf` | 4070769 | 4070769 | a409acaf | a409acaf |

## When the header script goes wrong

```bash
uv run --frozen python spikes/claude-wake/helper_failures.py <empty dir> <free port>
```

The helper is written as `sh "${CLAUDE_PLUGIN_ROOT}/hooks/helper.sh"`.

| Helper | Tool call | Tools listed after | Helper header sent |
|--------|-----------|--------------------|--------------------|
| prints JSON | succeeded | 7 s | yes (so the variable expands) |
| exits 1 | succeeded | 7 s | no |
| sleeps 120 s | succeeded | 16 s | no |
| script missing | succeeded | 7 s | no |
| prints nothing | succeeded | 7 s | no |
| prints non-JSON | succeeded | 7 s | no |

A broken helper never costs the tools. A hung one delays them by about 9 s.

## Conclusion

Pair on the Claude Code process, not the session id. A session id is wrong
after `/clear`. In the last case A and C were both running and both channel
servers reported `a409acaf`, so a session id would have named two sessions.

## The shipped pieces, end to end

Three runs with Claude Code 2.1.358 and haiku, using the plugin's own manifest
and scripts, on 2026-12-27.

`lux_wake.py <work dir>` against a demo stack: two sessions each showed a window
with a button, and one button was clicked.

```text
=== both idle; clicking the button in session a's window
=== clicked (44, 84) in window 2097165 'Lux'
=== a woke, 6s after the click
=== b stayed idle: True

<- lux-notices: Lux: input is waiting. Call the lux topic_recv tool until i...
* WOKE event:wake.a:{"by": "a"}
```

`lux_wake.py <work dir> --no-proxy`, the notice server unable to find mcp-proxy:

```text
=== without mcp-proxy the session subscribed and showed its window
```

`idle_reap.py <work dir> <port>`, the MCP library's 30-minute idle reap cut to
10 seconds. Claude Code holds its event stream open, which the library counts as
a request in flight, so the tool session is not reaped.

```text
=== after 45s idle: {"status":"ok","sessions":1}
=== clicked; inboxes reached: 1
=== woke after idling past the reap
```

`lux_wake.py <work dir> --partial-read`, on 2026-12-28. Claude Code was paused
while the button was clicked twice, then told to read once per notice. tmux is
paused too, because it resumes a stopped pane at once. Claude Code read
one, stayed stopped for 10 s with one unread, and the third click woke it.

```text
=== the third click woke it, 2s after
```

Start the demo stack fresh for each run: an earlier run's tool session makes
the script send its prompt before Claude Code is ready. Put the work dir in a
folder Claude Code already trusts, with Lux enabled: the trust question defaults
to exit.

## Recovery, the flag and the missing proxy

`recovery.py <work dir> <port> <case>` runs its own Hub under a private HOME.
The installed `mcp-proxy` reports its version as `dev`, so these runs do not
prove v0.7.0.

| Case | What the run showed |
|------|---------------------|
| `restart`: Hub killed, started 12s later | The proxy reconnected and replayed its handshake. The next tool call worked, and a click woke the session |
| `down`: no Hub for the first 45s | Claude Code failed `lux` (refused) and `lux-notices` (30s timeout) and retried neither. After `/mcp reconnect` of both, a click woke the session |
| `noflag`: no channel flag | No prompt and no error at start or on a click. `/mcp` shows both Lux servers connected. No wake |
| `noproxy`: `mcp-proxy` not found | `/mcp` shows `lux-notices` failed and `lux` connected with 34 tools |
