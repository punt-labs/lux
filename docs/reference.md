# Lux Command and Tool Reference

This reference has two parts.

- **For you:** the [slash commands](#slash-commands) you type in Claude Code,
  then the [`lux` commands](#setup-commands) you type in a shell, and their
  [full grammar](#command-syntax).
- **For agents and programs:** the [MCP tools](#mcp-tools) an agent calls, the
  [element kinds](#element-kinds) it describes a view with, and
  [example tool calls](#example-tool-calls) in JSON.

The [README](../README.md) gives the overview; the [user guide](user-guide.md)
covers sessions, menus, permissions, services, and terminals.

## Slash Commands

You type a slash command in Claude Code to ask the agent for something. Most
call one MCP tool with the operands you give. The three skills take a request
in plain words instead: the agent gathers the data, lays it out, and calls the
tools itself.

### Setting Up

| SLASH | DOES |
|---|---|
| `/lux` | Shows whether Lux is on for this checkout and whether your display preference is on. |
| `/lux enable [local\|project]` | Turns Lux on for this checkout (`local`, the default) or for everyone in the repository (`project`). |
| `/lux disable [local\|project]` | Turns Lux off in that scope. |
| `/lux y`, `/lux n` | Turns your own display preference on or off. Changes nothing for the repository and starts or stops no service. |

### Asking for a View

| SLASH | DOES |
|---|---|
| `/lux:scene.beads` *(skill)* | Shows the repository's issue board: a table you can search and filter, with the selected issue's details below. |
| `/lux:scene.dashboard <request>` *(skill)* | Builds a dashboard from your request, for example `/lux:scene.dashboard test results for the last five CI runs`: charts and a summary table. |
| `/lux:scene.data-explorer <request>` *(skill)* | Builds a table you can search and filter, with a detail panel, from your request, for example `/lux:scene.data-explorer the largest files in this repo`. |

### Showing and Changing Scenes Directly

These take the JSON an MCP tool takes; they are for checking or demonstrating
a specific layout.

| SLASH | DOES |
|---|---|
| `/lux:scene.show <scene> <elements-json> [title=...] [layout=...]` | Shows the element tree as a scene, replacing any scene with that ID. |
| `/lux:scene.table <scene> <columns-json> <rows-json> [filters=...] [detail=...]` | Shows a table with optional search and filters and a detail panel. |
| `/lux:scene.update <scene> <patches-json>` | Changes or removes elements by ID without resending the scene. |
| `/lux:scene.clear <scene>` | Removes one of your scenes and empties its frame. |
| `/lux:scene.clear-all` | Removes every scene you own. |
| `/lux:frame.remove <frame>` | Removes a frame and all of its scenes. |
| `/lux:menu.set <menus-json>` | Replaces your session's own menus on the menu bar. |

### Looking at What Is Shown

| SLASH | DOES |
|---|---|
| `/lux:scene.ls` | Lists the scenes and frames the Hub holds. |
| `/lux:scene.inspect <scene> [want_geometry=true]` | Shows the element tree of a scene you own; with `want_geometry=true`, also where each element was painted. |
| `/lux:menu.ls` | Lists the menu bar and its items. |
| `/lux:session.ls` | Lists the sessions connected to the Hub. |
| `/lux:display.info` | Shows the window's backend, size, frame rate, process, and uptime. |
| `/lux:display.screenshot` | Captures the window's next frame to a PNG and gives its path, so the agent can look at it. |
| `/lux:event.ls [count]` | Lists recent clicks and value changes in the window. |
| `/lux:error.ls [count]` | Lists recent errors and warnings from the window. |
| `/lux:ping` | Measures the round trip to the window. |

### Menu Clicks and Topics

An agent cannot be interrupted, so clicks on its menu items and events on its
topics wait in a queue until it reads them.

| SLASH | DOES |
|---|---|
| `/lux:callback.pending` | Shows menu-entry clicks waiting for this session, without consuming them. |
| `/lux:topic.subscribe <topic>` | Subscribes this session to an app topic; events then queue for it. |
| `/lux:topic.unsubscribe <topic>` | Stops this session's subscription to a topic. |
| `/lux:topic.publish <topic> [<payload-json>]` | Sends an event, with an optional JSON payload, to every subscriber of the topic. |

## Setup Commands

| CLI | DOES | EXIT 0 MEANS |
|---|---|---|
| `lux enable [--scope local\|project] [--refresh] [--clear-opt-out]` | Turns Lux on for this checkout (`local`, the default) or the whole repository (`project`), and grants its [permission rules](user-guide.md#permission-rules). | performed |
| `lux disable [--scope local\|project] [--opt-out]` | Turns Lux off in that scope; `--opt-out` records a repository-wide opt-out. | performed |
| `lux status` | Shows whether Lux is on for this checkout and whether the window is running. | performed |
| `lux doctor` | Checks the installation: Python, the window packages, fonts, and the Claude Code plugin. | performed: every check passed |
| `lux install` | Installs the Claude Code plugin from the marketplace. | performed |
| `lux uninstall` | Uninstalls the Claude Code plugin. | performed |
| `lux beads [--all]` | Shows the repository's beads issue board with no agent involved; `--all` includes closed issues. | performed |
| `lux version` | Prints the version. | performed |

The topic tools (`topic_subscribe`, `topic_unsubscribe`, `topic_publish`,
`topic_recv`) and `callback_pending` are MCP-only and have no command.

## Service Commands

Each machine runs the background service (`luxd`) and, if it shows a window,
the window service. The terminal service runs the shells.

| CLI | DOES | EXIT 0 MEANS |
|---|---|---|
| `lux hub install` | Registers and starts `luxd` with launchd (macOS) or systemd (Linux). | performed |
| `lux hub uninstall` | Removes the `luxd` registration. | performed |
| `lux hub start` | Starts `luxd`, or reports that it is already running. | performed |
| `lux hub stop` | Stops `luxd`; the registration stays. | performed |
| `lux hub restart` | Restarts `luxd` through the service manager. | performed: the new `luxd` is answering |
| `lux hub status` | Shows whether `luxd` runs, its port, and its session count. | performed |
| `lux hub doctor [--fix]` | Finds old registrations and port conflicts; `--fix` repairs them. | performed |
| `lux display install` | Registers and starts the window as a service that starts at login and restarts after a crash. | performed |
| `lux display uninstall` | Removes the window's registration. | performed |
| `lux display start` | Starts the window, or reports that it is already running. | performed |
| `lux display stop` | Stops the window; the registration stays. | performed |
| `lux display restart` | Restarts the window through the service manager. | performed: the new window answered the Hub and stayed up for three seconds |
| `lux display status` | Shows the window service state and process. | performed |
| `lux display doctor [--fix]` | Finds old registrations and port conflicts; `--fix` repairs them. | performed |
| `lux display serve` | Runs the window in the foreground. | the window closed normally |
| `lux terminal install` | Registers and starts the terminal service, which adds **New terminal** to the menu. | performed |
| `lux terminal uninstall` | Stops the terminal service, ending its shells, and removes its registration. | performed |
| `lux terminal restart` | Restarts the terminal service, ending its shells. | performed |
| `lux terminal status` | Shows the terminal service state without starting anything. | performed |

## Session and Display Commands

These read state; the user sets the theme and window settings from the menu.

| CLI | DOES | EXIT 0 MEANS |
|---|---|---|
| `lux session ls` | Lists the sessions connected to the Hub. | performed |
| `lux session inspect <connection>` | Shows one session, by the connection ID `session ls` prints. | performed |
| `lux session identify` | Declares your identity (`--kind`, `--name`, `--repo`, `--agent`) for this connection. | performed |
| `lux display info` | Shows the window's backend, size, frame rate, process, and uptime. | performed |
| `lux display theme` | Shows the active theme and the available themes. | performed |
| `lux display window` | Shows the window settings: opacity, font scale, decoration, idle frame rate. | performed |
| `lux display state` | Shows widget and frame state for the scenes you own, as the window holds it. | performed |
| `lux display perf` | Shows frame times, slow frames, and frames per second for the last minute. | performed |
| `lux display link` | Shows whether a window is connected and, if not, how much content the Hub is holding. | performed |
| `lux display mode [on\|off] --repo <path>` | Shows or sets whether Lux display mode is on for a project. | performed |
| `lux display screenshot` | Captures the next painted frame to a PNG and prints its path on the window's machine. | performed: file written |
| `lux event ls [--count <n>]` | Lists recent clicks and value changes (default 50, at most 200). | performed |
| `lux error ls [--count <n>]` | Lists recent errors and warnings (default 20, at most 100). | performed |
| `lux ping [--timeout <s>]` | Measures the round trip to the window through the Hub. | performed |

## Scene Commands

A scene is one tab of content in a frame. A caller changes only the scenes it
owns. Commands that take a JSON body read it from the argument, from
`--from <file>`, or from standard input.

| CLI | DOES | EXIT 0 MEANS |
|---|---|---|
| `lux scene show <scene> [<json>]` | Shows an element tree as a scene, replacing any scene with the same ID. The body sets the elements, the title, and the frame. | accepted: the Hub holds the scene; the window draws it when connected |
| `lux scene table <scene> [<json>]` | Shows a searchable, filterable table with an optional detail panel. | accepted: the Hub holds the scene |
| `lux scene dashboard <scene> [<json>]` | Shows charts and a summary table. | accepted: the Hub holds the scene |
| `lux scene update <scene> [<json>]` | Changes or removes elements by ID, from a `{"patches": [...]}` body. Refused if any patch fails; none is applied. | performed on the Hub |
| `lux scene clear <scene>` | Removes one of your scenes. Refused for an unknown scene or one you do not own. | performed |
| `lux scene clear-all` | Removes every scene you own. | performed |
| `lux scene inspect <scene> [--geometry]` | Prints the element tree of a scene you own; `--geometry` adds where each element was painted. | performed |
| `lux scene ls` | Lists the scenes and frames you can see. | performed |

## Frame, Menu, and Callback Commands

| CLI | DOES | EXIT 0 MEANS |
|---|---|---|
| `lux frame remove <frame>` | Removes one of your frames and its scenes. Refused for an unknown, foreign, or malformed frame ID. | performed |
| `lux menu set [<json>]` | Replaces your menus on the menu bar. An item with a `frame_id` raises that frame; an item without one sends a `lux.menu` event to `topic_recv`. | performed |
| `lux menu ls` | Lists the menu bar and its items. | performed |
| `lux callback register <id> <label>` | Registers a menu entry your connection receives clicks on. Refused from a one-shot command (`push_required`): only a client holding a listener connection can register. | performed |
| `lux service register <service>` | Registers a service your connection serves. Refused from a one-shot command (`push_required`). | performed |
| `lux service ls` | Lists which hosts serve which services. | performed |

## Command Syntax

The full grammar of the CLI. `[x]` is optional, `a | b` is a choice, and
`<x>` is an operand.

```text
command    ::= "lux" noun verb [global]
             | "lux" setup [global]

noun verb  ::= "scene"    ( "show" <scene> [body] | "table" <scene> [body]
                          | "dashboard" <scene> [body] | "update" <scene> [body]
                          | "clear" <scene> | "clear-all"
                          | "inspect" <scene> [ "--geometry" ] | "ls" )
             | "frame"    "remove" <frame>
             | "menu"     ( "set" [body] | "ls" )
             | "callback" "register" <id> <label>
             | "service"  ( "register" <service> | "ls" )
             | "session"  ( "ls" | "inspect" <connection> | "identify" )
             | "display"  ( "info" | "theme" | "window" | "state" | "perf"
                          | "link" | "screenshot"
                          | "mode" [ "on" | "off" ] "--repo" <path>
                          | lifecycle | "serve" )
             | "event"    "ls" [ "--count" <n> ]
             | "error"    "ls" [ "--count" <n> ]
             | "hub"      lifecycle
             | "terminal" ( "install" | "uninstall" | "restart" | "status" )

lifecycle  ::= "install" | "uninstall" | "start" | "stop" | "restart"
             | "status" | "doctor" [ "--fix" ]

setup      ::= "enable" [ "--scope" scope ] [ "--refresh" ] [ "--clear-opt-out" ]
             | "disable" [ "--scope" scope ] [ "--opt-out" ]
             | "status" | "doctor" | "install" | "uninstall" | "version"
             | "ping" [ "--timeout" <seconds> ]
             | "beads" [ "--all" ]

body       ::= <json> | "--from" <file>          ; or JSON on stdin
scope      ::= "local" | "project"
global     ::= [ "--json" ] [ "-v" | "-q" ] [ identity ]
identity   ::= [ "--as" "kind=K,name=N,repo=R,agent=A" ]
               [ "--kind" kind ] [ "--name" <name> ] [ "--repo" <path> ]
               [ "--agent" <handle> ]                ; on commands that write
kind       ::= "cli" | "mcp-session" | "applet" | "app"

MCP tool   ::= noun "_" verb                ; e.g. scene_show, frame_remove
             | "display_" reading "_get"    ; e.g. display_theme_get
slash      ::= "/lux:" noun "." verb [operands]
```

## For Agents and Programs

Everything below is what an agent or program sends. Agents call MCP tools; the
`lux` commands above and the [Python library](library.md) reach the same
operations. A view is a tree of elements, written as JSON.

## MCP Tools

Agents call these tools at `luxd`'s MCP endpoint, `http://127.0.0.1:8430/mcp`,
which the plugin connects to Claude Code. Each tool returns a result line or a
JSON object; a refusal comes back as an error result, not an exception.

| TOOL | DOES | CLI |
|---|---|---|
| `scene_show(scene_id, elements)` | Shows an element tree as a scene, replacing any scene with the same ID. Takes `frame_id`, `frame_size`, `frame_flags`, `frame_layout`, `frame_ttl_seconds`, `frame_lifetime`, and `frame_end_action`. | `scene show` |
| `scene_table(scene_id, columns, rows)` | Shows a searchable, filterable table with an optional detail panel. Takes one `frame` object (`frame_id`, `frame_title`, `lifetime`, `end_action`). | `scene table` |
| `scene_dashboard(scene_id, ...)` | Shows charts and a summary table. Takes the same `frame` object. | `scene dashboard` |
| `scene_update(scene_id, patches)` | Changes or removes elements by ID. | `scene update` |
| `scene_clear(scene_id)` | Removes one of your scenes. | `scene clear` |
| `scene_clear_all()` | Removes every scene you own. | `scene clear-all` |
| `scene_inspect(scene_id)` | Returns the element tree of a scene you own. | `scene inspect` |
| `scene_ls()` | Lists scenes and frames. | `scene ls` |
| `frame_remove(frame_id)` | Removes one of your frames and its scenes. | `frame remove` |
| `list_frames()` | Lists the window's frames and whether each is on screen or docked. | --- |
| `menu_set(menus)` | Replaces your menus on the menu bar. | `menu set` |
| `menu_ls()` | Lists the menu bar and its items. | `menu ls` |
| `callback_register(callback_id, label)` | Registers a menu entry owned by your connection. Refused without a listener connection. | `callback register` |
| `callback_pending()` | Shows your menu-entry clicks that have not been handled, without consuming them. | --- |
| `service_register(service)` | Registers a service your connection serves. Refused without a listener connection. | `service register` |
| `service_ls()` | Lists which hosts serve which services. | `service ls` |
| `session_ls()` | Lists the sessions connected to the Hub. | `session ls` |
| `session_identify(kind, name, repo, agent)` | Declares who this session is, so the Hub can label what it shows. | `session identify` |
| `display_info()` | Returns the window's backend, size, frame rate, process, and uptime. | `display info` |
| `display_theme_get()` | Returns the active theme and the available themes. | `display theme` |
| `display_window_get()` | Returns the window settings. | `display window` |
| `display_state_get()` | Returns widget and frame state for the scenes you own. | `display state` |
| `display_link_get()` | Returns whether a window is connected and what the Hub is holding. | `display link` |
| `display_mode_get(repo)` | Returns whether Lux display mode is on for a project. | `display mode` |
| `display_screenshot()` | Captures the next painted frame to a PNG and returns its path. | `display screenshot` |
| `event_ls(count)` | Returns recent clicks and value changes. | `event ls` |
| `error_ls(count)` | Returns recent errors and warnings. | `error ls` |
| `ping()` | Measures the round trip to the window. | `ping` |
| `topic_subscribe(topic)` | Subscribes to an app topic; events arrive through `topic_recv`. | --- |
| `topic_unsubscribe(topic)` | Stops receiving a topic. | --- |
| `topic_publish(topic, payload)` | Publishes an app event on a topic. | --- |
| `topic_recv()` | Takes the next queued topic event without waiting; returns `event:<topic>:<payload>` or `none`. | --- |

## Element Kinds

| Category | Kinds |
|----------|-------|
| Display | `text`, `button` (arrow, small variants), `image`, `separator` |
| Interactive | `slider`, `checkbox`, `combo`, `input_text`, `input_number`, `radio`, `color_picker` (alpha, picker modes) |
| Lists | `selectable`, `tree` |
| Data | `table`, `plot`, `progress`, `spinner`, `markdown` |
| Canvas | `draw` (line, rect, circle, triangle, polyline, text, bezier) |
| Layout | `group`, `tab_bar`, `collapsing_header`, `window`, `modal`, `dialog` (confirmation dialog whose buttons run Hub-side handlers) |

All elements with an `id` accept an optional `tooltip` field (text shown on hover).

## Example Tool Calls

### Show Text and a Button

```json
{"tool": "scene_show", "input": {
  "scene_id": "hello",
  "elements": [
    {"kind": "text", "id": "t1", "content": "Hello from the agent"},
    {"kind": "button", "id": "b1", "label": "Click me"}
  ]
}}
```

The call returns `"shown:hello"` as soon as the Hub accepts the scene. It does not wait for the window to draw it. A click on the button runs its handler on the Hub; the agent does not poll for it. To see recent interactions, read the event log:

```json
{"tool": "event_ls", "input": {"count": 5}}
```

An element that declares `"publish": ["my.topic"]` publishes each user action on that topic: the kind of event, the scene and element it happened on, and the element's own fields, such as a table selection's `row_ids` and `anchor`. A session subscribed with `topic_subscribe` reads these with `topic_recv`. The full event shape is in [the library guide](library.md#what-a-published-event-carries).

### Multi-Window Dashboard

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

### Update a Single Element

```json
{"tool": "scene_update", "input": {
  "scene_id": "dash",
  "patches": [
    {"id": "vol", "set": {"value": 75}}
  ]
}}
```

## Capabilities

- **25 element kinds** --- text, buttons (arrow, small), images, sliders, checkboxes, combos, inputs (text, number), radios, color pickers (alpha, full picker), selectables, trees, tables, plots, progress bars, spinners, markdown, draw canvases, modals, dialogs, groups, tab bars, collapsing headers, windows, separators
- **Frames** --- a scene can target a named inner window (a frame) with `frame_id`, with an initial size (`frame_size`), ImGui window flags (`frame_flags`), tab or stacked layout (`frame_layout`), and an optional lifetime (`frame_ttl_seconds`)
- **Closing a frame** --- the collapse triangle docks a frame and keeps its content; the close button (×) ends the content. `frame_end_action` sets what × does: `hub_remove` (the default) removes the content, `owner` also removes it and needs `frame_lifetime` `owned`, and `none` draws no ×. `frame_lifetime` is `detached` (the default) or `owned`; an `owned` show needs a connection holding a listen leg and is refused as `push_required` without one. A frame has one declaration, fixed by its first show; a show that declares differently is rejected
- **Nested layout** --- windows, tab bars, groups, and collapsing headers can contain any element, to any depth
- **Incremental updates** --- `scene_update` changes individual elements by ID without resending the scene
- **Tabs per scene** --- each `scene_show` call with a new `scene_id` adds a tab to its frame; the same `scene_id` replaces that tab's content; the user can close tabs
- **Composite views** --- `scene_table` builds a searchable, filterable table with a detail panel; `scene_dashboard` builds charts and a summary table
- **Interaction handling** --- clicks and value changes run their handlers on the Hub, not in the window; `event_ls` lists recent interactions
- **App events** --- agents and apps exchange events on named topics with `topic_subscribe`, `topic_publish`, and `topic_recv`
- **Session menus** --- the menu bar has one submenu per Claude Code session; each lux-enabled session gets a "Beads" entry that opens the issue board
- **Agent menus** --- `menu_set` adds the calling session's own menus; an item either raises one of that session's frames or sends a `lux.menu` event the agent reads with `topic_recv`
- **New content does not take focus** --- a new scene opens a frame if none exists, without taking focus or moving, docking, or reopening other frames
- **Minimized frames keep their content** --- minimizing a frame to the dock keeps its scenes, widget state, and selected tab; the dock pill, Expand All, and the Windows menu restore it as it was
- **Content is held while no window is connected** --- the Hub never starts or stops the window; while none is connected it holds new content, retries with backoff, and sends everything when a window connects; `lux display link` reports the link state
- **Themes** --- 17 built-in themes, chosen by the user from the window's Settings menu; agents can read the active theme with `display_theme_get` but cannot change it
- **Applets** --- other programs hold a connection to the Hub, own menu entries, and describe whole interfaces as element trees that Lux draws; the vox music player and voice panel and the z-spec tutorial browser are applets
- **Terminals** --- `lux terminal install` adds a **New terminal** menu entry that opens a shell in its own window
- **Smoothness readout** --- `lux display perf` reports frame times, slow frames, the share of time at or under 20 ms per frame, and frames per second for the last minute
