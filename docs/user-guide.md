# Lux User Guide

How Lux works and how to use it, read top to bottom. The
[README](../README.md) gives the overview; the [reference](reference.md) lists
every command when you know what you want.

## Using Lux

Most of the time you type no command at all.

**Ask your agent.** Tell it what you want to see, and it decides how to lay it
out and sends it to Lux:

- "Show me the open pull requests as a table I can filter."
- "Chart how long each test took in the last run."
- "Show this week's commits as a dashboard, using Lux."
- "Keep that chart updated while the build runs."
- "Put the three options in Lux and let me pick one."

The agent can check what it drew, by reading back what Lux is showing or
taking a screenshot, and fix it. Ask for changes the same way: "make the
failing rows red", "add a column for the author".

**Use the menu.** The **Projects** menu in the Lux window lists each repository
with Claude Code sessions, and the entries they and their programs added,
such as **Z-Spec Tutorial** from z-spec.
Programs that run on the machine rather than in a repository are under
**Services**, in a submenu for each computer, such as **Music** from vox, and
**New terminal** is under **Services**, your computer, **Terminals**. Clicking an entry opens its frame.

## How Lux Fits Together

Lux is three kinds of process:

| Process | Runs | Does |
|---|---|---|
| Background service (`luxd-hub`) | On every machine where agents or programs use Lux | Holds everything they have shown and runs their click handlers |
| Window (`luxd-display`) | On the machine in front of you | Draws what the background services send and reports your clicks back |
| Terminal service (`luxd-pty`) | On each machine whose shells you want in Lux | Runs those shells |

Agents and programs talk only to the background service on their own machine.
On Claude Code's side, the plugin connects to it at
`http://127.0.0.1:8430/mcp`. A separate notices helper lets clicks wake Claude
Code sessions started with the Lux channel. The background service on
another machine can reach your window over a direct encrypted link or an SSH
tunnel, so one window shows agents running on both, and each click goes back
to the machine that drew what you clicked. See [Remote Display Setup](guide-remote-display.md).

The background service holds everything that is on screen. If the window
closes or crashes, nothing is lost: while no window is connected, the service
keeps new content, retries, and sends everything when a window connects.

On a Mac, the window is an app named Lux, in the `Applications` folder of your home
folder. Keep it in the Dock or open it from Spotlight. Clicking it brings Lux
forward, or starts it if it is not running.

To configure a session by hand and check the connection, see
[Connecting to `luxd`'s MCP endpoint directly](library.md#connecting-to-luxds-mcp-endpoint-directly).

## Scenes, Frames, and Tabs

- A **scene** is one piece of content an agent or program shows: a table, a
  chart, a form. It is a tree of elements, and its sender **owns** it; only the
  owner can change or remove it.
- A **frame** is the box on screen that holds scenes, one tab per scene. Everything
  on screen is a frame; "tiled" and "floating" are states a frame is in. Showing
  a scene with a new ID adds a tab; showing one with the same ID replaces that
  tab's content.
- New content opens its frame if needed. It does not take the keyboard while you
  type elsewhere, and it does not move, dock or reopen other frames.
- The dash button (**–**) **docks** a frame. A floating frame shows it in its
  title bar, between the info button (**i**) and **×**; a tiled frame shows the
  same three buttons when you point at its top edge. A floating frame flagged
  `no_collapse` has no dash. Double-clicking a floating frame's title bar docks
  it too. This is the only docking: a floating frame dropped on another frame or
  on the bottom bar stays a separate floating frame. A docked frame keeps its
  scenes, widget state, and selected tab, and floats again if it floated; the
  dock bar, Undock All, and the Frames menu bring it back as it was. From the
  keyboard, Ctrl+Shift+Alt+S (Cmd+Option+S on macOS) docks the focused frame, and
  Ctrl+Shift+S (Cmd+S) brings back the last one docked, then the one before it.
- The close button (**×**) **ends** a frame's content. The owner decides what ×
  does: by default it removes the content, an owner can be told instead, and
  some frames have no × at all. A frame can also be set to disappear after a
  number of seconds.
- The Lux window first opens centred on your main monitor at 70% of its
  width and 80% of its height, never smaller than 1200×800 unless the screen
  is. After that it reopens where you left it and at the size you gave it,
  kept in `~/.punt-labs/lux/window.json`, and always fits inside the monitor
  it opens on.
- A terminal frame opens at 132 columns by 40 rows. Drag its edge or corner to
  resize it; the size you choose stays.
- Clicks and value changes run their handlers in the background service, not
  in the window. When an agent asks you something in Lux, your answer reaches
  it this way.

## Rooms

A **Room** is one screen of frames. Lux starts with Rooms 1 to 4, shown as
numbered chips at the left of the dock bar, which is always on screen. Every
tiled or floating frame is in one Room; the dock is shared by all of them.

- **Go to a Room**: click its number, or press Ctrl+Shift+1 to 9, or 0 for
  Room 10 (Cmd+1 to 0 on macOS). A new frame opens in the Room on screen,
  unless a terminal in another Room asked for it (below).
  The mouse wheel over the numbers steps one Room per notch: down for the next,
  up for the previous, stopping at the first and last.
- **Move the selected frame to another Room** and stay where you are:
  Alt+Shift+number (Cmd+Option+number), right-click the Room's number, or
  choose **Frames ▸ Move to Room**.
- Rooms 5 to 10 appear when you go to them or move a frame there, and leave the
  bar again once they are empty, unnamed and you are elsewhere. Numbers never
  shift.
- **Name the Room on screen**: press Ctrl+Shift+. (Cmd+. on macOS), or
  double-click a Room's number. Type up to 24 characters; Return keeps the
  name, Escape cancels, and an empty name removes it. Clicking elsewhere,
  switching Rooms or another Room shortcut also cancels. The name shows
  beside the number and in **Move to Room**, and is kept across restarts.
  When the bar is too narrow, only the current Room shows its name.
- Each Room remembers its selected frame and whether it was full screen.
- Undocking a frame, from any Room, opens it in the Room on screen.
- A terminal in another Room keeps running and receives no keys.
- What an agent or a `lux` command in a Lux terminal shows opens in that
  terminal's Room. You stay where you are, and the Room's number gets a small
  dot until you visit it. Moving the terminal moves where its next new frame
  opens; frames already open stay put, and a saved place wins. Daemons,
  applets, Services, agents inside tmux or on another machine, and a docked
  or closed terminal open in the Room on screen.

As with the other shortcuts, the Room keys do nothing while you are typing in a
text field; click the Room's number instead.

### See who supplied a frame

In a Lux terminal, run `lux frame ls`. Each frame's `provenance` shows its
host, client and project when known. An unattended report has `passive: true`.
The Hub records the source when it accepts the frame. Changing its title or
data does not change the source.

To read a table from another client's panel, use
[`lux frame ls` and `lux frame inspect`](reference.md#read-a-room) in a Lux
terminal. Both clients must share a Room on the same Hub. Switching the
Room on screen leaves the terminal's Room unchanged. Docking the terminal
removes its access. Docking a separate output panel keeps that panel
readable in its assigned Room.

### After a Restart

Restart the window and every frame returns to its own Room and place: tiled
frames with their splits, floating frames where they were and at the size you
gave them, docked frames in the same order, and the Room that was on screen.
Frames can come back in any order. One that is not back yet takes no space; its
neighbours fill it until it returns. A terminal whose Hub was lost is different:
see [Terminals](#terminals). A frame you or its owner closed is
forgotten. A frame lost because a service restarted or a connection dropped keeps
its place; Lux keeps the 64 most recently lost.

Full screen is not saved. The layout is kept in `~/.punt-labs/lux/rooms.json`,
which Lux writes and you need not edit. If Lux cannot read it, it renames it to
`rooms.json.unread` and starts with a fresh layout. If saving fails, Lux keeps
trying. The Display records both errors locally.

## Tiled Frames and Their Names

By default Lux **tiles** its frames: each is a tiled frame, and together they
fill the window. Each tiled frame shows its name set into its top border, with
no pointer over it and without taking a row from its content. The selected
frame's name takes the border colour; the others are grey. A name too long for
its frame ends in "…". A floating frame keeps its title bar and has no border
name. Float / Tile Frame (Ctrl+Shift+T, Cmd+T on macOS) lifts the selected
frame out of the tiling and puts it back.

**Typing goes to the frame that takes it.** Click a document, table, picture or
button and keep typing: the keys reach the terminal you last used. That terminal
has a thin line inside its border and a filled cursor. The arrow, paging and
function keys act on the frame you clicked, so you can scroll it. Ctrl+C (Cmd+C on
macOS) copies while that frame shows selected text, and goes to the terminal
otherwise.

**Rename a terminal** where its name is: press Ctrl+Shift+, (Cmd+, on macOS)
for the selected frame, tiled or floating, or double-click the name on a tiled
frame's top border. Only the last part of the name turns into a field; the
machine and owner stay. Return keeps the new name, which also shows in the
**Frames** menu and on the dock bar. Delete the name and press Return to have it
follow the running program again; a terminal opened by a launcher gets the launcher's name back. Escape, an unchanged name, a click elsewhere,
moving the selection or changing Room leaves the name as it was. If the terminal
service refuses a name or cannot be reached, the field stays open and says why.
Only terminals of this machine's terminal service can be renamed.

Move the pointer over a tiled frame and a small chip appears at its top right
with three buttons: **i** opens the frame's info popup, **–** docks the
frame, and **×** ends its content (only where the owner offers it). Full screen
and float are on their shortcuts only; the **Frames** menu does not list them.

The **Frames** menu acts on many frames at once: **Dock All** sends the frames of
the Room on screen to the dock, **Undock All** brings every docked frame back,
and **Tile All** tiles this Room's floating frames (a frame that floats by
default included) and every docked one here. **Move to Room** moves the selected
frame. Below a rule comes one entry per frame of every Room, marked with its
Room number ("Deploys · 3") when it is in another Room and with a down arrow
("Deploys ▾") when it is in the dock; choosing it goes there and focuses the
frame, undocking it first. Dock All and Undock All go dim when there is nothing
to do, and Tile All also while Tile Frames is off.

Press Ctrl+Shift+K (Cmd+K on macOS) or choose **Help ▸ Keyboard shortcuts**
to see every shortcut. The panel groups the shortcuts as Frames,
Focus, Layout, Rooms and Display, and floats above the tiled frames. Close it with its
× button, by pressing the same shortcut again (from anywhere), or, while it has
keyboard focus (click its title bar), with Escape or Close Frame (Ctrl+Shift+W,
Cmd+W on macOS). Close then
shuts the panel and leaves the selected frame alone; when the panel is open but
another frame has focus, Close and Escape act on that frame as usual. Dock Frame
does nothing while a panel has focus. Among open panels, the one opened or clicked
last is in front.
Ctrl+Shift+N (Cmd+N) shows or hides the frame names.

**Lux ▸ Settings** holds Theme, **Tile Frames**, **Frame Names**, Always on
Top, Borderless and Opacity. Tile Frames turns tiling on or off. Frame Names
shows or hides the names in the frame borders; both are on by default.

**Lux ▸ Fonts** restyles the menus, tables, buttons and markdown. **Interface**
chooses Inter (the default) or the system sans: San Francisco on macOS, DejaVu
Sans or Noto Sans on Linux. A typeface this computer does not have is dim. If a
typeface cannot be read, Lux keeps the one in use and records the error locally.
**Interface size** shows the size and has **Larger**, **Smaller** (one point
each) and **Reset**, and stays open so you can click again. The menus take the new
size when they close. Bars and spacing grow and shrink with the text. A floating
frame sized to its content is fitted again; one you sized yourself keeps its size.

**Terminal** and **Terminal size** do the same for terminals, on their own.
Terminal chooses JetBrains Mono (the default), Inconsolata or the system
monospace: Menlo on macOS, and on Linux the font that
`fc-match monospace:scalable=true:variable=false` names. If fc-match is missing or
fails, System monospace is dim until the window restarts; if it was your saved
choice, the Display records the failure. Terminal size starts at 13 pt on macOS
and 12 pt on Linux. The same size looks nearly the same in each typeface. A change
shows at once in every open terminal. The frame keeps its size, so it holds more or
fewer rows and columns; the program inside is told and keeps running.

Every choice under Lux ▸ Settings and Lux ▸ Fonts is saved and is back when the
window restarts. A window manager may ignore Always on Top, Borderless or
Opacity; your choice is saved all the same. Where frames sit is saved separately; see
[After a Restart](#after-a-restart).

The choices are kept in `~/.punt-labs/lux/display.toml`, which holds only what
you have chosen:

```toml
theme = "light"
tile_frames = false
frame_names = false
always_on_top = true
borderless = true
opacity = 0.75        # 0.25 to 1.0
interface_face = "system"   # or "inter"
interface_size = 12.5        # points, 7 to 24
terminal_face = "inconsolata"  # or "jetbrains_mono", "system"
terminal_size = 14.0         # points, 6 to 36
```

The window reads the file when it starts, so a value you edit by hand takes
effect after `lux display restart`. Saving a choice rewrites the file: it is read
again first, so your edits are kept and only choices not yet saved are laid over
them. Keys Lux does not know are kept, comments are not.

The Display records a value Lux cannot use (that setting takes its default),
a key that is not a setting (it has no effect),
and a file it cannot read (every setting takes its default). A file that does not
parse at the next save is renamed to `display.toml.unread` (then
`display.toml.unread.1`, and so on) before a new one is written, and
the Display records the new file name. If saving fails,
the change still applies and Lux keeps trying; a restart before it succeeds may
bring the earlier choice back.

Theme offers two: **Dark** (the default, light on dark) and **Light**
(dark on white). One choice changes the bars, menus, frames, widgets and
terminals together: a terminal's background, text, cursor, selection and 16 named
colours change at once, and the shells keep running. The selected frame has a
solid border in the text's ink colour. Terminal text that would be hard to
read on its background, whatever colour the program chose, is darkened or
lightened in the same hue until it reads; block and Powerline shapes stay as sent.

Programs in a terminal can ask for its foreground, background and colour
scheme, and are answered in the theme Lux wears. On a change, a program that
asked to be told (mode 2031) gets one notice, and an attached tmux that asked
for the colours gets the new ones. With two Displays, a choice reaches the
terminals open on that Display and those open on none; typing in a terminal
gives it that Display's theme.

## Sessions, Applets, and the Projects Menu

The **Projects** menu has one submenu per repository checkout. Every Claude
Code session working in the same checkout on the same machine shares that
submenu, and entries that read the same are numbered (**Z-Spec Tutorial**, **Z-Spec Tutorial (2)**).
Two checkouts that share a directory name, such as `~/work/lux` and
`~/forks/lux`, are separate submenus numbered `lux` and `lux (2)`. A program
with no repository is not a project. A machine-wide program such as vox's
daemon is listed under the **Services** menu, in a submenu for its computer and
then one named for itself, which is the friendly name the program declares or
else its own name. The terminal service is there as **Terminals**. A menu with
nothing in it is not shown, so the bar reads Lux, Projects, Services, Frames,
Help only as far as each has entries. Which session a frame belongs to stays in the frame's title and its **i**
popup.

A session's MCP connection answers only when the agent calls a tool; it cannot
be interrupted. So clicks on an agent's own menu items, and events on topics it
subscribed to, wait in a queue until the agent reads them. Menu entries that
must respond at once belong to **applets**: small programs that keep a
connection to the background service open and handle clicks on their entries.
vox's music player, z-spec's tutorial browser, and the terminal service are
applets.

Lux ships the terminal service's **New terminal** entry and the Files service.
Other tools bring their own applets.

An agent can still add its own menus. Their items either raise one of the
agent's frames or send the agent an event it reads on its next turn.

## Looking at Pictures

A picture an agent shows by itself opens in a floating frame of the picture's own
shape. Four buttons sit above it:

| To | Do this |
|----|---------|
| Zoom in or out | Turn the wheel over the picture, or press **+** or **−** |
| Move around a zoomed picture | Drag it |
| See it at its real size | Press **100%** |
| See all of it again | Press **Fit** |

A picture alone in a tab or a column fills it, and stays that size as you zoom. One
with text or controls around it takes the room they leave.
A fitted picture follows the frame as you resize it. Once you zoom, your view
stays put, even when the agent sends the same picture again. In a page long enough
to scroll, the wheel scrolls the page and the buttons still zoom.

If a picture cannot be shown, its frame holds the description the agent gave, or
says that it could not be shown. The usual reasons are a damaged file and one
over 5 MB.

## Browsing a Repository

Choose **Services ▸ your computer ▸ Files** and the name of a repository. Its frame
has the files on the left and the open document on the right. The menu lists the
repositories where Lux is [turned on](#turning-lux-on-for-a-repository). If one is
missing, run `lux enable` in it once. No agent takes part.

| To | Do this |
|----|---------|
| Open a file | Click its row |
| Find a file | Type part of its path in the box above the files. Every word must match. Enter opens the first match and Escape empties the box |
| Follow a link | Click it. A link to a file opens that file, a link to a folder opens it on the left, and a web link opens in your browser |
| Go back or forward | Press **Back** or **Forward**. You return to the place you left |
| Make the list wider | Drag the line between the two sides. Lux remembers it |

Markdown is shown formatted, other text as numbered source, and a picture in the
picture viewer. The list holds what git would show: files git ignores and names that
start with `.` are left out. Files never reads outside the repository. When it
cannot open something, a line above the document says why and you stay where you
were.

Closing the frame keeps it closed. Choose its menu entry again to return to the
saved file. If Files restarts while the Hub still holds the frame, you can keep
using it. If the Hub restarts or removes the frame during a long outage, Files
puts the entry back in the menu. Click it to reopen the frame in your Room.

Lux installs Files as a login service. `lux-files uninstall` turns it off and keeps
it off when Lux is upgraded; `lux-files install` turns it back on.

### Opening Something by Its Path

Ask an agent to open a file or folder, or do it yourself in a terminal:

```bash
lux-files open docs/user-guide.md
lux-files open docs/user-guide.md#display-performance
lux-files open src/app.py:12
lux-files open ~/Downloads/report
```

A path in a git checkout opens that checkout's frame with the file selected. Any
other folder gets a frame of its own, bound to that folder. It lists up to 5,000
files and leaves out hidden ones. End a markdown path with `#heading` to start
there, or any text file's path with `:12` to start at line 12, which is marked.
A formatted document has no lines on screen, so it opens at the heading on or
above that line. Files does not open your home folder itself, or a file directly in it.

A folder opened this way stays in the **Files** menu. **Remove from menu** in its
frame takes it off; closing the frame does not.

If the frame is already open, its page changes and a dot appears on it. Nothing
moves or comes forward.

### What the Dot Means

A dot says something wants a look. It is on a Room's number, on a name in the dock
or on a frame's name. Go to the Room, bring the frame back, or click or type in it,
and the dot goes.

A new frame gets one too when it leaves the keyboard where you were typing. It takes
the keyboard only if it holds a terminal, the Room was empty, or it opens under your
pointer.

## Hub connections

Choose **Help ▸ Hub connections** to see which Hubs are connected to this
Display. Select a Hub on the left, then a Room in the middle. The right
column lists the frames in that Room and the clients that own them. Each
column scrolls independently. Use Left and Right to change columns and Up
and Down to move through the list. Browsing never switches your Room.

**None** groups windows without a Room and clients without a known placement.
A docked terminal leaves its Room. A docked output panel keeps its Room.
A frame can outlive its client, so the frame and client totals can differ.
**Copy details** copies the displayed information. Escape closes the panel.

## Display performance

**Help ▸ Display performance** opens a small panel that shows how smoothly the Lux
window has drawn the last 60 seconds. It refreshes about once a second and stays
above your frames. Close it with its close button, or with Escape or Close Frame
while it has keyboard focus; the menu entry opens it again, or brings it to the
front.

It shows three lines of text:

- **Frames per second.** The count for the latest whole second, and the number of
  frames in the window. Before one full second has passed it reads "no whole
  second to chart yet".
- **Frame times.** The median (p50), p95, p99 and slowest frame interval, in
  milliseconds.
- **Smoothness.** The share of active time spent in frames of 20 ms or less
  (50 fps), the number of slow frames (over 50 ms, not counting idle time), and the share of the window the display
  spent idle. Idle frames are ones the display slowed down on purpose when
  nothing changed, so they never count against smoothness. If every frame in the
  window was idle, the line reads "No active frames in the last 60 s" instead of
  a percentage.

Below the text, a bar chart plots frames per second for each whole second, oldest
on the left. A stalled second is a bar of zero height, so a hitch shows as a gap.
With no frames recorded yet, the panel says "No frames have been recorded yet."
and shows no chart. `lux display perf` prints the same figures in a terminal; see
the [reference](reference.md).

## Turning Lux On for a Repository

Run `lux enable` (or `/lux enable`) in a git checkout to turn Lux on for
yourself. It writes an ignored marker and guide under `.punt-labs/local/lux/`
and imports the guide in `CLAUDE.local.md`. The repository must have the Punt
Labs gitignore baseline covering these directories, `CLAUDE.local.md`,
`.claude/settings.local.json` and sibling `.*.punt-import.lock` files.

Use `lux enable --scope project` to enable Lux for everyone, and commit the
marker, guide, import, and settings in a reviewed change. Use
`lux enable --refresh` (with the same scope) to update a pinned guide; starting
a session or upgrading Lux never rewrites it.

A personal `lux disable` turns Lux off in your checkout, even when it is
enabled for the project. It cannot unload the shared guide or withdraw shared
permissions. Use `lux disable --scope project --opt-out` to record a
repository-wide opt-out, and `lux enable --scope project --clear-opt-out` to
undo it. `lux status` and `lux doctor` show which file decides the current
state.

When Lux is off, its hooks start no applets and its repository-bound tools do
nothing apart from status and enablement. Your display preference is separate:
`lux display mode on|off --repo <path>` turns it on and off for you, in
`.punt-labs/local/lux/display.local.md` in the main checkout (or in the
invoking worktree if the main repository is bare). When that file does not
exist, Lux reads the display setting from `.punt-labs/lux.md`, and enabling
copies that value into the local file without changing `.punt-labs/lux.md`.

### Permission Rules

`lux enable` adds these rules to the checkout's `.claude/settings.local.json`,
or to `.claude/settings.json` with `--scope project`. `lux disable` removes
only the Lux entries in the matching scope.

Allowed without a prompt:

- `Bash(lux:*)`
- `mcp__plugin_lux_lux__*`
- `Skill(lux:*)`

Claude Code asks before running:

- `lux install`, `uninstall`, and `hook`
- `lux hub install` and `uninstall`
- `lux display install`, `uninstall`, and `serve`

Lux adds no rule that asks before turning Lux on or off. Once Lux is enabled,
`lux enable`, `lux disable`, `/lux enable`, `/lux disable` and the Lux MCP
`enablement` tool run without a prompt. Before the first enable, and after a
disable, Claude Code's own permission mode decides.

`lux hub` and `lux display` `start`, `stop`, `restart`, and `doctor` run without
a prompt, and so does `lux display mode`.

Each command is written as a `Bash(<command>:*)` rule, for example
`Bash(lux hub install:*)`. A command that starts with an option, such as
`lux --version`, does not prompt.

`lux enable` and `lux disable` also remove rules Lux no longer grants:
`Bash(lux -*)`, `Bash(lux display mode:*)`, `Bash(lux enable:*)`,
`Bash(lux disable:*)`, `mcp__plugin_lux_lux__enablement`, and the ask rules for
`lux hub` and `lux display` `start`, `stop`, `restart` and `doctor`. They act on the settings
file of the scope they run for (`.claude/settings.local.json` by default,
`.claude/settings.json` with `--scope project`) and print the rules they
removed.

## Terminals

Run `lux terminal install` once on each machine whose shells you want in Lux.
It starts the terminal service, which adds **New terminal** under Services,
your computer, Terminals. Each click opens one more shell in its own frame, titled `Terminal N`
with the lowest number no open terminal holds. A frame closes when its
shell exits, and its close button (×) ends the shell.

A shell's frame is named after the program running in it. Start `vim` and after
about a second and a half the frame reads `vim`; quit and it reads `Terminal N`
again. A command that finishes sooner, such as `ls`, changes nothing. A program
that sets a terminal title shows that title, and a second frame of the same name
reads `vim (2)`. A script run by Python or Node.js takes the script's name. A
terminal started from a launcher keeps the launcher's name. When a name does not
fit its frame's border, the host and owner are cut first and the last part last.

From the keyboard, Ctrl+Shift+Return (Cmd+Return on macOS) opens a shell at once.
Add Alt (Option on macOS) to choose first: the **New terminal** panel lists your
hosts on the left and what each can start on the right. It opens on the selected
frame's host with Shell chosen. Up and Down move, Tab or Left and Right change
list, Return starts and Escape cancels. With the mouse, double-click what to
start. With no terminal service connected there is nothing to choose, and the
panel does not open.

Selecting copies. Let go of the mouse after a drag, double-click a word or
triple-click a line, and the text is on your clipboard; it stays highlighted.
Ctrl+Shift+C (Cmd+C on macOS) copies the highlighted text again, and
Ctrl+Shift+V (Cmd+V) pastes. Text that tmux, Neovim or another program copies
reaches your clipboard too, also over ssh and from a frame that is docked or in
another Room. A program inside tmux also needs `set -g set-clipboard on` in your
tmux settings. When a program such as tmux takes the mouse, hold Shift to select
with Lux instead. Programs can set your clipboard but never read it, and one
program's copy holds at most 1 MiB.

Hold Ctrl (Cmd on macOS) and point at a web address to underline it, then click
to open it in your browser. It works the same inside programs that take the
mouse, such as Claude Code; a Ctrl+click anywhere else still goes to the program.
Links a program marks itself open too, when they lead to the web; the address
such a link opens can differ from the text you see. When a program breaks a long
address into lines itself, only its first line opens.

A file path works the same way: Ctrl+click `src/app.py:12` to open that file in
Files, at line 12, in the terminal's Room. The file is opened on the machine the
terminal runs on, also when the path was printed over ssh. A short path starts
from the folder of the program that is running. Inside tmux only full paths
open. Lux underlines what looks like a path before it knows whether the file
exists; when it cannot be opened, the terminal says why.

On a Mac, Option is Alt in a terminal when your keyboard layout is Apple's
**U.S.** or **U.S. International**: Option+B and Option+F move by a word in the
shell, and Option+E is Alt+E, not the start of an accent. On every other layout,
including **ABC** and **U.S. International – PC**, Option types characters such
as `@` or `é`. Lux follows you when you switch layouts. Outside terminals, Option
always types characters.

To start other programs from **Services**, list them in
`~/.punt-labs/lux/terminals.toml`. `cwd` is optional, and so is `hosts`,
which names the machines that offer the entry; without it every machine does:

```toml
[[launcher]]
name = "Lazygit"
command = "lazygit"
folder = "Development"
cwd = "~/projects/shop"
hosts = ["pembroke"]
```

This places **Lazygit** under **Services → pembroke → Development**.
Use the same `folder` on several programs to group them. Give one name
(up to 64 characters, without slashes), or omit it to use **Terminals**.
Saving the file moves the entries without interrupting running programs.
**New terminal** stays under **Terminals**. The keyboard picker includes
programs from every folder on the selected machine.

To put a program in **Projects**, set `project` to the checkout directory
on the machine running it. Use an absolute path or one starting with `~/`.
This sets the working directory too. Leave out `folder` and `cwd`.

```toml
[[launcher]]
name = "Git"
command = "lazygit"
project = "~/Coding/punt-labs/lux"

[[launcher]]
name = "Git"
command = "lazygit"
project = "~/Coding/punt-labs/biff"
```

**Projects → lux → Git** and **Projects → biff → Git** now open Lazygit in
their respective directories. Each joins the checkout's other actions.
You can also reuse names across folders in **Services**. Within one checkout
or one folder on the same machine, each name must be unique. The keyboard
picker shows the menu name beside repeated program names. Run
`lux terminal launcher ls` to see paths and folders.

You or your agent can also add one from a command. First allow it, with this
line above the first `[[launcher]]` in the file:

```toml
allow_runtime_launchers = true
```

Turning it on lets any program running on your machine add entries to this
menu.

```bash
lux terminal launcher add top "top -d 2"
lux terminal launcher ls
lux terminal launcher remove top
```

An added launcher lasts until the terminal service stops. `add` prints the
table to paste into the file if you want to keep it. `remove` takes off only
added launchers; delete the others from the file. Setting the line to `false`
removes every added launcher at once. Each command takes `--host` to reach
another machine's menu. Two machines may each have their own entry of one
name, written as two tables with different `hosts`.

`--cwd` sets the directory to start in. On this machine a relative path such
as `.` means the directory you run the command from. With `--host`, give a
full path or one starting with `~`. A relative `cwd` written in the file is
taken from your home directory.

The menu follows the file while Lux runs. When a program fails, or its
directory cannot be entered, its frame stays with the output and
`[process exited: status N]` until you close it. When a program succeeds its
frame closes at once, so a command that prints and ends, such as `df -h`,
needs a pager to stay readable: `df -h | less -+F`. The `-+F` matters if
your `LESS` setting contains `F`, which makes `less` quit when the text fits
one screen. A pipeline counts as its last command: `make test | tee log`
succeeds, and closes, even when the tests fail.

The window shows each machine's terminals through that machine's Hub, so each
needs both the Hub and the terminal service. A remote machine reaches the window
over direct mutual TLS or SSH, as in [the remote display guide](guide-remote-display.md).
When a Hub restarts, terminal frames show a disconnected banner until the
window automatically reconnects to the
same shells and restores their scrollback. Keystrokes typed while disconnected
are dropped, not replayed.

If anything you type is dropped this way, is typed or pasted at a terminal whose
program has exited, or a connection is lost before the shell answered your last input, Lux pauses every terminal, so the rest of a
half-sent command cannot run. A paused terminal shows one line over the last row
you can see:
**Typing paused** on the left and **Ctrl+Shift+Space to resume** on the right.
When the cursor is on that row, the line is at the top instead, so it never hides
what you were typing. The line takes no space, so the program does not notice it.
Keys you press meanwhile are thrown away, and the line gets brighter to say so.

Once a terminal is back, click it and press **Ctrl+Shift+Space** (Control, not
Command, on a Mac too). The chord resumes only the terminal you are in. Then check
the command line before you press Enter: part of a command you began before the
connection was lost may still be there.

When the window starts, every terminal that was already running is paused, even
if you typed nothing: Lux cannot know what you pressed while the window was not
there. That includes the first start on another machine or with a new profile.
Each terminal is resumed on its own: click it, press **Ctrl+Shift+Space**, then
check the command line. A terminal you open afterwards is not paused.

A Hub restart by itself pauses nothing: a terminal you had resumed stays
resumed, and a paused one stays paused.

A terminal service older than the window cannot say how old its terminals are,
so they all start paused, new ones too, until it is updated
(`lux terminal restart`).

If Lux loses a terminal's Hub, the terminal's
window stays where it is and says "*host* went quiet. Saving your spot, not your
keystrokes." It keeps
the keyboard, so what you type goes nowhere rather than to another terminal.
Click another window to type there. The terminal returns in place when its Hub
does. Lux cannot tell whether a shell ended while its Hub was away: close the
window to give up its space.

Shells keep running when the window restarts or closes, and when Lux is
upgraded. `lux terminal restart` moves them to the newly installed version and
says which it kept; each pauses for a moment, and you can run it inside a Lux
terminal. If the new version cannot take them over, nothing changes and the
command says why. `lux terminal restart --end-programs` ends every shell and
starts afresh, and so do `lux terminal uninstall`, logging out and a crash of
the terminal service. A terminal service from Lux 0.41 or earlier cannot hand
its shells over, so the first restart after upgrading from one ends them.

Several frames can show the same shell, and the last one to type or resize it sets
its size. `lux terminal status` says whether the service runs, how many
terminals it holds and how many have a frame in Lux. It starts nothing.

## Changing the Keyboard Shortcuts

Every Lux shortcut can be moved. Put the ones you want in
`~/.punt-labs/lux/keymap.toml`; any action you leave out keeps its shortcut:

```toml
[keys]
new-terminal = "Mod+Y"
toggle-float = "Mod+Alt+T"
```

`Mod` is Ctrl+Shift on Linux and Windows and Cmd on macOS, and
`Ctrl+Shift+Y` means the same as `Mod+Y` off macOS. Every Lux shortcut starts
with `Mod`; a plain Ctrl, Shift or Alt chord is refused because the terminal
and your typing use those. The one exception is `Alt+Shift` with a digit on
Linux and Windows. Add Alt if you need a second modifier: `Mod+Shift+T` and
`Mod+Ctrl+T` are refused, because Lux reads Ctrl and Shift as part of `Mod` and
could never see them pressed. `Mod+Space` is also refused on Linux and Windows:
Ctrl+Shift+Space resumes a paused terminal. A key is a letter, a digit, one of
`= - ; , . / ' [ ] \` and the backtick, or `Return`, `Left`, `Right`, `Up`,
`Down`, `Home`, `End`, `PageUp`, `PageDown`, `Tab`, `Space`, `Escape`,
`Backspace`, `Delete`, `Insert` or `F1` to `F12`. The actions are `new-terminal`,
`pick-terminal` (the New terminal panel, `Mod+Alt+Return`), `close`,
`dock-frame` (`Mod+Alt+S`), `undock-frame` (the last one docked, `Mod+S`),
`focus-left`, `focus-up`, `focus-right`, `focus-down`, `swap-left`,
`swap-right`, `swap-up`, `swap-down`, `toggle-split`, `toggle-fullscreen`,
`toggle-float`, `room-1` to `room-10` (go to a Room, `Mod+1` to `Mod+0`),
`to-room-1` to `to-room-10` (move the frame there, `Alt+Shift+1` to
`Alt+Shift+0`; `Mod+Alt+1` to `Mod+Alt+0` on macOS),
`name-room` (`Mod+.`), `rename-terminal` (`Mod+,`),
`toggle-keys` (Keyboard shortcuts, `Mod+K`) and `toggle-names` (Frame Names,
`Mod+N`). **Help ▸ Keyboard shortcuts** lists the shortcuts in
force, so an override you make shows there.
If your keyboard layout types a character with AltGr+Shift and a digit, that press
moves the frame instead. Give `to-room-1` to `to-room-10` other keys, such as
`Mod+Alt+1`, to type it.

**Restart the Display after editing the file** (`lux display restart`). An
entry Lux cannot use, such as an unknown action or a chord another action
already has, leaves the action's shortcut unchanged. The Display records the error.

## When Something Looks Wrong

| Symptom | Try |
|---|---|
| Nothing appears when the agent shows something | `lux status`, then `lux doctor`. `lux display link` shows whether a window is connected, which Hub it checked, and the retry delay if disconnected. |
| The window is slow or jerky | `lux display perf` reports, for the last 60 seconds: frames drawn, the 50th, 95th and 99th percentile and longest time between frames, slow frames, the share of active time at or under 20 ms per frame, the share of time idle, and frames per second. `--json` prints the same as JSON. |
| A frame shows something unexpected | Ask the agent to inspect it, or run `lux scene inspect <scene>` or `lux display screenshot`. |
| A click seems to do nothing | Run `lux display state` to check your widget values and `lux scene inspect <scene>` to check the stored scene. The Display cannot attribute its event and error histories to a Room, so `lux event ls` and `lux error ls` are unavailable. |
| An install command says it cannot find a `luxd-hub`, `luxd-display` or `luxd-pty` binary | Lux looks in `~/.local/bin`, then on your PATH. If you installed Lux with Homebrew, check that `brew --prefix` followed by `/bin` is on your PATH, then run the command again. |
| On a Mac, Lux is missing from `Applications`, or the Dock calls it python | `lux display restart` puts the app back, or says why it cannot. |
| The window or background service is stuck | `lux display restart` or `lux hub restart`. Each waits until the new process is ready and reports why if it is not. |

[PRIVACY.md](../PRIVACY.md) lists what Lux writes to its log and telemetry and
where. [Service lifecycle internals](service-lifecycle.md) explain restart
readiness checks for anyone debugging the services themselves.
