# Lux Reference

Every command, slash command, MCP tool, and element kind, for when you know
what you want. Most of the time you just ask your agent or use the Projects
menu; the [user guide](user-guide.md) explains that and how Lux works.

## Set Up and Check Lux

| Slash | Shell | What it does |
|---|---|---|
| `/lux`, `/lux:status` | `lux status` | Shows whether Lux is on for this checkout and whether the window is running. |
| `/lux enable [local\|project]` | `lux enable [--scope local\|project]` | Turns Lux on for this checkout (`local`, the default) or for everyone in the repository (`project`), and grants its [permission rules](user-guide.md#permission-rules). |
| `/lux disable [local\|project]` | `lux disable [--scope local\|project]` | Turns Lux off in that scope. |
| --- | `lux display mode on\|off --repo <path>` | Turns your own display preference on or off. Changes nothing for the repository and starts or stops no service. |
| --- | `lux doctor [--host claude\|opencode\|pi\|both\|none]` | Checks the local installation and the selected host. Defaults to Claude Code; `both` checks Claude Code and OpenCode, and `none` skips host checks. Exits 1 if any required check fails, including required host checks. |
| --- | `sh install.sh --plugins opencode`, `lux uninstall --plugins opencode` | Install or upgrade Lux for OpenCode, or remove its managed registration. See [host selection](setup-one-host.md#opencode). |
| --- | `lux version` | Prints the version. |

<details>
<summary>More enable and disable options</summary>

| Shell | What it does |
|---|---|
| `lux enable --refresh` | Replaces the Lux guide deposited in the checkout with the current one. |
| `lux disable --scope project --opt-out` | Records that the repository opts out of Lux for everyone. |
| `lux enable --scope project --clear-opt-out` | Removes that opt-out. |

</details>

## Ask for a View

Describe what you want in plain words. The agent gathers the data, lays it out,
and sends it to Lux.

| Slash | What it does |
|---|---|
| `/lux:scene-list <request>` | Shows a list you search as you type, with no Enter needed, for example `/lux:scene-list the Python files under src`. |
| `/lux:scene-data-explorer <request>` | Builds a table you can search and filter, with a detail panel, for example `/lux:scene-data-explorer the largest files in this repo`. |
| `/lux:scene-table <request>` | Shows a plain data grid with right-aligned numbers, coloured text or cells, and set column widths, for example `/lux:scene-table scores with failures in red`. |
| `/lux:scene-chart <request>` | Draws a line, scatter or bar chart, static or interactive, for example `/lux:scene-chart tests per suite as a bar chart`. |
| `/lux:scene-dashboard <request>` | Builds a row of metric cards, plus a chart and a table when you ask for them, in one scene, for example `/lux:scene-dashboard open issues by week`. |
| `/lux:scene-tree <request>` | Shows hierarchical data as a tree with coloured nodes, and reports which node you click, for example `/lux:scene-tree test results by suite`. |
| `/lux:files-open <path>` | Opens a file or folder on disk in Files, for example `/lux:files-open docs/user-guide.md#terminals`. |
| `/lux:scene-files <request>` | Builds a file tree the agent answers itself, for when Files is not running or you want only chosen files listed. |
| `/lux:scene-markdown <request>` | Shows a formatted document and reports which link you click, for example `/lux:scene-markdown your plan for this change`. |
| `/lux:scene-log <request>` | Shows a log coloured by level, filtered as you type, that follows the newest line, for example `/lux:scene-log the hub log`. |
| `/lux:scene-progress <request>` | Shows a progress bar for a long task and updates it as each step finishes, for example `/lux:scene-progress the test run`. |
| `/lux:scene-form <request>` | Asks you to fill in a form and reads back the answers, for example `/lux:scene-form release settings`. |
| `/lux:scene-three-in-a-row` | Plays three in a row with you on a board you click. Saying "let's play tic-tac-toe" works too. The agent picks its own moves, which take several seconds each. |

You can also just ask: "show that as a chart in Lux" works without a slash
command.

## See What Is on Screen

| Slash | Shell | What it does |
|---|---|---|
| `/lux:scene-ls` | `lux scene ls` | Lists scenes and frames available to you in your current Room. |
| `/lux:frame-ls` | `lux frame ls` | Lists the current Room's frames, including minimized output, with read-only IDs and publisher details. |
| --- | `lux frame inspect <id>` | Reads a frame's ordered scenes and public values as JSON. See [Read a Room](#read-a-room). |
| `/lux:scene-inspect <scene>` | `lux scene inspect <scene> [--geometry]` | Shows the element tree of a scene; with `--geometry` (or `want_geometry=true`), also where each element was painted. |
| `/lux:display-screenshot` | `lux display screenshot` | Captures your assigned Room, even when another Room is visible. An agent gets the picture itself; the command saves a PNG on the machine where you run it and prints its path. |
| `/lux:event-ls [count]` | `lux event ls [--count <n>]` | Unavailable: recent clicks and value changes have no Room attribution. Use `lux display state` to check your widgets. |
| `/lux:error-ls [count]` | `lux error ls [--count <n>]` | Unavailable: Display errors and warnings have no Room attribution. Check the failing command's own diagnostic. |
| `/lux:menu-ls` | `lux menu ls` | The global menu inventory is unavailable to clients. Inspect the menu bar in the Display. |
| `/lux:session-ls` | `lux session ls` | The global session inventory is unavailable. Use `lux session room` for Room participants. |
| `/lux:display-info` | `lux display info` | Shows the window's backend, size, frame rate, process, and uptime. |
| `/lux:ping` | `lux ping` | Measures the round trip to the window. |
| --- | `lux display perf` | Shows frame times, slow frames, and frames per second for the last minute. **Help ▸ Display performance** shows the [same figures](user-guide.md#display-performance). |
| --- | --- | **Help ▸ Hub connections** lists [Hubs, Rooms and their contents](user-guide.md#hub-connections) in the Display. |

<details>
<summary>More display readings</summary>

| Shell | What it does |
|---|---|
| `lux display theme` | Shows the active theme and the available ones. You choose the theme from the window's menu. |
| `lux display window` | Shows the window settings: opacity, font scale, decoration, idle frame rate. |
| `lux display state` | Shows the widget and frame state the window holds for your scenes. |
| `lux display link` | Shows the link state and Hub identity, and the retry delay if disconnected. |
| `lux display mode [on\|off] --repo <path>` | Shows or sets whether Lux display mode is on for a project. |
| `lux session inspect <connection>` | Global session details are unavailable. Use `lux session room` for membership and `lux frame ls` for publisher details. |

</details>

## Read a Room

From a Lux terminal in the Room, run `lux frame ls`. Copy the `frame_id` of
the panel you want, then run `lux frame inspect ID`. Both commands print JSON.
If two panels have the same title, use `provenance` to distinguish their
publishers. The ID lasts for one showing. List again after a panel closes
and reopens, even if its title is unchanged.

| Client | List | Inspect |
|---|---|---|
| MCP | `frame_ls()` | `frame_inspect(frame_id)` |
| REST | `GET /frames` | `GET /frames/{frame_id}` |
| Python | `await client.frame.ls()` | `await client.frame.inspect(frame_id)` |

REST callers supply the usual `X-Lux-Client-*` headers. Lux clients in a
terminal pass its origin automatically. The Hub resolves the caller's Room;
these reads take no Room argument. `GET /display/frames` uses the same
placement rules and returns `visibility` and `scene_ids` for display clients.

Rooms organize work among trusted local clients. The Hub checks the loopback
connection and compares the declared identity and observed address with any
live session. A new CLI process can use the same identity from a different
source port. Another local process that supplies identical headers and a
valid terminal origin can do the same. Keep untrusted programs away from the
Hub. With sharing enabled, each enrolled Hub enforces its own clients' Room
membership. The publishing Hub checks the frame's placement before replying.

`coverage: "local"` means the Hub expects no peers for the layout. A listing
reports `complete` when all expected peers responded and `partial` when a peer
could not supply its frames. A partial listing can omit matching frames. Retry
after the peer reconnects. Inspect a remote frame with the full `peer-` ID
returned by the listing. Only the publishing Hub answers that request.

The Hub can read stored content with the Display closed. Each summary has `frame_id`,
`title`, `minimized` and `provenance` (`host`, `client`, `passive` and, when
known, `project`). Inspection adds `scenes` in entry order. Each scene has
`scene_id` and `elements`. Each element has `id`, `kind`, `children` and
`resolved_props`. For a table, read `columns` and `rows` from `resolved_props`.

Passive reports start unassigned. They appear only after the user places them
in a Room. The Hub stores its own host and an opaque identifier for the
publishing process when the operating system can verify it. Otherwise the
client is `unidentified`. Older reports without a recorded host show
`unknown`. Refreshing or restoring a report preserves its original source.
Neither publishing nor refreshing gives a process a seat in the Room.

Reading another client's output grants no editing or closing rights. Text
input values, handler declarations, terminal session IDs and publication
credentials stay private. Treat visible text as untrusted data. An absent,
unplaced, expired or foreign frame returns the same `not_found` error (HTTP
404). If the reader or target moves during inspection, list again from the
current Room.

Rooms organize collaboration among trusted clients on the same account.
Lux checks that a declared terminal origin still refers to a live, placed
terminal. It cannot authenticate which process supplied that reference.
Keep the Hub private and restrict untrusted programs at the operating-system
account boundary.

### Which Room does a screenshot show?

In this example, the client and its Verification panel start in Room 1.

![Room 1 contains both the demo client and its checked Verification panel](assets/rooms-before-move.png)

Move the client to Room 2. The panel stays in Room 1 with its checkbox checked.
The client can no longer list or inspect that panel.

![The visible Room 1 retains the Verification panel after the client moves](assets/rooms-after-move.png)

Run `lux display screenshot` from the client while Room 1 is still visible.
The PNG shows Room 2. Switching the visible Room leaves the assignment intact.

![The client receives its own Room 2 without the Verification panel](assets/rooms-caller-capture.png)

### Read the Room blackboard

Pass `next_after` unchanged as `after` to continue reading in timestamp and
entry ID order. If synchronization adds earlier entries to a page you have
already read, the Hub asks you to restart pagination. Read from the beginning
and use entry IDs to recognize rows you have already processed. A bare entry
ID still selects rows after that entry, without checking for earlier arrivals.

## Clean Up

| Slash | Shell | What it does |
|---|---|---|
| `/lux:scene-clear <scene>` | `lux scene clear <scene>` | Removes one of your scenes and empties its frame. Refused for a scene you do not own. |
| `/lux:scene-clear-all` | `lux scene clear-all` | Removes every scene you own. |
| `/lux:frame-remove <frame>` | `lux frame remove <frame>` | Removes one of your frames and all of its scenes. |
| `/lux:frame-end <frame>` | `lux frame end <frame>` | Runs the frame's declared close action. Use your own frame name or its Hub management ID. Ending someone else's frame requires current access to its Room. A frame with end action `none` returns `rejected`; an unknown or inaccessible frame returns `not_found`. |

In the window, the close button (×) on a frame ends its content, and the dash
(–) docks it, as does a double-click on a floating frame's title bar.

In a Python SDK close handler, use `client.frame.remove(frame_id)` or
`client.scene.clear(scene_id)` for the window being closed. The Hub checks
that the window still belongs to that opening. It refuses cleanup of a
replacement window and refuses `client.scene.clear_all()` inside the handler.

On the same listener, menu clicks for that window wait behind its pending
close and run in arrival order. If the listener disconnects while a click
is waiting, the SDK logs the cancellation count. Click again after reconnecting;
the SDK never replays the cancelled click.

## Run the Services

Each machine runs a Hub (`luxd-hub`). A machine that shows the
window also runs the window service, and the terminal service runs shells. The
installer sets up the Hub and Display and also manages the Files service. Each service is
registered with launchd on macOS or systemd on Linux, starts at login, and
restarts after a crash.

**Restore Room databases offline.** Run `lux hub stop` and confirm the Hub
is stopped with `lux hub status` before replacing `room-board.db` or
`publications.db`. Use a consistent SQLite backup. Keep the Hub state directory
under your account's control (mode `0700`) and use regular files (mode `0600`).
Run `lux hub start` after the restore. Replacing live database files can lose
writes or invalidate SQLite locks.

<details>
<summary>Background service (lux hub)</summary>

| Shell | What it does |
|---|---|
| `lux hub install`, `uninstall` | Registers and starts the Hub, or removes it. |
| `lux hub start`, `stop` | Starts or stops the Hub; stop keeps the registration. |
| `lux hub restart` | Restarts the Hub and returns once the new one answers. |
| `lux hub status` | Shows whether the Hub runs, its port, and its session count. |
| `lux hub doctor [--fix]` | Finds old registrations and port conflicts; `--fix` repairs them. |

</details>

<details>
<summary>Window (lux display)</summary>

| Shell | What it does |
|---|---|
| `lux display install`, `uninstall` | Registers and starts the window, or removes it. On a Mac this also adds or removes `Lux.app` in the `Applications` folder of your home folder. |
| `lux display start`, `stop` | Starts or stops the window; stop keeps the registration. |
| `lux display restart` | Restarts the window and returns once the new one has answered the background service and stayed up for three seconds. [Service lifecycle internals](service-lifecycle.md) describe the checks. |
| `lux display status` | Shows the window service state and process. |
| `lux display doctor [--fix]` | Finds old registrations and port conflicts; `--fix` repairs them. |
| `lux display serve` | Runs the window in the foreground instead of as a service. |

</details>

<details>
<summary>Terminals (lux terminal)</summary>

| Shell | What it does |
|---|---|
| `lux terminal install` | Registers and starts the terminal service, which adds **New terminal** to the menu. |
| `lux terminal uninstall` | Stops the service, ending its shells, and removes it. |
| `lux terminal restart` | Moves the service to the installed version, keeping its shells. Says which it kept, or why it could not. |
| `lux terminal restart --end-programs` | Restarts the service and ends its shells. |
| `lux terminal status` | Says whether the service runs, how many terminals it holds and how many have a frame in Lux. Starts nothing. |

</details>

<details>
<summary>Files (lux-files)</summary>

| Shell | What it does |
|---|---|
| `lux-files open <path>` | Opens a file or folder in Files. End a markdown path with `#heading` to start there, or a text file's path with `:12` to start at that line. |
| `lux-files install` | Starts the file browser now and at login, and turns it back on after an uninstall. |
| `lux-files uninstall` | Stops it, removes its menu entries and frames, and keeps it off when Lux is upgraded. |
| `lux-files restart` | Moves a running Files to the installed version. Never starts a stopped one. Files registers its menu entries again and resumes frames the Hub kept. Click an entry to reopen a removed frame. |
| `lux-files status` | Says whether Files is running, stopped or uninstalled, and how many repositories it knows. |

</details>

## For Agents and Programs

Agents call MCP tools at the Hub's endpoint, `http://127.0.0.1:8430/mcp`; the
plugin connects Claude Code to it. Programs and scripts reach the same
operations with `lux` commands or the [Python library](library.md).

The Hub also serves REST on the same address. Open
`http://127.0.0.1:8430/docs` on a running local Hub to browse the routes, or
read `/openapi.json` for the schema. For example, `POST /files/open` takes a
`path` and requires an identified caller. Python programs can use
`client.files.open(path)` instead of building the request and identity headers.

<details>
<summary>How lux commands take JSON and identity</summary>

- A command that takes a body reads JSON from its last argument, from
  `--from <file>`, or from standard input.
- `--json` prints the result as JSON. `-v` logs more, and `-q` prints nothing
  but JSON.
- Commands that change something accept `--kind`, `--name`, `--repo`, and
  `--agent` (or `--as kind=K,name=N,repo=R,agent=A`). These set the caller's
  identity, which labels its frames and decides what it owns.
- A failed command prints one error line and exits 1.

</details>

### Show and Change Views

| MCP tool | Shell | What it does |
|---|---|---|
| `scene_show(scene_id, elements)` | `lux scene show <scene> [<json>]` | Shows an element tree as a scene, replacing any scene with the same ID. Returns `shown:<scene>` once the background service holds it, before the window draws it. |
| `scene_table(scene_id, columns, rows)` | `lux scene table <scene> [<json>]` | Shows a searchable, filterable table with an optional detail panel. |
| `scene_update(scene_id, patches)` | `lux scene update <scene> [<json>]` | Changes or removes elements by ID. If any patch fails, none is applied. |
| `scene_clear(scene_id)`, `scene_clear_all()`, `frame_remove(frame_id)`, `frame_end(frame_id)` | see [Clean Up](#clean-up) | Remove your scenes or frames, or end a frame as its close button does. |
| `scene_inspect(scene_id, want_geometry)`, `scene_ls(want_visibility)` | see [See What Is on Screen](#see-what-is-on-screen) | Read back what you showed. |
| `scene_show`, `scene_update` as slash commands | `/lux:scene-show`, `/lux:scene-update` | The same tools, typed by hand. |
| `frame_ls()` | `lux frame ls` (slash: `/lux:frame-ls`) | Lists frames and their publishers in the current Room. |
| `frame_inspect(frame_id)` | `lux frame inspect <id>` | Reads a listed frame's public data. See [Read a Room](#read-a-room). |
| `show_outcome(nonce, number)` | --- | Reports what became of a `scene_show` whose answer you stopped waiting for: `applied`, `dropped`, or `unknown`. Asking is final: a show that arrives later is refused. |

<details>
<summary>Frames: where a scene appears and how it ends</summary>

See [Scenes, Frames, and Tabs](user-guide.md#scenes-frames-and-tabs) for what
these mean.

| `scene_show` field | What it sets |
|---|---|
| `frame_id` | Which frame the scene goes in; a new ID opens a new frame. |
| `frame_size` | The frame's initial size. |
| `frame_flags` | ImGui window flags. |
| `frame_layout` | Tabs or stacked scenes. |
| `frame_ttl_seconds` | Removes the frame after this many seconds. |
| `frame_lifetime` | `detached` (the default) or `owned`. An `owned` frame goes 5 minutes after its session ends. It needs a session that has subscribed to a topic or set a menu, or a listener connection, and is refused as `push_required` otherwise. |
| `frame_end_action` | What × (and `lux frame end`) does: `hub_remove` (the default) removes the content; `owner` tells the frame's owner, and needs `owned`: an agent's frame is removed at once and the agent gets a `lux.frame` event, while a connected program is asked to end its own content; `none` draws no × and refuses `lux frame end`. |

`scene_table` takes the same settings in one `frame`
object: `frame_id`, `frame_title`, `size`, `flags`, `layout`, `ttl_seconds`,
`lifetime`, and `end_action`. A frame's first
show fixes its lifetime and end action; a later show that declares different
ones is refused.

</details>

### Menus, Clicks, and Topics

Clicks and topic events wait in a queue until the agent reads them. An
identified agent session can own menu entries with `menu_set`. Registering
a callback or a service requires a persistent listener; see
[Sessions, Applets, and the Projects Menu](user-guide.md#sessions-applets-and-the-projects-menu).

| MCP tool | Shell | Slash | What it does |
|---|---|---|---|
| `menu_set(menus)` | `lux menu set [<json>]` | `/lux:menu-set <menus-json>` | Replaces your menus on the menu bar. An item with a `frame_id` raises that frame; an item without one sends a `lux.menu` event to `topic_recv`. |
| `topic_subscribe(topic)` | --- | `/lux:topic-subscribe <topic>` | Subscribes this session to an app topic; events queue for it. |
| `topic_unsubscribe(topic)` | --- | `/lux:topic-unsubscribe <topic>` | Stops the subscription. |
| `topic_publish(topic, payload)` | --- | `/lux:topic-publish <topic> [<json>]` | Sends an event to every subscriber of the topic. |
| `topic_recv(timeout_seconds)` | --- | `/lux:topic-recv` | Takes the next queued event; returns `event:<topic>:<payload>` or `none`. `lux.menu` (a menu click) and `lux.frame` (the user closed your window) need no subscription. `timeout_seconds` (0 to 60, default 0) waits that long for an event. |
| `callback_register(callback_id, label)` | `lux callback register <id> <label>` | `/lux:callback-register <id> <label>` | Registers a menu entry your connection receives clicks on. Refused (`push_required`) without a listener connection, so a one-shot command is always refused. |
| `callback_unregister(callback_id)` | `lux callback unregister <id>` | — | Removes a menu entry your connection registered. Succeeds when there is no such entry. A click already on its way is still delivered. |
| `callback_pending()` | --- | `/lux:callback-pending` | Shows clicks waiting for this session, without consuming them. |
| `service_register(service)` | `lux service register <service>` | `/lux:service-register <service>` | Registers a service your connection serves. Refused without a listener connection. |
| `service_ls()` | `lux service ls` | `/lux:service-ls` | Lists which hosts serve which services. |
| `terminal_launcher_add(name, command, cwd, host)` | `lux terminal launcher add <name> <command>` | — | Adds a program to the Terminals menu until the terminal daemon stops. Refused unless `terminals.toml` sets `allow_runtime_launchers = true`. |
| `terminal_launcher_ls(host)` | `lux terminal launcher ls` | — | Lists a machine's launchers and any problems in its `terminals.toml`. |
| `terminal_launcher_remove(name, host)` | `lux terminal launcher remove <name>` | — | Removes a launcher that was added with `add`. |
| `session_identify(kind, name, repo, agent)` | `lux session identify` | `/lux:session-identify <kind> <name>` | Declares who this session is, so its frames are labeled. |

### Reading State

These tools return what the matching commands in
[See What Is on Screen](#see-what-is-on-screen) print: `display_info(part)` (`meta`, `window`, `theme`, `state`, `link`, or
`mode` with `repo`), `display_screenshot`,
`event_ls(count)`, `error_ls(count)`, `session_ls`, `menu_ls`, and `ping`.

In a Room, `session_ls(own_only=true)` returns your own connection's
subscriptions and inbox depth. It omits scene names and other connections.
OpenCode uses this read for the topic picker, queue display and wake checks.
The global inventory remains unavailable.

| MCP tool | What it does |
|---|---|
| `files_open(path)` | Opens a file or folder in Files for an identified session. Accepts the same heading and line suffixes as `lux-files open`. |
| `status(repo)` | Takes an absolute checkout path and reports its Lux integration and personal display preference. Unlike `lux status`, it takes the target checkout as an MCP argument. |
| `enablement(repo, action, scope)` | Enables or disables integration for an absolute checkout path. Scope defaults to `local`; `project` changes the team's policy. Also accepts the applicable refresh and opt-out flags and an integration selector. |

### Element Kinds

| Category | Kinds |
|---|---|
| Display | `text`, `button` (optional fixed dimensions on standard buttons; arrow and small variants auto-size), `image`, `separator` |
| Interactive | `slider`, `checkbox`, `combo`, `input_text`, `input_number`, `radio`, `color_picker` (alpha, picker modes) |
| Lists | `selectable`, `tree` |
| Data | `table`, `plot`, `progress`, `spinner`, `markdown`, `log` (levelled lines, clipped, filterable, appendable, follows the newest) |
| Canvas | `draw` (line, rect, circle, triangle, polyline, text, bezier; optional named click regions) |
| Layout | `group`, `tab_bar`, `collapsing_header`, `window`, `modal`, `dialog` (confirmation dialog whose buttons run handlers in the background service) |
| Terminal | `terminal` (attaches to a shell the terminal service already holds) |

Every element with an `id` accepts an optional `tooltip`, shown on hover.
Windows, tab bars, groups, and collapsing headers can hold nested elements.
The Hub limits each element's JSON nesting depth to 48, counting objects and
arrays rather than container widgets.

### Example Tool Calls

<details>
<summary>Size a button or select part of a drawing</summary>

Standard buttons accept `width` and `height` independently, in whole logical
pixels from 1 to 16384. A missing dimension fits the label. A patch setting
that dimension to `null` restores automatic sizing. A logical pixel is one
pixel at scale 1: Lux enlarges sized buttons and drawings with the user's text size and screen scale.

A `draw` element accepts up to 256 `regions`. Each has a unique `id` of 1 to
128 printable characters, not all whitespace, and two `[x, y]` points:
`min` (inclusive) and `max` (exclusive), relative to the top left of the
canvas. Rectangles must fit within the canvas, measure at least one logical
pixel on each axis and not overlap. A drawing with regions is refused unless
it has a `click` handler or a `pick_mark`. The handler receives a
`value_changed` event with the region ID as its `value`. With `marks` and
`pick_mark`, a click also leaves a mark on the region at once, and the drawing
takes no more clicks until the agent sets `marked`. See the
[interactive canvas example](../plugin/skills/elements/SKILL.md#canvas-element).

</details>

<details>
<summary>Show text and a button</summary>

```json
{"tool": "scene_show", "input": {
  "scene_id": "hello",
  "elements": [
    {"kind": "text", "id": "t1", "content": "Hello from the agent"},
    {"kind": "button", "id": "b1", "label": "Click me"}
  ]
}}
```

The call returns `"shown:hello"` as soon as the background service holds the
scene. A click on the button runs its handler there; the agent does not poll.
To see recent clicks:

```json
{"tool": "event_ls", "input": {"count": 5}}
```

An element that declares `"publish": ["my.topic"]` publishes each user action
on that topic: the kind of event, the scene and element, and the element's own
fields, such as a table selection's `row_ids` and `anchor`. A session
subscribed with `topic_subscribe` reads these with `topic_recv`. The full
event shape is in [the library guide](library.md#what-a-published-event-carries).

</details>

<details>
<summary>Two windows: a slider and a chart</summary>

```json
{"tool": "scene_show", "input": {
  "scene_id": "dash",
  "elements": [
    {"kind": "window", "id": "w1", "title": "Controls", "x": 10, "y": 10,
     "children": [
       {"kind": "slider", "id": "vol", "label": "Volume", "value": 50}
     ]},
    {"kind": "window", "id": "w2", "title": "Chart", "x": 320, "y": 10,
     "children": [
       {"kind": "plot", "id": "p1", "title": "Trend",
        "series": [{"label": "y", "type": "line",
          "x": [1,2,3,4], "y": [10,20,15,25]}]}
     ]}
  ]
}}
```

</details>

<details>
<summary>Change one element</summary>

```json
{"tool": "scene_update", "input": {
  "scene_id": "dash",
  "patches": [
    {"id": "vol", "set": {"value": 75}}
  ]
}}
```

</details>

### Command Grammar

<details>
<summary>The full grammar of the lux command</summary>

`[x]` is optional, `a | b` is a choice, and `<x>` is an operand.

```text
command    ::= "lux" noun verb [global]
             | "lux" setup [global]

noun verb  ::= "scene"    ( "show" <scene> [body] | "table" <scene> [body]
                          | "update" <scene> [body]
                          | "clear" <scene> | "clear-all"
                          | "inspect" <scene> [ "--geometry" ] | "ls" )
             | "frame"    ( "remove" | "end" ) <frame>
             | "menu"     ( "set" [body] | "ls" )
             | "callback" ( "register" <id> <label> | "unregister" <id> )
             | "service"  ( "register" <service> | "ls" )
             | "session"  ( "ls" | "inspect" <connection> | "identify" )
             | "display"  ( "info" | "theme" | "window" | "state" | "perf"
                          | "link" | "screenshot"
                          | "mode" [ "on" | "off" ] "--repo" <path>
                          | lifecycle | "serve" )
             | "event"    "ls" [ "--count" <n> ]
             | "error"    "ls" [ "--count" <n> ]
             | "hub"      lifecycle
             | "terminal" ( "install" | "uninstall" | "status"
                          | "restart" [ "--end-programs" ]
                          | "launcher" launcher )

launcher   ::= ( "add" <name> <command> [ "--cwd" <path> ]
               | "ls" | "remove" <name> ) [ "--host" <host> ]

lifecycle  ::= "install" | "uninstall" | "start" | "stop" | "restart"
             | "status" | "doctor" [ "--fix" ]

setup      ::= "enable" [ "--scope" scope ] [ "--refresh" ] [ "--clear-opt-out" ]
             | "disable" [ "--scope" scope ] [ "--opt-out" ]
             | "status" | "doctor" [ "--host" ( "claude" | "opencode" | "pi" | "both" | "none" ) ]
             | "install" | "uninstall" | "version"
             | "ping" [ "--timeout" <seconds> ]

body       ::= <json> | "--from" <file>          ; or JSON on stdin
scope      ::= "local" | "project"
global     ::= [ "--json" ] [ "-v" | "-q" ] [ identity ]
identity   ::= [ "--as" "kind=K,name=N,repo=R,agent=A" ]
               [ "--kind" kind ] [ "--name" <name> ] [ "--repo" <path> ]
               [ "--agent" <handle> ]                ; on commands that change something
kind       ::= "cli" | "mcp-session" | "applet" | "app"

MCP tool   ::= noun "_" verb                ; e.g. scene_show, frame_remove
             | "display_info"               ; one tool, part=meta|window|theme|state|link|mode
             | "files_open"
             | "enablement" | "status"
             | "show_outcome"               ; no CLI counterpart
slash      ::= "/lux:" word { "-" word } [operands]  ; e.g. scene-show, status, ping
```

</details>
