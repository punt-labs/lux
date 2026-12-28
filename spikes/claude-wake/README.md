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

## Conclusion

Pair on the Claude Code process, not the session id. A session id is wrong
after `/clear`. In the last case A and C were both running and both channel
servers reported `a409acaf`, so a session id would have named two sessions.
