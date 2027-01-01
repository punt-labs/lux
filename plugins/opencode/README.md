# Lux for OpenCode

OpenCode conversations in the same checkout can display forms with the same
name. Each receives its own clicks. The plugin is tested with OpenCode 2.6.4 and
2.6.6 and needs Node 22.23 or later on a trusted, single-user machine. Other
OpenCode releases install with a notice from `lux doctor`. Use the Hub and Display
from the same Lux build. An older Hub without the `lux.mcp-inbox` WebSocket
subprotocol cannot host the plugin's owned frames.

The shared **Projects** menu shows `OpenCode · <conversation title>`.
Titles are visible to anyone viewing the Display and to clients with access
to the Hub roster. Long titles are shortened, duplicate entries receive a
number, and untitled sessions appear as `OpenCode`. Renaming a conversation
keeps its scenes and subscriptions.

## Rooms

When you open an OpenCode conversation in a Lux terminal, new frames can
open in that terminal's Room. The terminal sends its location to the shared
OpenCode server separately for each conversation. Moving the conversation
does not move existing frames. Inside tmux, or without a Lux terminal, the
Display uses the Room on screen. Older Hubs ignore these placement hints.

## Install and upgrade

Use the [Lux installer](../../docs/setup-one-host.md#opencode) from a release
that includes OpenCode, such as 0.41.0.
For a fresh install or an upgrade, run `sh install.sh --plugins opencode`.
This installs the CLI and plugin together, registers the Hub and Display,
and runs diagnostics. Upgrades can restart both services. Finish pending
interactions first.
OpenCode discovers `~/.config/opencode/plugins/punt-lux-<version>-<digest>` automatically.
`OPENCODE_CONFIG_DIR` or `XDG_CONFIG_HOME` can relocate that directory. Use
the same environment for every upgrade and uninstall. To move the registration,
uninstall with the old environment first, then install with the new one.

If you previously pinned a Lux directory in `opencode.json`, remove that one
entry and any separate Lux skills path before switching. Leave other plugins
and skills in place. Do not add the discovery link to the plugins list.
Run `/reload`, `opencode plugin list` and `lux doctor --host opencode`.
Each release has its own link name, so a running OpenCode loads an upgrade
without a restart. The installer removes the previous link. Checkouts need no
version-specific paths.
Use `lux uninstall --plugins opencode` to remove only the managed registration.

## Developer testing from source

Run `npm ci --ignore-scripts` in `plugins/opencode`. Add the absolute path to this directory
to the `plugins` list in `~/.config/opencode/opencode.json` or the project's
`opencode.json`. Keep any other entries. For example:

```json
{
  "plugins": ["/path/to/lux/plugins/opencode"]
}
```

The package includes all 14 skills. Remove any separate Lux skills path and
manual `lux` entry from `mcp.servers` before loading the plugin.
The plugin discovers tools from the Hub, then routes each call using the
conversation ID OpenCode supplies. A bare HTTP entry can share an inbox
across conversations even with `pool: false`. Check `opencode plugin list`
and `opencode mcp list` for Lux. Use `/reload` after rebuilding the package.
Remove the added configuration entries to unload it.

The default endpoint is `http://127.0.0.1:8430/mcp`. Set `LUX_OPENCODE_URL`
on the OpenCode server for another port. Use plain HTTP on loopback with the
exact path `/mcp`, without credentials, a query string, or a fragment.
Set `LUX_OPENCODE_DIRECT=1` for direct tools;
the default is Code Mode.

## Use in a conversation

Type `/lux/` and press Enter to open the controls. Search by command name,
use the arrow keys to select an action, or press Escape to cancel. Bare
`/lux` checks activation.

Click **Lux** to collapse or expand the sidebar. When disabled, choose
`/lux/enable`. When disconnected, choose `/lux/connect` to check the Display
and load this conversation’s scenes. This requests `ping` and `scene_ls`
permissions. Running it again keeps a healthy connection and refreshes the list.

Use `/lux/connect` once per checkout and terminal profile. Lux remembers the
choice even when the Hub is down. Opening another conversation connects it
under its own identity. Reloading OpenCode or restarting the server restores
the connection. Automatic connections use `ping` without an interactive prompt.
With wake off, unattended reconnect requires an `allow` rule for `ping`.

While the Hub is unavailable, **Reconnecting…** means Lux is still trying.
Retries start at half a second and double up to 30 seconds, then continue
every 30 seconds until success or `/lux/disconnect`. No failed command is
replayed. A disabled checkout stays inactive until enabled again.

Removing or replacing a watched `.punt-labs/lux` or `.punt-labs/local/lux`
directory retires the current connection. Lux cannot tell whether the old
directory contained a short-lived opt-out just before it moved. This does
not change your saved connection choice. A fresh connection checks the
current directories, not a renamed backup.

`/lux/disconnect` ends this conversation's connection and turns off automatic
connection for this checkout and terminal profile. Other live conversations
stay connected. Use `/lux/connect` to reverse an explicit disconnect.

The sidebar lists this conversation's scenes. Closing a frame in Display
removes its scenes from the list without starting a turn or reading input.
The Hub sends the owner each scene's local ID and title over the negotiated
`lux.mcp-inbox.scenes` socket. With an older Hub, run `/lux/connect` after
closing a frame to refresh the list. The sidebar uses the scene ID when a
title is unavailable. Click the wake row to change
delivery. The collapsed summary shows the scene count or **idle**, plus
**wake** when enabled. Rendering the sidebar never requests Hub permissions.

**Refresh status** (`/lux/refresh`) checks permission for `ping` and `session_ls`.
It briefly shows the Display response and queued event count. A refresh
never reads an event body or starts a model turn. Use
`/lux/topic-recv` to take one event. Check its topic against the current
form before acting. A new event can arrive or a receiver can empty the
queue between the notice and the command. Older Hubs retain manual checks.

Choose **Delivery preferences** to poll once or wait up to 10, 30 or 60 seconds
when you run `/lux/topic-recv` without an argument. An explicit timeout takes
precedence. Preferences apply to this conversation for the current terminal
run. Use **Collapse sidebar** for one line. When the
sidebar is hidden, Lux appears above the prompt.

**Automatic wake starts off.** `/lux/wake-on` lets new Lux input start a
model turn in this conversation. Model charges can apply. `/lux/wake-off`
cancels pending delivery immediately. A turn already submitted may still run.
`/lux/wake` and the clickable wake row toggle the saved choice directly.

Lux saves wake and topic subscriptions for this conversation in its checkout.
Other conversations, forks and linked worktrees have separate choices. On
reconnect, Lux restores subscriptions, rechecks permissions and obtains a
fresh Hub checkpoint. No stored input is replayed. Turning wake on answers
`ask` for `ping`, `wake`, `topic_recv`, `topic_subscribe` and `session_ls`
in that conversation. These operations include reading the shared Hub roster.
Explicit `deny` rules still apply. **Delivery denied** means a permission
rule blocked delivery. Turning wake off restores the normal permission rules.
Use `/lux/topic-unsubscribe` to stop following a topic.

**Wake on · paused** means the choice is saved but there is no active grant.
`/lux/disconnect` pauses delivery until `/lux/connect`. A disabled checkout
must be enabled again. **Delivery retrying** means restoration is pending.
**Delivery saving** means a storage write failed. Lux retries with exponential
backoff up to 30 seconds. Restarting before a save succeeds may bring back
the older setting. Older Hubs support manual receive only.

Wake applies to new input after you enable it. It never replays a queued
event from before consent. Use `/lux/topic-recv` for earlier input. One
turn handles a burst: check each topic and stop at an empty inbox or 32
events. If input remains, use manual receive.

Lux checks the owner, permissions and queue depth before submitting a fixed
message. The message carries no answers. A busy session can defer delivery
for up to five minutes. After an interruption, denial or uncertain delivery,
use `/lux/refresh` and `/lux/topic-recv` to check for remaining input.

- `/lux` and `/lux/status` report the checkout and display preference.
- `/lux/enable` and `/lux/disable` default to `local`. Use `project` only
  for a deliberate change to shared checkout policy. Local markers must be
  ignored by Git. The same checkout markers apply to Claude Code. OpenCode
  leaves Claude's permission files and guides alone.
- `/lux/ping` checks the Display. Type `/lux/` for completion. The 28 native
  operations run without a model turn. OpenCode saves a short result for
  the conversation. Escape cancels a pending `/lux/topic-recv 60`.
- Try `/lux/scene-show report [{"kind":"text","id":"msg","content":"Build ready"}]`,
  then `/lux/scene-inspect report` and `/lux/scene-clear report`.
  `/lux/display-screenshot` previews the whole Display as grayscale text,
  wherever the Display runs. The typed command records only a short text
  result; the model receives the picture when it calls the tool itself.
- Skills such as `/lux/scene-dashboard` and `/lux/scene-form` start a model
  turn with the skill instructions and your request. Claude Code keeps its
  `/lux:` names. Regenerate the package from `plugin/commands` and
  `plugin/skills` with `npm run commands` and `npm run skills`.
- OpenCode checks the `lux` permission against the operation name, such as
  `scene_ls`, or an activation request such as `enablement enable local`.
  Screenshots need no permission: the plugin answers an ask for
  `display_screenshot` with allow. A deny rule for it still blocks it. Today a
  screenshot captures the **whole** Display, including other conversations'
  frames. The roster, scene list and menu list describe the shared Hub. Reserve
  those permissions for conversations allowed to see that information.

For a temporary form, specify `frame_lifetime: "owned"`. Closing the
conversation ends its Hub session. The Hub removes its owned frames after a
grace period (five minutes by default). A `detached` frame, the default,
stays visible until it is ended or expires. With `frame_end_action: "owner"`,
closing an owned frame removes it and `topic_recv` returns a `lux.frame` event.
Use `menu_set` and `topic_recv` for agent menus. Callback and service
registration require a service application.

Forking creates an independent owner. Archive, delete, move or plugin
shutdown releases the old owner. Restore and reconnect start fresh. A
connection failure can lose queued input. Check what remains before retrying
a write. Verify any interrupted form before showing it again. Restoring a topic
cannot recreate its old inbox, scenes or a previous submission. An abrupt crash can leave a lease
until the Hub expires it. A conversation ID is a routing value; the plugin
assumes a trusted local OpenCode service and Hub.

## How the plugin fits together

OpenCode runs the server plugin and the terminal plugin in different processes.
The server owns connections. The terminal renders the current conversation's
state and sends commands through the typed RPC interface.

| Starting point | Responsibility |
| --- | --- |
| `src/index.ts`, `src/bridge.ts`, `src/stdio.mjs` | Bind host services, carry MCP requests over a private socket and cancel abandoned calls. |
| `src/sessions.ts`, `src/checkout.ts`, `src/permission.ts` | Verify the project, check permission and retire the correct owner when the checkout or conversation changes. |
| `src/hub.ts`, `src/listener.ts`, `src/notices.ts` | Pair the HTTP session with the WebSocket. Separate readiness from event consumption. |
| `src/wake.ts` | Check consent, the Hub revision, pending input and the host's idle state before admitting a turn. |
| `src/rpc.ts`, `src/manager.ts` | Validate terminal commands, filter shared results and record a summary without repeating the command. |
| `src/tui.ts`, `src/panel.ts`, `src/controls.ts` | Render the visible owner's controls. Ignore late replies after a conversation switch. |

For a new operation, start with the Hub contract. Keep host-specific parsing
in `arguments.ts`. Add a success case and a refusal case, then exercise the
installed command. Use `npm run commands` or `npm run skills` for generated
source. The [host catalog](../catalog.json) records the separate published
roots, inputs and test paths. Nothing in the installed plugin imports a
sibling checkout.

## Local quality checks

Run `make check-plugins` from the repository root. It reinstalls locked
development dependencies, checks the generators, runs Prettier in check mode,
compiles against the actual SDK declarations, runs typed ESLint, verifies the
tarball and runs unit tests under coverage. The same target runs in `make
check` and GitHub's required `lint` job. It needs Node, npm, Git and tar;
it uses no live model, mailbox or Lux Display.

Use `make format-plugins` to format hand-written TypeScript and JavaScript.
Document exported contracts with JSDoc, including ownership, cancellation and
failure behavior where relevant. Inside this package, run `npm run typecheck`,
`npm run lint`, `npm test` or `npm run coverage` to focus on a single check.

The compiler includes the host fixtures, installer tests and the standalone
doctor probe. OpenTUI is a development dependency for its declarations. Its
native Node engine requirement can produce a warning on Node 22; the renderer
runs inside OpenCode. The wheel omits optional peers and development tools.

`coverage-baseline.json` records minimum package-wide percentages. The V8
report includes every hand-written runtime module in `src/`, including the
stdio child. Only the two byte-checked generated files are excluded. An
unexercised module, missing file, empty suite or drop in any measured metric
fails the gate. Inspect the uncovered lines and add behavior tests. Raise
the baseline with a demonstrated improvement; do not lower it to pass CI.
The standalone doctor is exercised by separate process tests.

## Installed evidence

The core workflow is to show, inspect and clear a scene. The complete native
workflow adds editing, forms, menus, subscriptions, user controls, delivery
and recovery. Tier 3 applies to **OpenCode 2.6.4 on local Linux** with a
trusted single-user server, Lux 0.38.0 and Node 22.23.2. Both manual receive
and optional idle wake passed. The local wheel built from `f12aad198` carries
`opencode.zip` SHA-256
`78d391e75ec5ca64da8c278f33185e841c1db28966b9724d68dbd82a80d10c42`.
The results below cover this artifact. Desktop, cloud, other versions and
a published release remain unverified. The installed tests use a controlled
model provider and real OpenCode, Hub and Display processes.

| Standard | Target | Implementation | Passing evidence | Limits |
| --- | --- | --- | --- | --- |
| HOST-1 | Identify artifact | Wheel and catalog | Inventory checked entry points and dependencies | Local build |
| HOST-2 | Stable source | `plugins/opencode` builds `opencode.zip` | Installed bundle loaded | Claude keeps `plugin/` |
| HOST-3 | Upgrade | Stable discovery link | `install.sh` preserved OpenCode settings and connection across two builds; reinstall preserved wake | Private services; service manager calls simulated |
| HOST-4 | Independent choices | Enable, connect and wake controls | Terminal disabled, enabled, connected and toggled wake separately | Disabled checkouts refuse access |
| HOST-5 | Owner isolation | Host session metadata and verified checkout | Two conversations reused names; only the owner received Submit. Unit tests rejected missing metadata and spoofed arguments | Bare HTTP failed isolation and is unsupported |
| HOST-6 | Safe retirement | Per-run owner and Hub lease | Fork, archive, restore, move, delete and crash tests preserved peers | Detached frames persist |
| HOST-7 | Shared operations | Commands and tools call the Hub | Native test edited one shared scene and recorded one result without a turn | Skills use a model |
| HOST-8 | Current sidebar | Hub notices and refresh | Display close cleared the sidebar without a turn; terminal resized and collapsed | No inbox contents shown |
| HOST-9 | Private input | Manual receive or idle wake | Submit, tree, document and menu notified only the owner in manual mode | No next-prompt mode |
| HOST-10 | Bounded automatic turns | Explicit consent and fresh checkpoint | Submit, document and menu each resumed once. Unit tests covered busy, revoked and uncertain submissions | Explicit denies apply; model charges possible |
| HOST-11 | Comparable evidence | Installed CLI and terminal | Four skills painted scenes; all twelve loaded in main and linked worktrees | No signed-in provider claim |
| HOST-12 | Coexistence | Scoped scene and menu teardown | Direct and Code Mode runs preserved a Claude Code 2.1.358 peer; offline recovery restored subscriptions and respected off | No account pairing, remote users or applet service registration |
| HOST-13 | Quality | Locked dependencies and `make check` | 169 plugin tests, 98.10% lines; 17 CI checks passed on [delivery](https://github.com/punt-labs/lux/pull/776) | Forced disconnects logged transport cleanup errors |
| HOST-14 | Cumulative tiers | Guided, integrated and native workflows | Clean install, isolation, manual input, automatic turns, upgrade, reload and restart passed | Only the environment above |
| HOST-15 | Independent diagnosis | [Doctor](../../docs/opencode-doctor.md) | 18 live checks passed; probe fixtures rejected drift and CLI returned JSON | Active owner and wake require conversation context |

## Verify in installed hosts

See [contributor instructions](../../CONTRIBUTING.md#opencode-installer-acceptance)
for the isolated `install.sh` checks. They use local wheels, a scripted model,
real OpenCode sessions and a private Hub and Display. They intercept service
registration and restart requests to protect the desktop running the tests.

To run Claude Code itself as the third participant, use
`npm run test:installed -- --claude`. This optional check runs the CLI in
bare mode with a disposable home, a scripted loopback model provider and
an explicit Lux MCP configuration. It uses no personal API key or account.

For the native terminal and lifecycle check, start a private stack with
`uv run --extra display python -m tools.demo_stack start` at the repo root.
Set `LUX_OPENCODE_URL` to its printed Hub URL with `/mcp` appended. From
this directory run `npm run test:native` and `npm run test:policy`. This also
tests permission refusals with and without feedback. Stop the stack from
the root with `uv run --extra display python -m tools.demo_stack stop`.

`npm run test:recovery` starts its own short-lived private Hub. It parks a
real receive, interrupts it, checks idle lease renewal, restarts the Hub
with a pending form, reloads OpenCode and checks cleanup after a host crash.
No model account is needed.
