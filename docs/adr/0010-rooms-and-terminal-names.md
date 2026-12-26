# ADR-0010: Rooms, and terminal names you can trust

- **Status:** ACCEPTED
- **Date:** 2026-12-25
- **Tracker:** PL-2413 (Rooms), PL-2416 (rename in place), PL-2527 (names
  follow the program)
- **Builds on:** DES-022 (frames and dock), DES-089, DES-099, DES-100,
  DES-086 (connection ids), DES-103 (hosts), DES-106 (sessions), DES-129 (tiling and keys), DES-131 (`keymap.toml`),
  DES-134 (names in borders), DES-135 (Keys panel), DES-136 (one noun: frame),
  DES-139 (launchers), DES-141 (saved settings), DES-143 (dock keys),
  [ADR-0006](0006-terminal-element-and-sessions.md),
  [ADR-0007](0007-independent-terminal-owner-and-replicas.md),
  [ADR-0009](0009-terminal-theme.md)
- **Amends:** DES-022 (the dock bar is always shown), DES-129 (a frame with a
  saved place returns to it; a restored frame takes no focus, nor does a new
  frame in another Room; the input owner
  must be on screen; layout is saved), DES-131 (new actions), DES-134 (a
  terminal's name can be edited; how a long name is cut), DES-135 (a new Keys
  group, Rooms), DES-136 (Frames entries and Tile All across Rooms), DES-139 and
  DES-106 (a session's label can change), DES-141 (a second file, for layout),
  DES-143 (the dock bar is always shown; docked frames are saved). It also
  amends the earlier ruling that floating frames belong to the Display.
- **Supersedes:** none

## Context

One screenful of tiles is too small for seven terminals, and `Terminal 3` does
not say what is in it. Lux gets **Rooms** (a Room is one screenful of tiles, and the frames floating
over them),
four to start with and up to ten, a way to type a terminal's name, and names that follow the running
program.

The operator settled the shape of all three. This record designs to those
rulings and decides what they left open.

## What a user sees

| Moment | Before | After |
| --- | --- | --- |
| Seven terminals | Seven small tiles | Spread over several Rooms |
| The bottom edge | A bar only while a frame is docked | Always a bar: `1 2 3 4`, a hairline, docked frames |
| Ctrl+Shift+2 | Nothing | Room 2's frames show |
| Ctrl+Shift+5 | Nothing | Room 5 appears, empty, and shows |
| Alt+Shift+2 | Nothing | The selected frame goes to Room 2; you stay |
| Display restart | Tiles rebuilt in arrival order | Each frame returns to its Room and place |
| `vim` runs in a shell | `Terminal 3` | `vim`, then `Terminal 3` again |
| tmux runs | `Terminal 4` | The tmux session name |
| Ctrl+Shift+, | Nothing | The name in the border becomes an edit field |
| An agent in Room 1 shows a table while you are in Room 2 | It opens in front of you | It opens in Room 1, and Room 1's chip gets a mark |

On macOS, Cmd stands for Ctrl+Shift, as in every Lux chord.

## Decisions

**Every tiled or floating frame belongs to exactly one Room, whoever opened it.
A docked frame belongs to none until you undock it.** The dock is shared, so
docking and undocking carry a frame between Rooms. A Room is where a frame is
now, not where it was born: the rule for new frames (section 5) only picks where
one starts, and moving a terminal moves its agent.

### 1. How many Rooms

**Four to start with, up to ten.** This is Hyprland's behaviour: a workspace
appears when you go to it and goes when you leave it empty. Omarchy's bar keeps
the first few always shown and adds the rest as they are used. There is no
setting and no command to add or remove a Room.

- Rooms 1 to 4 are always shown.
- Any other Room appears when you go to it or move a frame to it.
- It goes away when you are not in it, it holds no frame, and it has no name.
  Docked frames are in no Room, so they do not keep one. A name is your choice, so a named Room stays until you clear the name.
- **A Room never goes away with frames in it**, so no frame is ever moved or
  closed for you. A Room that holds only places for absent frames is hidden. It
  comes back when one of them does.
- Numbers never shift. `1 2 3 4 7` is normal.

### 2. Keys and mouse

| Keys | What they do | `keymap.toml` |
| --- | --- | --- |
| Ctrl+Shift+1 to 9, 0 | Go to Room 1 to 9, 10 | `room-1` to `room-10` |
| Alt+Shift+1 to 9, 0 | Move the selected frame there | `to-room-1` to `to-room-10` |

- 0 is Room 10, as in Omarchy. Every Room has its own key.
- **Why Move to Room has no Ctrl.** Ubuntu's dock opens apps with Super and a
  digit. Dell's Ubuntu image, which the operator uses, moves those keys to
  Ctrl+Alt, so the dock takes Ctrl+Shift+Alt+digit and Lux never sees it.
  Alt+Shift+digit is also the closest to Hyprland's Super+Shift+digit. No
  GNOME, dock or IBus shortcut on that desktop uses it, nor Ctrl+Shift with a
  digit, `,` or `.`; the leader read every binding.
- **macOS moves with Cmd+Option and the digit,** because Option+Shift and a
  digit types a character there.
- **AltGr counts as Alt.** On a layout that types with AltGr+Shift and a digit, that
  press moves the frame instead. The character reaches Lux a frame or two after the
  key, so the two cannot be told apart, and refusing right Alt would take the chord
  from every other layout. `keymap.toml` can move it.
- **macOS, not tried on a Mac**, from knowledge of its defaults: Cmd+digit is
  free system-wide. Cmd+Option+8 toggles Zoom when "Use keyboard shortcuts to
  zoom" is on, so `to-room-8` would not arrive. Cmd+comma (Settings) and
  Cmd+period (Cancel) are application conventions, not system chords, so they
  reach Lux. Cmd+Shift+3 to 5 take screenshots, and Lux does not use Shift here.
- A click on a chip goes there.
- **Move to Room** is one action with one rule: the selected frame, tiled or
  floating, goes to that Room, and the view stays. Moving it to the current
  Room does nothing. There are three ways in:
  1. Alt+Shift and the number.
  2. A right-click on another Room's chip.
  3. **Move to Room** in the Frames menu, a submenu listing the Rooms by number,
     and name where there is one. It also offers the lowest number with no chip,
     so the mouse reaches a new Room.

  The action is a value, `MoveToRoom(number)`, with no knowledge of keys or
  menus.
- The Keys panel lists these under **Rooms**, the digits as one line each.

### 3. The dock bar

Settled: Rooms sit at the left, the docked frames follow directly, all left
aligned, with no label. A Room is a filled chip with no outline. A docked frame
keeps its outline. The bar has the menu bar's height (`LuxTheme.BAR_HEIGHT`, 30
at scale 1) and its hairline.

| Room chip | Fill | Text |
| --- | --- | --- |
| Current | `ink` | `on_ink` |
| Has a frame | `chip` (new palette role: the `hairline` values) | `text` |
| Empty | `chip` | `dim` |

- A chip is 20 high, as a docked pill is. It is 20 wide with a bare number. A
  named chip is as wide as its number and name plus 8 each side. Chips are 4
  apart. All sizes scale through `Scale.px`.
- **The hairline between the groups shows only when a frame is docked.** With
  nothing docked there is one group, and nothing to separate.
- When the bar is too narrow, it gives up space in this order:
  1. Names are dropped from every chip but the current one.
  2. Docked pills that do not fit end in `...`, which is always kept, and the
     Frames menu lists them all.

  Room chips are never dropped. Ten bare chips are 236 wide at scale 1.
- The bar takes its space in full screen too, as the menu bar does.
- With **Tile Frames** off every frame floats. Rooms work the same.

### 4. Restoring a layout

**Each Room keeps its split tree with every frame's place in it, whether or
not that frame is here now.** A place whose frame is absent takes no space: its
sibling fills it. When the frame arrives it takes its place back.

- There is no waiting and no timeout. Order of arrival does not matter.
- A frame that never returns leaves nothing on screen. Its place is invisible.
- A place is **forgotten** when the frame is closed, by you or by its owner.
  It is **kept** when the frame is only lost: a restart or a dropped link. So a
  frame you close and reopen is new, as in Omarchy.
- At most 64 absent places are kept. The oldest goes first.
- A restored frame does not take the selection, unless it was the selected
  frame of the Room you are in. Restoring never interrupts your typing.
- A frame is remembered by its Hub's host name and its frame id. The process id
  in `HubId` is left out, or a Hub restart would forget everything.

Docked frames are saved, with no Room. Floating frames are saved with their Room
and position. They are your choices, and without them a docked frame would
return into a tile and disturb a Room. Docking a frame gives up its tile place,
as today. The current Room is saved. Full screen is not. Each Room is
saved with its id and number.

The file is `~/.punt-labs/lux/rooms.json`, written by the Display only. It
follows DES-141: atomic replace, retry until it saves, a warning in `lux error
ls`, and a bad file is set aside and never stops the Display. It is not
`display.toml`, because nobody edits a tree by hand.

### 5. A new frame

A frame with no saved place opens in a Room chosen by who opened it. A saved
place always wins.

| Opened by | Room |
| --- | --- |
| An agent or a `lux` command running in a Lux terminal | The Room holding that terminal **now** |
| Anything else: daemons, applets, Services, New terminal, an agent inside tmux or elsewhere | The current Room |
| A program whose terminal is docked, closed or unknown | The current Room |

This is what a Room encapsulates: what its agents open stays with them. A
client's **origin** is the terminal it says it runs in.

- **In the current Room** the frame takes the selection, as today.
- **In another Room** the view, the selection and the keys do not move. The
  frame joins that Room, splitting its remembered tile if it is tiled. It does
  not become the remembered one, so your return puts the keys where you left
  them. A full-screen frame there stays full screen.
- **Moving a terminal takes its agent along** for frames opened afterwards.
  Frames already open stay where they are. A frame that is updated, not new,
  never moves.
- **The mark.** A new frame placed in a Room you are not in puts a 4-wide dot in
  `text` colour at the top right of that chip. Visiting the Room clears it. It
  is not saved. A restored frame makes no mark: its Room number only turns from
  dim to plain.

The music player and Lux's own Help and Performance panels follow the same
table: they open in the Room on screen and stay there.

### 6. Selection, full screen and typing

- Each Room remembers its selected frame and whether it was full screen.
  Switching back restores both.
- A Room's floating frames show only there, above its tiles.
- **Keys never go to a frame you cannot see.** The input owner is the latest
  selected frame that takes keys *and is on screen*. With none, typed keys go
  nowhere. Focus movement stays in the Room.
- Terminals in other Rooms keep running and parsing. They are not resized.
- A tile moved to another Room splits that Room's selected tile. The selection
  here moves to the next frame.

### 7. Menus, docking and Services across Rooms

| Action | What happens |
| --- | --- |
| Frames menu entry | Every frame in every Room: `Deploys · 3` in another Room, `Deploys ▾` docked |
| Choosing, in the Frames menu or Services, a frame open in another Room | Goes to that Room and selects it |
| Services, or New terminal, opening a new frame | Opens in the current Room |
| An agent raises an open frame in another Room | It is raised there. The view does not move |
| Undock, by pill, key, menu, Undock All or an agent (`set_frame_state`) | The frame opens in the Room on screen and belongs to it |
| Dock All | Docks the frames of the Room on screen |
| Tile All | Tiles this Room's floating frames and every docked frame into it. Other Rooms stay |

Choosing a frame is your own request, so the view follows it. This is Omarchy's
`focus_on_activate`.

**Carrying a terminal.** Dock it, go to another Room and undock it, or use Move
to Room. Its agent's new frames open there from then on. While it is docked it
is in no Room, so they open in the Room on screen.

### 8. Naming a Room

**Yes, in this work.** A name appears beside a number only once you give one,
so without a way to give one that ruling is never seen.

- Double-click the chip, or press Ctrl+Shift+. (`name-room`) for the current
  Room. The chip becomes an edit field.
- Return keeps, Escape cancels, an empty name removes it. It loses focus as the
  terminal's field does (section 10).
- Names are saved in `rooms.json`. At most 24 characters.

The edit field is the same widget the terminal name uses.

### 9. Where a terminal's name comes from

The first rule that applies wins.

| Rule | Name |
| --- | --- |
| You typed a name | Yours, until you clear it |
| A launcher started it | The launcher's name |
| A program leads the shell's terminal and has set a title | The title, trimmed |
| A program leads it and has set none | The command's name |
| The shell is at its prompt | `Terminal N`, as given at birth |

- **The title counts only if it was set while that program led the terminal.**
  Shells put `user@host: ~/dir` in the title at every prompt. Without this
  rule, `vim` would be named after the prompt. What counts is the act of setting
  it, not a new value, so running a program twice gives the same name.
  libghostty-vt reports each set (`GHOSTTY_TERMINAL_OPT_TITLE_CHANGED`), a
  repeat of the current title included. This was tested with pyghostty 0.1.4 for
  OSC 0 and OSC 2. A change of leader forgets the earlier program's title.
- **The command's name is the process name, except for interpreters.** When the
  process is `node`, `bun` or `python*`, the name is that of the script or
  module it runs, without its extension: `python3 deploy.py` shows as `deploy`,
  `python3 -m pytest` as `pytest`. With `-c` or `-e` there is no script, and the
  interpreter's name stands. So it does whenever the script is uncertain: after
  an option of `node` or `bun` that Lux does not know, only an argument with a
  script's suffix (`.js`, `.ts` and their variants) is taken, because the
  argument could be that option's value, and a secret.
- A leader that is itself a shell (`bash`, `zsh`, `fish`, `sh`, `dash`) is not
  a program. The name stays `Terminal N`.
- **Trimmed:** control characters; a run of status glyphs at the start that a
  space follows, or at the end that a space precedes, with that space
  (`✳ fix tests` becomes `fix tests`, `*scratch*` is unchanged); repeated
  spaces. A title of nothing but status glyphs counts as none. A long title
  is cut to the label limit.
- **ssh:** a remote prompt sets `user@host: ~/dir` while `ssh` leads. For a
  title of that shape the name is the host alone, so it does not change on every
  `cd`. A remote tmux title, `host :: session`, shows as `host: session`.
- **A status glyph is exactly one of:** U+002A, U+00B7, U+2022, U+200D,
  U+23E9 to U+23FA, U+25A0 to U+25FF, U+2600 to U+27BF, U+2800 to U+28FF,
  U+2B00 to U+2BFF, U+FE0F and U+1F300 to U+1FAFF.
- **Kept:** program tags such as `OC | lux-oc`. They say which program it is.
- **tmux:** this host's name and the `::` after it are removed from the
  front, matching the full or short name in any case. `pembroke :: lux` shows as `lux`. Another host's name is kept,
  because it says where you are.
- **A title is one part of the name.** Every `::` left in a title becomes one colon.
  A program cannot then imitate another frame's `host :: owner :: label`, and a
  narrow border does not cut a remote host off as if it were the owner.
- **No flicker:** a new program name is used after the program has led for 1.5
  seconds, so `ls` and `git status` change nothing. The name goes back 0.5
  seconds after the shell returns. A title that keeps changing updates the name
  at most once a second.
- **Two alike:** the second is `vim (2)`, then `vim (3)`, lowest free number.
  Each keeps its number while its base name holds. `Terminal N` stays reserved
  for its session while the session shows another name.
- **A followed name never blocks a typed one.** If you type `vim` while another
  terminal follows `vim`, yours is `vim` and the follower moves to `vim (2)`.
  Only another typed name, a launcher session's name or a reserved `Terminal N`
  refuses it.
- **A long name in a tile border** (DES-134) is shortened from the front first:
  the host and owner are cut, down to nothing, before the last part loses
  anything. A last part that still does not fit is cut before its `(2)` suffix, which
  stays. The full name shows wherever it fits. A floating title bar is
  unchanged.

Known limit: a shell that writes the command into the title just before
running it (zsh frameworks) may have that command shown as the name.

What a plain shell's terminal shows:

| Program | Name | Basis |
| --- | --- | --- |
| `claude` | `claude`, then its title once it sets one | Process name **tested**; the title is **assumed** |
| `opencode` | Its title, such as `OC \| lux-oc` | **Assumed**, from the operator's example. Not run |
| `pi` | `pi`, or its title | Process name **tested**: `node` first, then it renames itself `pi` |
| `top` | `top` | **Tested** |
| `vim` | `vim`, or its title with `set title` | Process name **tested**; `set title` **assumed** |

The tests ran on Linux on a private pty, with an empty home and no credentials,
and read `ForegroundProgram.of`. None of the programs set a title there. The same
runs showed a script started through `#!/usr/bin/env` as `python3` or `node`,
which is why the interpreter rule exists. A shell also leads under its own name
for a moment before it starts a program.

The implementer must test:

- each program above with the operator's real configuration, titles included;
  `opencode` as well;
- the interpreter rule with a script, `-m`, `-c`, `-e` and leading options;
- macOS: what `proc_name` returns for `claude`, `pi` and a script, and reading
  arguments there (`KERN_PROCARGS2`).

### 10. Typing and clearing a name

- Ctrl+Shift+, (`rename-terminal`) turns the last part into a field holding
  the current name, selected. Host and owner stay fixed (DES-100). It works on
  tiled and floating frames; a floating frame shows the field in its title bar.
- A double-click on the name in a tile border opens it too. The first click
  selects the tile, as today, and a tile has no drag to collide with. It counts
  only on the name's own text. A floating title bar gets no double-click: that
  gesture docks the frame today, and still does.
- Return keeps. Escape cancels. Return with the text unchanged also cancels, so
  a followed name is not pinned by accident.
- **To clear a typed name, delete it and press Return.** The name follows the
  program again.
- A refused name keeps the field open with the daemon's reason under it, for
  example `already in use`. If the daemon cannot be reached, the field says so
  and keeps your text.
- While the field is open, no terminal receives keys, hovering does not move the
  selection (`TileLayout.pointer_over`), and `LayoutDriver` claims no window
  focus, neither for the input owner nor for a frame that arrives. An arrival
  in the current Room takes the selection and gets focus when the field closes.
- A click elsewhere, a change of selection by key, or a Room switch cancels the
  field first, then does what it would have done. The frame closing or docking
  cancels it too.
- The field shows with **Frame Names** off, and at the top of a full-screen
  frame.
- The key does nothing on a frame that is not a terminal opened by the terminal
  daemon on this host. Its name belongs to its sender.

A typed name lasts as long as its terminal. It survives Display and Hub
restarts, because `luxd-pty` holds it. It ends when the session ends.

### 11. Renaming other programs' frames

**No.** Their names come from their sender, which may send a new one at any
moment. Keeping yours would need an override store, rules for when it lapses,
and a second meaning for Return. Nobody has asked.

### 12. Terminal wire version

**Yes, 9 to 10, once, with unit 6.** Rename is a new request from the Display to
the daemon. An old daemon cannot decode it and drops the connection, taking
every replica with it. A version check refuses cleanly and names the fix.

The terminals restart twice, for unit 5 and for unit 6, each at an agreed time.
Each restart ends open terminals. Units 1 to 4 need none. Following the program
adds nothing to the version: its `renamed` event goes only to the daemon's own
menu helper.

## Classes

```text
TiledFrames -> TileLayout -> Rooms -> Room -> TiledArea -> SplitTree
                         \-> FocusRing, FloatingFrames, FrameModes
SavedRooms -> Rooms          DockBar -> RoomStrip -> Rooms (read)
TerminalSession -> SessionName <- NameFollower -> ForegroundProgram
```

The Hub gains the origin and nothing about Rooms. A Room key targets a
value, `SwitchRoom(number)` or `MoveToRoom(number)`, not one `TileAction`
member per Room.

### Display

| Class | Owns |
| --- | --- |
| `Room` (new, `display/tiling/`) | Its permanent id, number, name and `TiledArea`. Its selected frame is not stored: it is the latest one in the `FocusRing` that is in this Room |
| `Rooms` (new) | Rooms by number, made on demand and dropped when empty; the current one; which Room holds each tiled or floating frame; which are marked; switch and move. `DEFAULT_COUNT = 4` and `MAX_COUNT = 10` are the only counts |
| `TileLayout` (changed) | Composes `Rooms`, one `FocusRing` and the floating set. Still the only object that applies a `TileAction`. A frame outside the current Room is placed `Mode.HIDDEN`, tiling on or off. It stays in the sync, so it is not mistaken for a closed one |
| `TiledArea` (changed) | Which of its tree's frames are present, and whether one fills the region (full screen) |
| `SplitTree` (changed) | Rects and neighbours skip absent leaves. Toggle split acts on the nearest split with both sides present |
| `FrameModes` (changed) | The tiling switch only. Full screen moves to `TiledArea` |
| `SavedRooms`, `RoomsFile` (new) | What `rooms.json` should hold, and getting it there |
| `RoomStrip` (new) | Painting and hit-testing the chips. `DockBar` shares the width |
| `NameField` (new, `display/theme/`) | One inline edit field: text, Return, Escape, error line |

Only a closed frame loses its place. Today `RetiredCause` uses `dismissed` for
both a closed tab and an orphan purged after a reconnect. It gains `purged` for
the second, which keeps the place.

`display_info part="state"` reports each frame's Room, `null` for a docked
frame. `display/scene_reports.py` asks the layout for it and
`FramePresentation` (`wire/operations/display_state.py`) gains `room`.

A floating window that reappears on a Room switch must not take focus or come to
the front by itself; only the Room's selected frame gets focus.

### Origin, client to Display

| Class | Owns |
| --- | --- |
| `TerminalOrigin` (new, `wire/model/`) | The terminal id, read from an environment or from headers, validated, and absent inside tmux |
| `ClientHeaders`, the client transports (changed) | Sending and reading the headers |
| `McpSessionScope`, the REST and WebSocket routes (changed) | The origin of the connection or request |
| The Hub's stored scene, `ScenePresentation`, `SceneMessage` (changed) | Keeping the creating request's origin and carrying it to the Display |

### Terminal daemon and helper

| Class | Owns |
| --- | --- |
| `SessionName` (new, `pty/`) | One session's default, launcher, typed and followed names, and which shows. Takes the label out of the frozen `SessionSpec` |
| `ProgramTitle` (new) | Trimming a title, the tmux host rule included |
| `NameText`, `LocalHost` (new) | Making a program's text bounded and safe to show; this machine's name in its two forms |
| `Invocation`, `ProcessArguments` (new) | The interpreter rule; reading another process's arguments on Linux and macOS |
| `terminal/ffi.py` (changed) | The title-set callback, beside the other native calls (ADR-0002) |
| `ForegroundProgram` (changed) | Also the command's name, from its `Invocation`. `name` stays the process name, which the tmux check reads |
| `NameFollower` (new) | Who leads, when the title was last set, and the 1.5 s, 0.5 s and 1 s delays |
| `ProgramWatch` (new) | One session's names and follower: credits a title to the program leading when the parser returns |
| `SessionLabels` (changed) | Uniqueness when a live session changes its label |
| `SessionRoster` (changed) | Publishes `renamed` |
| `RenameRequest` (new, `wire/stream/`) | The request: session and label; empty clears |
| `TerminalWindows`, `SyncPlan` (changed), `ShownWindow` (new) | Hold each window's current title and status, and show it again only when the daemon's label differs and it is not quarantined |

**Showing a window again.** `scene ls` already returns each scene's status and
each frame's title, so `refresh` keeps both. A window is shown again only when
its label differs from that title. A quarantined one is never shown again,
because publishing it would end the quarantine; it takes its title when its
session next changes name after the quarantine ends. A `renamed` event
refreshes before it shows, and `TerminalKeeper` handles it apart from
`created`.

The daemon looks at each running shell's foreground leader four times a
second, whether or not it has written anything.

## Which terminal a frame came from

**The client says its origin.** The Display looks that id up among the terminals
it shows.

### What the client sends

The origin is one header, `X-Lux-Origin-Terminal`, carrying `LUX_TERM_SESSION`.
It is sent beside the identity headers and is never part of `ClientIdentity`:
the connection id is derived from that model (DES-086), and a `lux` command in
another terminal must stay the same client.

**Inside tmux there is no origin.** There `LUX_TERM_SESSION` comes from whenever
the tmux server or session was made, and can name an old terminal.

- **The CLI and library** send no origin when `TMUX` is set. They send one for
  client kinds `cli` and `mcp-session` only, so an applet or daemon started from
  a terminal carries none.
- **The plugin** can only expand variables, so it cannot leave the header out on
  a condition. `plugin.json` sends `"${LUX_TERM_SESSION:-}"` and, as
  `X-Lux-Origin-In-Tmux`, `"${TMUX_PANE:-}"`. When that second header is not
  blank, the Hub takes no origin and keeps nothing of it. tmux sets `TMUX_PANE`
  with `TMUX` in every pane, and a pane id names no path.
- **Other agent hosts** (OpenCode, others) need the same headers in their own
  MCP configuration. Until then their frames open in the current Room.

Claude Code's documentation (`code.claude.com/docs/en/mcp`, read 2026-12-25)
says `${VAR}` and `${VAR:-default}` expand in a server's `url` and `headers`,
plugins included. Neither variable is one it reads as empty. Without a default,
an unset variable arrives as the literal `${VAR}`, hence the `:-`.

### An agent on another machine

`ssh` does not forward `LUX_TERM_SESSION`, so an agent there has no origin and
its frames open in the current Room. Carrying a terminal across `ssh` is not
built.

### What crosses the wire

- Client to Hub: the headers, on MCP, REST and WebSocket.
- The Hub takes the origin **from the request that creates the frame** and
  stores it with that scene. For MCP it is the connection's, kept beside the
  contact in `McpSessionScope`. It is not kept on the client's session: every
  `lux` command in one repository is one client (`CliIdentity`), and so are two
  agents that declare one identity. The Hub knows nothing of Rooms.
- Hub to Display: `SceneMessage` gains `frame_origin`. **Display protocol 0.11
  to 0.12**, so the Display and Hub restart once. Terminals stay open.
- **The terminal daemon is not asked, changed or restarted.**

A self-declared origin is attribution, not proof. For Rooms, a client that lies
chooses only the Room its frame opens in.

### Tested and assumed

- **Read in the code:** each shell already gets `LUX_TERM_SESSION`, and an
  inherited one is removed first; `ClientIdentity` has no terminal field.
- **Run on 2026-12-26:** Claude Code 2.1, with a plugin declaring both headers
  and a listener recording them. The terminal id arrived expanded, the tmux
  header arrived blank outside tmux, and it carried the pane id when
  `TMUX_PANE` was set.

## Room for the Vox rooms vision

Vox later adds repositories, agents and shared memory (a blackboard) to a Room.
None of it is built here. The agreed direction:

- **Presence is access.** "Being in the Room gives you access to the
  conversations in the Room. It is working like English." There is no separate
  permission list.
- So Lux must then **trust where an agent is**, not only take its word. A
  self-declared terminal id is attribution, not proof of access.
- **A moved agent uses the new Room's memory from then on.** What it already
  wrote stays with the old Room.
- **Shared memory must work with the Display closed**, so its first part will
  need a home outside the Display.
- A Room that holds memory can no longer vanish for being empty.

What this work does to keep the way open:

- **A Room has a permanent id, separate from its number.** A Room 5 that goes
  away and comes back is a new Room.
- `rooms.json` keeps what a Room **is** (id, number, name) apart from **where its tiles sit** (split trees and floating places,
  keyed by id). It carries a version and keeps keys it does not know.
- Frame-to-Room is the Display's fact. It can later be reported to a Hub without
  the Hub owning layout.

## Units of work

Each merges alone, in this order.

### Unit 1: Rooms

Switch, Move to Room by all three ways, the permanent dock bar, selection, full
screen and typing per Room, and the menu table in section 7. A Display restart
forgets Rooms, as it forgets layout today.

- Files: `display/tiling/{room,rooms,tile_layout,tiled_area,frame_modes,focus_ring,tile_action}.py`,
  `display/{dock_bar,room_strip,tiled_frames,layout_driver,render_loop,scene_reports}.py`,
  `display/theme/palette.py`,
  `display/keys/{key_action,key_map,key_dispatch,default_chords,key_names,key_listing,key_layout,keys_table,keys_panel}.py`,
  `display/menus/{windows_menu,own_menus}.py`,
  `wire/operations/display_state.py`, `docs/adr/README.md`, the user guide
- Tests: `tests/display/tiling/test_rooms.py` (switch, move keeps the view,
  a floating frame shows only in its Room, move and Tile All and Dock All with
  floating frames, docking in one Room and undocking in another, Tile Frames off,
  full screen per Room, input owner never hidden,
  a fifth Room appearing and going, a named or
  occupied Room staying, no eleventh Room, randomised sequences over ten
  Rooms), `test_tile_layout.py`, `test_dock_bar.py` (bar with
  nothing docked, and each step of the narrow bar with ten Rooms), `test_key_map.py`, the Frames menu and
  Move to Room submenu tests
- Demo: screenshots of two Rooms, a moved tile, typing after a switch, Room 5,
  and a narrow window with many Rooms and docked frames

### Unit 2: Layout survives a restart

- Files: `display/tiling/{split_tree,tiled_area,tile_layout,rooms,floating_frames}.py`,
  `display/{tiled_frames,float_geometry}.py`,
  `display/settings/{saved_rooms,rooms_file}.py`,
  `display/replica/{frame_placement,retired_elements,scene_departure,purge_sweep}.py`
  (`frame_placement.py` holds docked state)
- Tests: absent leaves give up space and return to place in any arrival order;
  a closed frame is forgotten and a lost one is not; a floating
  frame returns to its Room; the 64 limit; a restored
  frame takes no selection; docked frames and their order, floating frames and
  their positions, and the current Room survive a restart; a bad or unwritable
  file
- Demo: screenshots before and after a demo-stack Display restart, with one
  frame missing

### Unit 3: Room names

- Files: `display/theme/name_field.py`,
  `display/{room_strip,dock_bar,layout_driver}.py`,
  `display/tiling/{room,tile_layout}.py`, `display/terminal/view.py`, the key
  tables
- Tests: keep, cancel, remove; no terminal gets keys and no focus is claimed
  while editing; a click elsewhere and a Room switch cancel; the name survives a
  restart

### Unit 4: An agent's frames open in its Room

Depends on units 1 and 2. Needs a Display and Hub restart, **no terminal restart
and no terminal wire change**. Agents pick the headers up when they next start.

- Files: `plugin/.claude-plugin/plugin.json`,
  `wire/model/{terminal_origin,identity_headers,scene_presentation}.py`,
  `wire/model/messages/{scene,scene_codec,lifecycle}.py`, `client/` transports,
  `rest/identity.py`, `hub/{ws_transport,mcp_session_scope}.py`,
  `tools/session_binding.py` and the Hub's scene store,
  `display/replica/frame_book.py`, `display/tiling/{rooms,room}.py`,
  `display/room_strip.py`. The OpenCode plugin's MCP setup follows on its own
- Tests: each row of both tables; a moved terminal; a saved place wins; view,
  selection and keys unmoved; the mark appears and clears; blank and unexpanded
  headers; the connection id unchanged by origin; two clients with one identity
  in two terminals; no origin when `TMUX` is set, from the CLI and from the
  plugin's headers
- Demo: an agent in Room 1 showing a table while Room 2 is on screen

### Unit 5: Names follow the program

- Files: `pty/{foreground_program,invocation,process_arguments,name_text,local_host,session_name,program_title,name_follower,program_watch,shown_window,session,session_spec,session_labels,live_sessions,session_roster,server,sync_plan,terminal_windows,terminal_keeper}.py`,
  `wire/stream/session_events.py`, `src/punt_lux/terminal/` (reading the
  title), `display/theme/{tile_name,elided_name}.py`, `pty/environment.py`
  (a new shell gets no inherited `TMUX` or `TMUX_PANE`)
- Tests: each row of section 9; a prompt title is ignored; `ls` changes
  nothing; glyphs and the tmux host are trimmed; `(2)`; a launcher keeps its
  name; the interpreter rule; the list in section 9; live tests with a real pty
  and `tmux -L`; re-showing a window neither
  takes focus nor undocks it; a window whose title matches is not shown again; a
  quarantined window is never shown again; an
  `ssh` prompt title gives the host; a repeated title counts for the second
  run; each status glyph range is trimmed and its neighbours are not; a long name
  keeps its last part
- Needs the first terminal daemon restart, at a time the operator agrees to

### Unit 6: Rename in place

- Files: `wire/stream/{control,rename_request}.py` (version 10),
  `pty/{control_dispatch,session_name,session_labels}.py`,
  `display/terminal/{remote_pool,attachment_requests,view}.py`,
  `display/{frame_painter,dock_bar,layout_driver}.py`,
  `display/tiling/tile_layout.py`,
  `display/theme/{tile_name,float_border}.py`, the key tables,
  `docs/terminal-known-limitations.md`
- Tests: keep, cancel, unchanged, clear; duplicate refused at the field; a typed
  name beats a followed one, which moves to `(2)`; key ignored on other frames;
  double-click on and off a tile's name; a floating title bar double-click still
  docks; focus held while editing; old and new versions refuse each other at
  hello
- Needs the second terminal daemon restart, at a time the operator agrees to

No model check is needed. The Display's layout lives on one thread and the
daemon is single-threaded.

## Rulings by the operator

- **Rooms stop at ten**, as Omarchy's do, so every Room has its own key.
- **Every frame on screen belongs to one Room**, floating ones included, and
  nothing shows in every Room. This amends the earlier ruling that floating
  frames belong to the Display.
- **The dock is shared**, so docking and undocking move a frame between Rooms.
- **Move to Room** also moves frames, by key, chip and menu.
- **Membership is where a frame is now.** Moving a terminal moves its agent.
- **In Vox Rooms, presence is access** (direction, not built here).
- **The tmux lookup is left out for now.** tmux is good and Lux must cause it
  no problems; Lux's own persistent terminals should make it unnecessary.
- **The terminals restart twice**, once for unit 5 and once for unit 6. Each
  restart ends every open terminal, so each waits for the operator's agreement.

## Consequences

- The dock bar always takes one bar's height from the tiles.
- An agent's frame can open where you are not looking. The mark is the only
  sign.
- The music player and Lux's panels live in one Room. To take one along, move it,
  or dock and undock it.
- An agent inside tmux opens its frames in the Room on screen.
- A frame's position is now a saved choice, so a layout bug can outlive a
  restart. Deleting `rooms.json` resets it.
- Programs in a terminal lose Ctrl+Shift, and Alt+Shift, with the digits, and
  Ctrl+Shift with `,` and `.`. `keymap.toml` can move them.
- Process names are what the system reports, and Linux cuts them at 15
  characters.
- The chords are free on the operator's desktop. They have not been tried on a
  Mac.
- Hyprland's and Omarchy's behaviour is described from knowledge of them, not
  from a copy of their files.

## Alternatives considered

- **Wait for all frames, then lay out.** The Display cannot know when all have
  arrived.
- **Drop a missing frame's place after a timeout.** A slow applet would lose
  its place, and nothing is gained: an absent place costs no space.
- **A fixed count, or a setting for it.** Rooms on demand need neither.
- **Renumbering Rooms to close gaps.** A key would reach a different Room.
- **A `+` chip.** Omarchy has none, and the keys and the submenu open a new
  Room.
- **Daemon frames that show in every Room.** A second rule, and nothing needs it.
- **Undocking back to the Room a frame left.** The dock could not carry it.
- **Room memory in the Hub.** Rooms are a Display feature (DES-129).
- **Looking up the terminal behind a tmux pane.** Left out for now: tmux must
  see no trouble from Lux, and Lux's own persistent terminals should replace it.
- **Follow a new frame to its Room.** An agent could move your view.
- **Open every frame in the current Room.** An agent's output would scatter.
- **Name terminals by directory.** Not asked for, and it changes on every `cd`.
- **A capability flag instead of a version bump.** A second compatibility
  scheme, to avoid a restart the new daemon needs anyway.
