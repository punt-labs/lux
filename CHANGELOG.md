# Changelog

## [Unreleased]

### Added

- Browse connected Hubs, Rooms, frames and clients in **Help ▸ Hub connections**.
  The other Help panels are **Keyboard shortcuts** and **Display performance**.
- Document the target for direct Room sharing between Hubs (DES-182).
- Check your Room and local participants with `lux session room`, MCP
  `room_status`, REST `GET /room`, or `await client.session.room()`.
  The Display saves a permanent layout ID alongside Room assignments.
  Docking a writer withdraws its membership. A minimized output panel
  keeps its Room. A terminal closed offline ends on reconnect only if the
  original shell returns. The Hub checks the writer's process lifetime
  and rejects unconfirmed or conflicting placement records.
- Hub/Display protocol **0.21** requires matching Hub and Display builds
  across hosts. Unreleased; no deployment or release is included.
- Publish a passive dock report from cron with `lux scene show NAME --from FILE`
  outside a Lux terminal. A private receipt per name and `LUX_REPORT_PROFILE`
  lets each update renew the report for 72 hours. After closure or expiry, use
  `lux scene resubmit NAME --from FILE` to publish again. Reports accept text,
  tables and groups and grant no reads or interactive actions.
- Control Room sharing on an enrolled Hub with `lux hub mesh on`, `off`
  and `status`. The Display introduces consenting Hubs over mutual TLS.
  Each Hub keeps its layout's roster when the Display closes.
- Share immutable Room notes through `lux board`, MCP, REST and Python.
  Read bounded pages with the Display closed. Direct peers repair missing
  entries after an outage, preserving authors and reporting incomplete coverage.
- `lux frame ls` and `lux frame inspect ID` read the current Room's frames and
  their public contents as JSON, including minimized output. The same reads
  are available through MCP, REST and Python. Passive reports keep their
  original publisher attribution across refreshes and Hub restarts.
- Hover over the information mark beside a frame title or focus it with Tab
  to see its host, client, project when known, and passive publication status.
- A screenshot shows the caller's assigned Room even while a different Room
  is visible. Without a Room, clients cannot read or interact with Room
  contents. Global session, menu, event and error lists are unavailable to
  Room clients. Use `lux session room` and `lux frame ls` for scoped results.
- Add `--install` to `lux-trust accept --ssh` to install Lux on a clean
  SSH-ready host before pairing. Existing Lux installs are not upgraded.
- Pair a remote Hub from the Display with `lux-trust accept --ssh`: no
  invitation copy or window switch, one approval, and no SSH tunnel.
- The optional `lux-test` applet shows live test results beside the Lux terminal.
  Its first runner is pytest. Rerun one failure, all failures, or the original
  run from the results frame.
- Executable Z specifications for Room membership, frame ownership,
  disconnected placement and shared blackboards. Run the design checks
  with `bash scripts/models/verify_rooms_model.sh`.
- Open web links from a terminal. Hold Ctrl (Cmd on macOS) and point at an
  address to underline it; click to open it in your browser. It works inside
  programs that take the mouse, such as Claude Code, and for links a program
  marks itself. Every other click does what it did before.
- Open a file named in a terminal. Hold Ctrl (Cmd on macOS) and point at a path
  such as `src/app.py:12` to underline it; click to open it in Files, at that
  line, in the terminal's Room. The file is opened on the machine the terminal
  runs on, and a short path starts from the running program's folder. When it
  cannot be opened, the terminal says why. Update every Hub, Display and
  terminal service together.
- Open a file at a line: `lux-files open src/app.py:12`, or an agent's
  `files_open` with the same path. The line is brought into view and marked. A
  markdown document opens at the heading on or above the line. Update the Hub
  and Display together for protocol 0.21.
- When the Lux window stops painting for more than two seconds,
  `~/.punt-labs/lux/logs/lux.log` now says so as soon as it resumes: how long it
  stopped, how much of that time went on Lux's own work, on waiting for a
  processor or on anything else, and how often memory had to be read back from
  disk.
- The Lux installer installs a checksum-verified `lux-trust` binary on macOS
  and Linux and runs `lux-trust local` to set up loopback-only mutual TLS for
  the local Hub and Display, with no certificate prompts on first install.
- A design system for applets: the look, both themes, frames, keys, elements,
  patterns, and a complete applet to copy.
- `~/.punt-labs/lux/logs/lux.log` now tells each terminal's story: which Hub
  owns it, why its input paused, was dropped or resumed, how long attaching
  took, and once a minute while busy its input, output and reply times. It
  never records what you type or what the terminal shows. The same timings and
  counts, without names, go to the local `telemetry.db`;
  `LUX_TELEMETRY=off` turns that off.
- On a Mac, Lux is now an app called Lux, with its own name and icon in the Dock
  and Cmd-Tab instead of "python". Lux keeps it in the `Applications` folder of
  your home folder and updates it for you. Upgrading closes the window and opens
  it again once. If you kept the old "python" icon in the Dock, remove it by hand.
  `lux display uninstall` removes the app.
- A Hub on another machine can connect straight to your Lux window, with no SSH
  tunnel to keep open. Both ends prove who they are with certificates you sign, the
  link comes back by itself, and a machine that vanishes is noticed in about 30
  seconds. It is off until you set it up:
  [the remote display guide](docs/guide-remote-display.md) has the steps. The
  tunnel still works.
- Open any file or folder in Files by its path. Ask an agent to show you a
  document, or run `lux-files open <path>`; add `#heading` to start at that
  heading. Files outside a repository work too. Agents use the new `files_open`
  tool and `/lux:files-open`, so you get the page itself, not a path to it. Your
  home folder itself, and files directly in it, are not opened.
- A dot marks a window that wants a look: on its Room's number, on its name in the
  dock, or on its title. Opening something that is already open changes its page
  and adds the dot; the window does not move. An agent sets it with
  `worth_a_look` on `scene_show`.
- A markdown document can start at a heading: set `start_at` to the heading's
  slug. Update the Hub and Display together for protocol 0.18.
- Play three in a row against your agent. Say "let's play tic-tac-toe" and a
  board opens in Lux; click a square and your X appears at once, then the agent
  answers with its own move. No program plays for it. With wake on, you never
  type between moves. Closing the board ends the game, and the agent knows.
- A drawing can show what the user clicked without waiting for the agent: give it
  `marks` and a `pick_mark`. Update the Hub and Display together for protocol
  0.18.
- An agent can learn that you closed its window. A window shown with
  `frame_lifetime: owned` and `frame_end_action: owner` closes at once and sends
  the agent a `lux.frame` event. Other windows still close without telling it.
- A click in a Lux window can wake an idle Claude Code session. Start Claude
  Code with the Lux channel (see **Claude Code** in the README) and click
  anything the session listens to; Claude wakes, reads it and acts. Only the
  session that showed the window wakes. It is off unless you start Claude Code
  that way. It needs `mcp-proxy`, which installing Lux for Claude Code now adds
  if you do not have it; `lux doctor` says what is wrong. Lux's tools keep their
  direct connection and are no slower.
- A drawing can be centred in the space it has: set `"align": "center"` on the
  `draw` element. It stays centred when the frame is resized or the text size
  changes, and its clickable regions move with it.
- Named terminal programs can appear in **Projects**. Set `project` in
  `terminals.toml` to choose the checkout and starting directory. Reuse a
  name across checkouts or service folders. The picker distinguishes them.
- Set `folder` on a `[[launcher]]` in `terminals.toml` to group programs
  directly under their host in **Services**. Programs without a folder stay
  under **Terminals**. The keyboard picker includes both.
- Standard buttons can have a fixed width, height or both. Drawings can
  publish the name of a clicked region, so a diagram or game board can be
  interactive without a separate row of buttons. A drawing with regions needs
  a click handler and is refused without one. Update the Hub and Display
  together for protocol 0.13. The terminal protocol has not changed.
- One window shows live terminals from the local Hub and from remote Hubs at
  the same time. Each Hub carries its own terminals' bytes on a second
  connection to the Display, separate from the scenes, so a terminal is only ever
  asked of the Hub that owns it, and each reconnects to the same shell. Update
  the Display and every Hub together for protocol 0.16; `luxd-pty` needs no
  restart. A terminal's name can still be
  changed only for the Display's own machine.
- Terminals draw the icons of Nerd Fonts, which prompts such as Starship and
  file lists such as `eza --icons` use. The icons come with Lux, so no font needs
  installing. Pomicons and Weather Icons are left out: they draw as boxes, or on
  macOS a few of them as unrelated symbols from a system font.
- Terminals stay open when the terminal service is restarted. `lux terminal
  restart` moves running programs, their screens, names and history to the newly
  installed code and prints which terminals it kept. If the new build cannot take
  over, nothing changes and the command says why. `lux terminal restart
  --end-programs` ends every terminal, says which, and fails if the new service
  does not start. `lux terminal uninstall` says which terminals it ended. The first
  upgrade to this version still ends open terminals once, because the older service
  cannot hand them over. Running `install.sh` again keeps terminals open in the
  same way.
- Selecting text in a terminal copies it: drag, double-click a word or
  triple-click a line. Ctrl+Shift+C still works. What tmux, Neovim and other
  programs copy now reaches the clipboard as well, also over ssh. Programs can
  set the clipboard but never read it.
- What an agent shows opens in the agent's own Room. When an agent or a `lux`
  command runs in a Lux terminal, its new frames open in the Room that terminal
  is in. You stay where you are, and that Room's number gets a dot until you
  visit it. Agents inside tmux or on another machine, daemons and applets open
  in the Room on screen. Agents already running pick this up when they restart.
- OpenCode now sends the originating Lux terminal and tmux pane to the Hub
  for Room placement. Conversations on a shared server keep separate hints.
- Pi conversations can now connect to Lux with `/lux:connect`, manage their
  own scenes and subscriptions, and show connection and wake status in Punt
  Panel or the footer. Wake starts off. `/lux:wake` toggles it, `/lux:wake-on`
  lets new input (including the agent's own messages) start billed turns, and
  `/lux:wake-off` stops future automatic turns. The screenshot tool
  returns a PNG to the model without extra prompts. It currently captures the
  entire visible Lux Display.
- OpenCode takes a Lux screenshot without asking, even if your rule for it says
  `ask`. A rule that denies `display_screenshot` still blocks it.
- A terminal's name follows the program running in it. Run `top` and the frame
  reads `top`; quit and it reads `Terminal N` again. A title the program sets is
  used when there is one, and a second `vim` reads `vim (2)`. Terminals opened
  from a launcher keep their name. This needs a restart of the terminal service,
  which closes open terminals.
- Rename a terminal. Press Ctrl+Shift+, (Cmd+, on macOS) or double-click the name
  in a tile's border, type, and press Return; Escape cancels. Your name stays
  until you clear it. An empty name follows the running program again, or gives a
  launcher's terminal its launcher's name back. A name another terminal has is
  refused, with the reason under the field. This needs a restart of the terminal
  service, which closes open terminals. If your keymap file already uses that key,
  Lux reports the clash and keeps it for renaming.

- A picture viewer. A picture shown alone opens in a floating frame of its own
  shape. Turn the wheel to zoom at the pointer, drag to move the picture, or use
  the four buttons: zoom out, zoom in, 100% and Fit. It fits the frame as you
  resize it, until you zoom, and it keeps your zoom when the same picture is sent
  again. A picture in a tab, a column or a pane fills it, and one with a caption
  takes the room the text leaves. In a page that scrolls, the wheel scrolls the
  page.
- Files, a file browser for the repositories where Lux is enabled. Choose
  Services ▸ your machine ▸ Files ▸ the repository: the tree is on the left and
  the document on the right. Links between documents open, Back and Forward
  return to where you were, and typing in the box above the tree finds a file.
  It lists what git would show and never reads outside the repository. Lux
  installs it as a login service; `lux-files uninstall` turns it off for good.
  The menu also picks up, within half a minute, an enabled repository where an
  OpenCode session is connected to Lux or a tool's panel is running, and
  `lux-files status` says how many it knows. If one is missing, run `lux enable` in it once. Update
  the Hub and Display together for protocol 0.14.
- Side-by-side panes with a divider you can drag: a `columns` group with a
  `split_ratio`. Lux remembers where you leave a divider, in tables with a detail
  panel too, also after a Display restart.
- A tree can have a box that finds its items as you type (`filter`).
- A long path can be shortened from its start to fit its pane (`elide`). Resting
  the pointer on it shows the whole text.
- Markdown that is one code listing can take the room its pane has left
  (`fill`), so a long source file scrolls by itself.
- Markdown can keep hidden files out of its images and embeds (`sources.hidden`)
  and find them beside the document (`sources.base`).

### Changed

- Lux and its Python client require Pydantic 2.12 or later in the 2.x series
  to omit empty optional fields from Room messages.
- Find model verification scripts under `scripts/models/` and font preparation
  scripts under `scripts/fonts/`. The bundled fonts are unchanged.
- Move the standalone Go module for `lux-trust` to `packages/lux-trust`
  without changing installed binary or release asset names.
- `frame_ls` and `GET /display/frames` restrict listings to the caller's current
  Room. Use the listing's read-only IDs for inspection. To end your frame,
  use the name you gave it.
- Lux no longer adds rules that make Claude Code ask before turning Lux on or
  off, for you or for an agent. `lux enable` and `lux disable` remove the old
  ones from the settings file of their scope and say so, so run one of them once
  at each scope you enabled. Installing and uninstalling still ask.
- For contributors: the code-quality gates run `punt-oo-ratchet` 0.19.0. The OO
  baseline is rewritten once, with no source change: `max_params`, the longest
  signature, replaces the average, and `complexity_excess` is counted for each
  100 code lines.
- A paused terminal now shows one quiet line, "Typing paused" and
  "Ctrl+Shift+Space to resume", instead of a two-line orange message. It covers
  the last row you can see, or the first when the cursor is on the last, and gets
  brighter if you type while paused. Pausing and resuming no longer resize the program.
- A screenshot now reaches the agent as a picture, wherever the Display runs. An
  agent on another machine used to get a path it could not open. A screen too large
  to send is shrunk, and the reply says so. `lux display screenshot` saves the PNG
  on the machine where you run it and prints that path. Update the Hub and Display
  together for protocol 0.15.
- The Display routes terminal input, resize events, output, and snapshots through
  the local Hub's terminal relay. The separate terminal daemon still owns the
  shell processes. Terminals now need the Hub running on the window's machine,
  and restarting it disconnects them until the window reconnects; their shells
  keep running.
- The Display can no longer be pointed at the terminal daemon's socket. The
  Hub relay is the only path for terminal input and output in a Lux window.

- Floating frames no longer dock to each other. With Tile Frames off, a frame
  dropped on another frame or on the desktop stays where you let go, at its own
  size. Frames that were docked open as separate floating frames. A frame
  dragged to the bottom bar stops above it, with its title bar in sight.
- A click anywhere on a tree row selects it, and a tree scrolls to a newly
  selected row that is out of view, unless you clicked it. The selected row is
  easier to see.
- `make restart` and `make reload` also restart a running Files.
- A program started from a launcher closes its frame when it succeeds, however
  quickly it ends. A program that fails keeps its frame and output, as before.
  End a command that only prints with a pager, such as `df -h | less -+F`.
- `lux terminal status` says how many terminals the service holds and how many
  have a frame in Lux.
- Choose the interface's typeface and size under Lux ▸ Fonts, in the menu bar or
  the World menu. The typeface is Inter or the system's own sans; the size goes in
  steps of one point. The menu stays open while you try sizes, and floating frames
  sized to their content or their picture are fitted again. It replaces Increase
  Font and Decrease Font. Your choices are kept across restarts. Interface text
  you enlarged in an earlier version stays enlarged.
- Choose the terminal's font and size under Lux ▸ Fonts too: JetBrains Mono,
  Inconsolata or the system monospace (Menlo on macOS), in steps of one point and
  apart from the interface's size. A change shows at once in every open terminal.
  Programs are told their new rows and columns and keep running. Your choices are
  kept across restarts.
- Terminals draw in JetBrains Mono, which now comes with Lux, with real bold and
  italic letters. The text is 13 pt on macOS and 12 pt on Linux, so a terminal of
  the same size in columns and rows is a little larger on screen. Terminal text
  no longer changes with the interface font size.
- For contributors: the code-quality gates run `punt-oo-ratchet` 0.15.0, which
  scores `complexity_excess` instead of `avg_complexity`.
- Moving a frame to a Room is now Alt+Shift+number on Linux and Windows. Some
  Ubuntu desktops use Ctrl+Shift+Alt+number to open apps from the dock, so it
  never reached Lux. macOS keeps Cmd+Option+number.
- The Hub and the Display speak protocol 0.12: run `lux display restart` after
  upgrading. Terminals stay open.
- A name too long for its tile's border is cut from the front, so the last part
  stays readable.
- Floating frames dock with the same dash (–) as tiles, between the info button
  and ×. The arrow at the left of the title bar is gone. Double-clicking the
  title bar still docks the frame. A long title is now cut before the buttons,
  from the front, instead of running under them.

### Fixed

- Reopening a window while its previous close is pending keeps the new window
  safe from delayed cleanup. The Python SDK preserves menu click order for
  that window and logs clicks cancelled on disconnect.
- Pairing another machine with `lux-trust accept` no longer stops the Display
  machine's own Hub from starting. That Hub keeps its local connection to the
  Display. A machine that joined another Display still reports a missing key.
  At startup, `~/.punt-labs/lux/logs/lux.log` says which connection the Hub uses.
- Starting or stopping a second terminal service or a second Hub under your
  account no longer closes your terminal windows. A second Hub on another port
  leaves the running Hub's port file alone, while your installed Hub, on port
  8430, always writes it. A second terminal service on its own socket is listed
  apart, as **Terminals (2)**, but its terminals open only under a Hub of its own.
- Floating windows keep their front-to-back order when the Display restarts.
- The Lux window no longer closes and restarts when a floating window comes back
  after more than a minute out of sight, for example in another Room.
- Double-clicking or dragging past the edge of a terminal that a program had made
  narrower no longer ends the Lux window.
- On Macs that resolve their own hostname to a loopback address, `lux-trust
  request` uses the machine's name instead of enrolling the Hub as `localhost`.
- A quickly pressed Ctrl+Shift shortcut is no longer sometimes taken for its
  last key alone, which could send Enter or an arrow to the focused shell, or
  leave a paused terminal paused. Pressing Space before both Ctrl and Shift are
  down no longer resumes a paused terminal (PL-2761).
- Terminals and windows from another machine stay up through a pause in the
  network. Over a direct (TLS) connection, a Wi-Fi pause of two or three seconds
  used to close them all. Lux now waits about 30 seconds, as the operating system
  does, and what you typed or clicked meanwhile arrives when the network does.
  Update the Hub and the Display.
- A slow screenshot fails on its own. One that took longer than its limit, as on a
  busy machine with the Lux window covered, used to break the connection to the
  window, so every terminal and window dropped out and came back. Update the Hub
  and the Display together for protocol 0.19.
- `lux hub install`, `lux display install` and `lux terminal install` work when
  Lux came from Homebrew. They looked for Lux's programs only in `~/.local/bin`;
  now they look there first and then on your PATH. You need not install the
  services again after `brew upgrade`. Run `lux hub restart`, `lux display restart`
  and `lux terminal restart` to use the new version. If a program is in neither
  place, the error says where Lux looked and what to do.
- On a Mac, Option works as Alt in terminals when your keyboard layout is U.S. or
  U.S. International, so Option+B moves back a word instead of typing `∫`, and
  Option+E no longer puts an accent on the next letter. On other layouts Option
  types characters as before. This is what Ghostty does by default.
- On a Mac keyboard layout where Option types characters, such as German, Option+L
  now types `@` in terminal programs that use the kitty keyboard protocol. They
  used to receive it as Alt+@. An accent key, such as Option+E then E for `é`, now
  sends them only the accented letter, not an Alt+E before it.
- Floating windows open at the size of what is in them. A tall window no longer
  shows two title bars, a table beside a drawing keeps all its columns, and rows
  of buttons or checkboxes are no longer cut off. A new window opens a clear gap
  below the menu bar when there is room.
- A message in a narrow pane wraps at the edge you can see. It could run off the
  side, as "Cannot list files" did in Files.
- Terminals from another machine keep working after one of its connections breaks.
  One broken direct (TLS) connection used to cut off every other one, and new
  terminals there said "no terminal connection" until its Hub was restarted.
- The log says which side of a link between two machines failed and why, and says
  so again every ten minutes while it lasts.
- Closing a direct (TLS) connection can no longer let a last message leave
  unencrypted.
- Lux no longer closes its window, or blocks what is in it, because the window
  was busy for a few seconds. The Hub used to stop it after three slow updates in
  a row, which could take ten seconds. It now also waits a full minute, and starts
  again whenever the window takes an update. A window on another machine is never
  stopped and nothing in it is blocked for being slow.
- Double-clicking a terminal's name renames it again on a Mac whose network
  gives it no name of its own. Lux took the backwards address macOS reports
  (`1.0.0.127.in-addr.arpa`) for the Mac's name, and treated its terminals as
  another machine's. On such a Mac, windows forget their saved places once, at
  the first start after this update.
- Typing across a terminal reconnect no longer sends the rest of a command,
  or Enter, to a shell. If a key is discarded because a terminal is unavailable,
  or typed or pasted at one whose program has exited, every terminal pauses and says so. Keys used by a Display shortcut, in the
  terminal picker, or to close the Keys or performance panel with Escape do not
  count. Press Ctrl+Shift+Space in a terminal to
  resume that one. On Linux and Windows a shortcut can no longer be `Mod+Space`,
  which is that chord. Nothing is replayed. A reconnect you did not type across
  needs no action. Keys typed while a resize makes the service send the screen
  again are now delivered instead of dropped. A Hub restart keeps each
  terminal as it was: a resumed one stays resumed and a paused one stays paused.
  When the Display starts, every
  terminal already running is paused the same way, on any machine or profile,
  because keys pressed before then are lost; terminals opened afterwards are not.
  Restart the terminal service (`lux terminal restart`) with this release: an
  older one cannot say how old a terminal is, so all of its terminals start
  paused.
- A terminal opened under a remote Hub no longer fails with "unknown session".
  Terminal errors now name the Hub, including when it has no terminal
  connection to the Display.
- The Lux window no longer closes and restarts when a program shows a table again
  with sorting switched off and different columns or widths after you sorted it.
  Your sort comes back when the table can be sorted again.
- Drawings side by side in a window that sizes itself sit next to each other,
  whatever the text size, instead of far apart. A drawing beside a table takes
  its own width and leaves the rest to the table.
- Buttons, text, tables, drawings and markdown code draw Nerd Font icons and
  almost all emoji instead of `?`, in every interface font and size. Most emoji
  are in colour; signs such as `⚠️` and `⚙️` have the colour of the text.
- Losing a Hub no longer moves typing to a terminal on another machine. The lost
  Hub's terminal stays where it is, marked unavailable, and discards input until
  it returns, you click another window, or you close it.
- The terminal daemon and its menu helper show as `luxd-pty` and `luxd-pty-menu`
  in `ps` and `pgrep`. On macOS the installer now finds a running terminal daemon
  and updates it, or says that it was not restarted.
- Terminals draw most emoji in colour, on macOS and Linux, where many drew blank.
  Lux now ships the Twemoji font for them. On Linux, `❤️` and `⚠️` no longer have a
  `�` after them.
- Terminals on Linux draw the symbols Claude Code uses (`⧉`, `⎿`, `⏵`, `⏺`), and
  most other arrows, shapes and maths symbols, instead of `�`. Lux now ships the
  Noto Sans Symbols and Noto Sans Math fonts for them.
- An open terminal reports a disconnected stream during a Hub restart instead
  of asking you to enable the still-running terminal daemon.
- A wrapped cell in a markdown table no longer has an empty line between its
  lines.
- Markdown files that embed each other many times no longer freeze the window.
  A page that would expand more than 256 embeds, or 2,000,000 characters of
  them, is shown with its embeds as written, and `lux error ls` says why.
- `lux status`, `lux doctor` and the MCP `status` tool say when a repository's
  Lux folder cannot be read, instead of failing with a traceback.
- Opening a web link from a markdown page no longer writes the page's name to
  the log.
- Drawings now grow with the interface text size and the desktop scale, as the
  text around them does.
- Showing or updating a drawing now rejects an invalid `bg_color` instead of
  painting it white. Use `#RRGGBB` or `#RRGGBBAA`, as for drawing commands.
- A click between two rows of a tree selects a row. Only the height of the text
  took clicks before, so about three clicks in ten did nothing.
- OpenCode stops sending cancellation notices for finished Lux operations
  when the conversation closes. Interrupting a pending receive still cancels it.
- A tree beside other content no longer closes the Lux window when a folder with
  64 or more files is open in it.
- Text you scroll in a tiled frame no longer draws over the frame's name.
- A log in a short tile fits it: one scrollbar, and the last line is whole.
- Typing in OpenCode inside a Lux terminal no longer enters every character
  twice. It happened in programs that use the kitty keyboard protocol, when the
  desktop's input method delivers a character shortly after its key.
- Turning on Lux wake in OpenCode authorizes delivery in that conversation
  under an `ask` rule, including after reload. Explicit denials remain in
  force and appear in the sidebar. Wake-off restores normal prompts.
- Local developer upgrades of Lux refresh a managed OpenCode plugin along
  with the CLI. Isolated tool builds leave the normal registration alone.
- The last line of a finished terminal, such as `[process exited: status 1]`, no
  longer loses its closing bracket when the terminal is exactly as wide as it.
- The first click on a program's menu entry works after Lux restarts. Before,
  it did nothing and the second click opened the window. A window you closed
  still stays closed until you ask for it. Programs that ship their own copy
  of the Lux client, such as Vox, get this when they update it.
- A program that builds a new Lux client for each update no longer loses the
  update it made while Lux was restarting, and a client that stays open
  follows Lux to a new port.
- Terminal mouse clicks now reach the row and column you see, including
  controls at the bottom of Textual applications and cells drawn at fractional
  font sizes. Programs that request pixel tracking also receive motion inside
  a cell.
- Typing keeps going to your terminal after you click a document, table, picture
  or button. Before, the click swallowed it until you clicked the terminal again.
  Ctrl+C reaches the terminal too, unless the frame you clicked shows selected
  text; then it copies.
- You can see where typing goes. When the selected frame takes no typing, the
  terminal that does has a thin line inside its border and a filled cursor. The
  cursor is hollow while Lux is not the active window.
- A very tall or wide picture no longer closes the Lux window. One larger than the
  graphics card can hold is shrunk to fit.
- A picture sent without a size keeps its shape. Before, it was squeezed into 200
  by 150.
- A phone photo stands upright.
- A picture that cannot be shown says so, or shows its alt text, in a frame of that
  text's size, and `lux error ls` names it. Shrunk pictures keep their thin lines.
- On macOS, session start no longer fails when the plugin's list of old command
  copies is missing or broken. It says so and carries on.
- `make check` runs on a Mac. The OpenCode plugin's build finds npm in a Homebrew
  directory, and the unit tests no longer assume Linux.
- Disconnecting Pi or OpenCode no longer sends cancellation requests for
  completed Lux operations, which could cause Hub errors during teardown.
- `install.sh` no longer fails when OpenCode has only just started. The check
  waited 6 seconds for OpenCode to load Lux, and a busy machine needed 34.
  `lux doctor` now waits up to a minute for each step, and `install.sh` checks
  again while OpenCode is still loading.
- Closing a terminal now hangs it up even while newer terminals are open. Before,
  each new terminal's program also held a handle on the older ones, so a program
  that had left the closed terminal's process group could keep running.
- A floating frame Lux places stays between the menu bar and the Room bar, also
  when its content grows or the Lux window shrinks. Once you move or resize it,
  Lux leaves it where you put it.
- Braille characters, which programs such as `btop` use for graphs and
  spinners, draw in a Lux terminal on macOS instead of a missing-glyph mark.
- So do `⎿`, `⏵` and `⏺`, which Claude Code uses, and `⧉`.
- A symbol such as `■`, `▲` or `▼` in a Lux terminal shrinks to its cell, so the
  rest of the line stays in its columns.
- Greek and Cyrillic text in a Lux terminal on macOS is one cell a letter, at
  close to the height of the Latin text beside it.
- The tails of letters such as g, p and y are no longer cut off in tile borders.
- A shell opened in Lux no longer inherits `TMUX` variables from the terminal
  service, so tmux starts in it normally.
- A Lux shortcut held down no longer types into the terminal it moves to.
- Lux connects to its window at once after a restart, also when the network is
  slow. Before, one lost DNS reply left the window empty for about 5 seconds.
- A table heading sits over its column: right over right-aligned numbers, centred
  over centred text. Before, every heading was on the left.

### Security

- Update vulnerable transitive npm dependencies in the Pi and OpenCode plugins.

## [0.41.0] - 2026-12-26

### Added

- Name a Room. Press Ctrl+Shift+. (Cmd+. on macOS) or double-click its number,
  type up to 24 characters and press Return. Escape cancels, and an empty name
  removes it. The name shows beside the number and in **Move to Room**, and is
  kept across restarts. A named Room stays in the bar while it is empty. In
  `keymap.toml` the action is `name-room`.
- The mouse wheel over the Room numbers switches Rooms: down for the next, up
  for the previous, stopping at the first and last.
- Your layout survives a restart of the Lux window. Tiles return to their Room
  and split, floating frames to their place and size, docked frames to their
  order, and the Room you were in is on screen. A frame that is late or gone
  takes no space until it returns. A frame that was closed opens as new.

### Fixed

- Upgrading Lux while OpenCode runs no longer unloads the Lux plugin or fails
  the installer with `OpenCode registration`. OpenCode drops a plugin whose
  link changes target until it restarts, so each release now has its own link,
  `punt-lux-<release>`. The upgrade removes the old one.

## [0.40.0] - 2026-12-25

- Projects lists OpenCode conversations by title. Renaming a conversation
  updates its entry, and matching titles receive separate numbers.

### Added

- Rooms: spread your frames over several screens. Lux starts with four, shown as
  numbers at the left of the dock bar, and goes up to ten. Ctrl+Shift+1 to 9, or
  0 for Room 10 (Cmd+digit on macOS), goes to a Room. Adding Alt (Cmd+Option on
  macOS) moves the selected frame there while you stay where you are. You can
  also click a number, right-click one to move the frame, or use **Frames ▸ Move
  to Room**. In `keymap.toml` the actions are `room-1` to `room-10` and
  `to-room-1` to `to-room-10`. Rooms are not yet kept across a Display restart.
- `lux display state` reports the Room of each frame.

### Changed

- The dock bar is always shown, not only while a frame is docked.
- **Dock All** and **Tile All** act on the Room on screen. Tile All also brings
  every docked frame into it. The Frames menu lists the frames of every Room and
  marks those in another Room with its number.

### Fixed

- `install.sh` and `lux doctor --host opencode` no longer fail because the
  Display window is closed or the OpenCode release is untested. Both are shown
  as notices. A missing registration, a wrong plugin version, an unreachable Hub
  or a Display that is running but not answering still fails.

## [0.39.0] - 2026-12-25

### OpenCode

- `sh install.sh --plugins opencode --no-display` updates the Hub and plugin
  without registering or restarting a local Display. Use it with an existing
  SSH forward. `lux doctor` recognizes OpenCode 2.6.6 alongside 2.6.4.
- `lux doctor --host opencode` reports registration drift. Use `--json` for
  check results, required flags and totals, including when a check fails.
- `/lux/wake-on` and `/lux/wake-off` set wake explicitly. `/lux/wake` and
  the sidebar toggle the saved choice directly. Reconnect restores this
  conversation's topic subscriptions and checks a fresh input boundary before
  enabling automatic turns. Disconnect pauses delivery without clearing settings.
- `sh install.sh --plugins opencode` installs Lux and updates OpenCode's
  `plugins/punt-lux` link. Checkouts no longer need a version-specific path.
- `/lux/connect` remembers the checkout and terminal profile. Lux restores the
  connection after reloads and retries outages indefinitely with exponential
  backoff capped at 30 seconds. `/lux/disconnect` stops automatic connection
  and releases the current conversation. Other live connections stay open.

### Added

- Dock and undock from the keyboard. Ctrl+Shift+Alt+S (Cmd+Option+S on macOS)
  puts the focused frame, tiled or floating, in the dock. Ctrl+Shift+S (Cmd+S)
  brings back the last frame you docked, and again the one before it. In
  `keymap.toml` the actions are `dock-frame` and `undock-frame`.

- Programs in a terminal learn whether Lux is Light or Dark. One that asks its
  terminal for colours gets the theme's, and one that asked to be told of
  changes (terminal mode 2031) is told when you switch. An attached tmux is
  given the new colours too, so programs that ask inside it get the right
  answer. A program locked to its own theme keeps it, and one that only asks at
  start keeps what it drew until you restart it.

- Start a terminal from the keyboard on any machine. Ctrl+Shift+Alt+Return
  (Cmd+Option+Return on macOS) opens **New terminal**, a panel listing your hosts
  and what each can start. It opens on the selected frame's host with Shell
  chosen, so Return alone starts a shell there. Up and Down move, Tab or Left and
  Right change list, Escape cancels, and a double click starts. In
  `keymap.toml` the action is `pick-terminal`.

- Terminal launchers. List programs in `~/.punt-labs/lux/terminals.toml`, one
  `[[launcher]]` table each with a `name`, a `command` and an optional `cwd`.
  They appear at Services, your host, Terminals, after New terminal, and clicking
  one opens a terminal running it. The menu follows the file while Lux runs:
  launchers you add, rename or delete change there. A file with a mistake keeps
  the last good list, and a bad entry is skipped alone. The menu then shows
  "terminals.toml: 2 problems"; click it to read what to fix.

- `lux terminal launcher add`, `ls` and `remove` manage that menu while Lux runs,
  and so do three MCP tools, REST routes and `client.terminal`. Adding is off until
  you put `allow_runtime_launchers = true` above the first `[[launcher]]` in the
  file. An added launcher lasts until the terminal daemon stops, and `add` prints
  the table that keeps it. `--host` reaches another machine's menu, and `hosts` in
  a `[[launcher]]` table limits it to the machines it names. The menu marks an added
  launcher "(added)". `--cwd` sets its directory; a relative one means the
  directory you run the command from. Upgrading needs `lux terminal restart`,
  which ends the programs in your open terminals.

- Lux remembers your settings. Theme, Tile Frames, Frame Names, Always on Top,
  Borderless, opacity and font size are saved in `~/.punt-labs/lux/display.toml`
  and are back when the window restarts. If saving fails, your choice still
  applies and Lux keeps trying.

- A click that starts no terminal opens a frame saying why.

- A launcher whose program is missing, fails, or exits within 5 seconds keeps
  its frame, with the program's output and `[process exited: status N]`, until
  you close it. So does a terminal whose directory cannot be entered or whose
  shell cannot be run. A program
  stopped by Ctrl-C (SIGINT or status 130) still closes its frame.

- `lux callback unregister` removes a menu callback you registered. It is also an
  MCP tool, a REST route and a client method.

- OpenCode's Lux sidebar shows connection status, wake and this conversation's
  scenes. Closing a frame in Display removes its scenes from the owner's
  sidebar. Click the heading to collapse it. Use `/lux/connect` to connect
  or refresh the list on older Hubs. `/lux/wake` toggles automatic model turns for new
  input. Wake defaults to off. Notifications carry no answers and leave input
  queued for `topic_recv`. Older Hubs retain manual receive.

- Keymap file. Every Display shortcut (new terminal, close, move focus, swap,
  toggle split, full screen, float) can be changed in
  `~/.punt-labs/lux/keymap.toml`, for example `new-terminal = "Mod+Y"` under
  `[keys]`. `Mod` is Ctrl+Shift, or Cmd on macOS. An action left out keeps its
  default. A chord given to two actions, or an unknown name, shows in
  `lux error ls` and the default stays. The Keys panel shows the keys that work.

- `/lux/` opens a searchable OpenCode command picker. Use `/lux/refresh`
  to see the current owner's pending count and Display response without
  consuming an event. Set a per-conversation wait for `/lux/topic-recv`
  or collapse the sidebar to one line.

- Select local Claude Code, Pi, OpenCode and Devin integrations with
  `sh install.sh --plugins`, preview with `--dry-run`, and remove selected
  registrations with `lux uninstall --plugins`. Use `lux doctor --host opencode`
  to check the current checkout independently of Claude Code.

### Changed

- The Hub to Display protocol is 0.11 and the terminal wire version is 9. After
  upgrading, run `lux terminal restart`; until then no terminal connects. It ends
  the programs in your open terminals, so the installer reminds you instead of
  doing it. In a source checkout, `make restart` restarts every part.

- A terminal that cannot connect because Lux and the terminal daemon are on
  different versions names the command that fixes it, and the message wraps instead
  of being cut off. When the Hub refuses a Display on another version, agents, the
  CLI and `lux display restart` say which side is older and what to run, not "not
  running". The installer also says when it left a running Display on the old version.

- Lux has its own two themes, **Dark** (default) and **Light**, under Lux >
  Settings > Theme. Every part of the window follows them, open terminals
  included: menus, tables, forms, plots, markdown and logs. The other library
  themes are removed.
- The menu bar, the dock, borders and spacing grow with your desktop's scale and
  Lux's font size.
- Floating frames, menus and dialogs cast a soft shadow, and fields and buttons
  have a clear edge.
- Terminal text too close to its background is darkened or lightened until it
  reads, and keeps its hue. This now covers every colour a program can set.
- A tile's name is dim up to its last part, which is bold on the selected tile.
  The selected border is black in Light and white in Dark.

- One word for the box on screen: the Windows menu is now **Frames**, so the bar
  reads Lux, Projects, Services, Frames, Help. "Window" means only the Lux
  window itself; "tile" is no longer a noun, so Lux shows tiled and floating
  frames. The Frames menu no longer lists the keyboard commands (Close, Float,
  Full Screen, Focus, Swap, Toggle Split); they work from the keyboard and the
  Keys panel lists them, grouped as Frames, Focus, Layout and Display, with
  Float / Tile Frame as one entry. The Frames menu is now Dock All, Undock All,
  Tile All, a rule, then one entry per frame, docked ones marked with a down arrow
  ("Deploys ▾"). Tile All replaces Fit All: it undocks every frame and tiles every floating
  one, and Fit All's grid is gone. Clear All, Close All and Reset Size are
  removed. Lux ▸ Settings keeps Tile Frames and Frame Names. The dock is
  described as docking and undocking, not minimizing.

- A floating Keys panel lists every Display shortcut, grouped, as you press it
  on your system. Open it with Ctrl+Shift+K (Cmd+K on macOS) or Help > Keys;
  press the shortcut again or Escape to close it. It reads the same key map as
  the keys themselves, so a `keymap.toml` override shows there. The Frames
  menu no longer shows a key beside its items. A new shortcut, Ctrl+Shift+N
  (Cmd+N), shows or hides the frame names; both new actions are named
  `toggle-keys` and `toggle-names` in `keymap.toml`. A `keymap.toml` that moves
  New terminal to Mod+K or another action to Mod+K or Mod+N now clashes with
  these defaults and is refused until you pick another chord.
- The Services menu lists one submenu per host, then one per daemon by the
  friendly name it declares. Terminals is no longer a top-level menu: New
  terminal is at Services, your host, Terminals. A daemon that declares no
  friendly name shows its program name.
- A tile shows its name set into its top border line, always visible and taking
  no row from its content. The hover chip now holds info, minimize and close, and no
  name; info opens the same popup a floating frame shows.
- Frame Names is a switch, on by default, that shows or hides the names in the
  tile borders. It and Tile Frames now live under Lux > Settings; Tile Frames
  moved there from the Windows menu.

### Removed

- The terminal element's `command` field. It started nothing. A scene that sends
  it is now refused, with a message that says to add a `[[launcher]]` to
  `~/.punt-labs/lux/terminals.toml`.

### Fixed

- Help > Performance stays above your frames. A click on a tiled frame used to
  hide it. Choosing it again brings it to the front, Escape or Close Frame shuts
  it, and it opens in the middle of the window.

- A frame you floated or tiled by hand keeps that choice through the dock. It used
  to come back the way it first opened.

- `lux scene clear ""` is refused. An empty scene id used to clear every scene you
  own, for example from a script with an unset variable. A scene id may now
  contain a slash, such as `docs/readme.md`, in every `lux scene` command.

- A frame, tab or stacked title that contains `##` shows in full. Everything
  after the `##` used to be hidden.

- A floating frame stays where you put it when its title changes. It used to jump
  back to the top left. A renamed tab stays selected and a renamed stacked section
  stays folded.

- Double box lines in a terminal join cleanly too, in every font.
- Solid box lines, blocks and shades in a terminal join cleanly at every font size and
  desktop scale. Borders, side bars and logos no longer show gaps, notches or
  clipped edges.

- A terminal ends when its program does, even if a background job still holds
  it open. The frame used to look alive and ignore typing.

- Commands such as `yes | head` end quietly in a terminal instead of reporting
  "Broken pipe".

- Frame names use the friendly name a daemon declares: a terminal is named
  `Terminals :: Terminal 1`, not `luxd-pty :: Terminal 1`. When a daemon
  declares a new name, its open frames take it.
- A key typed into a Lux terminal echoes sooner: the terminal daemon now wakes
  the moment a program prints instead of waiting out its 5 ms poll. Idle CPU is
  unchanged because a finished or closed program no longer wakes the daemon.
- After the terminal daemon restarts, the windows of its old terminals no
  longer stay on screen as failed tiles ("unknown session"), and a new terminal
  no longer shares a title with one of them. The new terminal helper now closes
  every terminal window it owns for a session the daemon does not, including
  windows written by an older release's daemon (which declared no friendly name).
- Closing the × of a terminal window whose shell the daemon no longer holds now
  removes the window. It used to answer "end accepted" and leave the tile on
  screen.
- A killed test run no longer leaves a terminal daemon, its shells and its menu
  helper running: the restart rig's processes die with the run that started them.
- A frame that was tiled, then removed, and later shown again as a floating
  frame now opens fitted to its content, as on its first appearance, instead of
  at the old tile's width and place.

- A tile floated with Ctrl+Shift+T now opens fitted to its content, as a frame
  shown floating does, instead of at a centred 60 percent of the window. A frame
  you moved or resized while floating still returns to the rect you gave it.
- A frame sized to its content fits again after you change the theme.

## [0.38.0] - 2026-12-22

### Added

- Floating by default. A frame sent with the `floating` frame flag opens as a
  small floating window at its declared or content size, above the tiles,
  instead of taking a tile. Use it for control panels such as Vox's. The flag
  is read once; Ctrl+Shift+T still toggles any frame. Floating frames now stay
  above tiled frames, even after a tile is clicked or selected by key; floats
  that overlap keep the order you focused them in.

- OpenCode includes all 28 Lux command definitions and 12 skills. Type
  `/lux/` for completion. Native operations such as `/lux/scene-show` run
  without a model turn. The terminal shows compact results and previews
  local screenshots in grayscale. Claude Code keeps its `/lux:` names.

- Native OpenCode support for separate Lux forms, menus and event inboxes
  per conversation. Use `/lux/status`, `/lux/enable`, `/lux/disable` and
  `/lux/ping` in the terminal. The `enablement` tool accepts
  `integration: "opencode"` to change checkout markers independently of
  Claude Code settings. The Hub supports WebSocket listeners that leave
  subscribed events in the owner's MCP inbox.

- Minimal tiles. A tiled frame has no title bar: a 2 px border, bright on the
  selected tile and dim on the others, with square corners. Moving the pointer
  into the top strip of a tile shows a small chip with the frame's title, a dock
  button and a close button. Floating frames keep their title bars.
- Tile keys. Ctrl+Shift+Return (Cmd+Return on macOS) opens a new terminal,
  Ctrl+Shift+W closes the selected tile, and Ctrl+Shift+arrows move the
  selection. Ctrl+Shift+Home/End/PageUp/PageDown swap tiles, J toggles the
  split, F full screen, T float. A terminal never receives a claimed chord, and
  still receives plain Ctrl+C and every other key; C and V under the modifier
  stay the terminal's copy and paste. The Windows menu lists each action with its
  chord. A callback registration may carry a `shortcut` (`Mod+Return`), which the
  Display binds to the menu item.
- Frames tile. A new frame splits the selected tile, side by side when the tile is
  wider than tall and stacked otherwise, and takes the selection, shown by a
  bright border. Closing a tile gives its space to its neighbour. The pointer
  selects a tile when it moves onto it or clicks it. Typed keys reach the most
  recently selected frame that reads them (a terminal, an input, a table), even
  while a frame that does not read keys is selected. Windows > Tile Frames turns
  tiling off, which leaves every frame floating and movable again; Fit All applies
  to floating frames only.
- A markdown element now takes the options `rich_md` exposes: `dialect`
  (subscripts, superscripts, hard breaks, wikilinks, `headings` plain, foldable
  or opening folded, and switches for LaTeX, autolinks and highlight), `document`
  (contents panel, Ctrl+F search, narrow width, scroll animation and anchoring),
  `fold` (first paragraph with a "More..." control and its animation), `sizes`
  (body size, heading factors, code factors; never a font file), `sources`
  (`files_root` for image files and `![[file]]` embeds, `image_urls` for image
  downloads), `fenced` (`csv`/`tsv` blocks as tables) and `selectable`.
  `scene_update` takes each of those keys. Clicks on a `[[wikilink]]` and on a
  heading reach the agent as `wikilink_clicked` and `heading_clicked`, beside
  `link_clicked`. Image files, embeds and image URLs are off unless the element
  asks, and stay inside the directory it names; downloads connect to the public
  address they checked and re-check up to three redirects. A refused file, a failed
  download or an unparseable table reaches `error_ls` once. A frame around a
  document has no scrollbar of its own. Scenes that set none of these encode as
  before. The protocol version is `0.10`: a Display on `0.9` must be restarted.
  The capability matrix is in DES-126 and the `scene-markdown` skill.
- Markdown paints in `rich_md`'s own look (its typography, spacing, heading rules,
  code line numbers and copy button, LaTeX, Mermaid, admonitions, task lists),
  with a DejaVu subset only as a glyph fallback. A markdown frame opens at reading
  width and as tall as its content up to the work area, and keeps a paragraph gap
  from neighbouring elements.
- `demo-stack list` prints every demo stack on the machine (root, age, Hub URL,
  and whether each recorded process is alive), whichever checkout started it.
  `demo-stack stop --root <dir>` and `stop --all` stop stacks found that way,
  signalling only recorded pids that still run the recorded program. Each stack
  now keeps its own copy of its state in `/tmp/lux-demo-*/state.json`, so a
  forgotten stack from a deleted worktree can no longer run unseen. A stack
  started before that change, with no `state.json`, is found by the
  Xvfb, `luxd-hub` and `luxd-display` processes running from the stack root and
  stopped the same way; a shell or editor sitting in that directory is left alone. A recorded pid that another process has reused counts as
  already exited and is never signalled. `start` clears a record whose stack was
  stopped from another checkout, and `status` says the stack is gone.

### Fixed

- A frame that floats by default and is sized to its content (Vox's music
  player) no longer comes back taller than its content, with an empty band
  below it, after Ctrl+Shift+T tiles it and Ctrl+Shift+T floats it again. It
  returns at the size it last floated at, including a size you dragged it to.
  A frame you resized and then minimized to the dock bar keeps that size when it
  comes back, and a tiled frame freed by turning tiling off takes its content
  size instead of keeping its tile's.

- `lux display restart` no longer reports a failure when the Display came
  back behind a hidden or idle window. An idle Display paints, and so answers
  the Hub, about once a second; each readiness check now waits 2.5 s instead
  of 0.5 s (PL-2239).
- The test suite runs with a private home directory, so tests no longer
  write fake-Display records into the user's real `~/.punt-labs/lux/logs/lux.log`
  (PL-2239).
- A restored window is pulled fully inside its monitor's work area, not just
  sized to fit it. A terminal frame that shows tabs opens with room for the tab
  bar, so its terminal still has 40 rows.
- A saved window size larger than the current screen is capped to it, so the
  title bar can no longer open off-screen. A window geometry that cannot be read
  is logged once instead of raising on every frame.
- The default window never exceeds the screen it opens on: the 1200x800 floor
  gives way to a smaller work area. View > reset size uses the monitor the
  window is on.
- Lux UI text is crisp instead of fuzzy: the primary and symbol fonts load with
  FreeType's auto-hinter forced on. Text is about 4% wider.
- Resizing a terminal frame no longer fights you. A terminal frame has no
  content-sized height (the terminal fits its grid to the frame), so it keeps
  the size you drag it to from any border or the corner grip. Dragging the
  corner grip of any content-fit frame now counts as your own resize, as an
  edge drag already did.
- A new terminal frame opens sized for 132 columns by 40 rows of the terminal
  font, frame chrome included, unless the scene declares a `frame_size`.
- The Display window no longer opens too small. With no saved geometry it
  opens centred at 70% of the usable width and 80% of the usable height of the
  monitor (screen minus taskbars and docks), never below 1200x800. The View
  menu's reset size returns to that same default.
- The Display remembers where you left its window. Size and position are
  saved to `~/.punt-labs/lux/window.json` while the window is open, so they
  survive a restart or a supervisor-driven stop, and a saved size always wins
  over the default. A saved position that is no longer on an attached monitor
  is ignored and the window opens centred.
- `make reload`, `lux hub restart`, `lux display restart` and the install port
  check no longer pick a stray same-named process (a demo-stack Hub or Display
  with a lower pid) as the service. Each now identifies the process by the
  service's own record: the Hub's pid file, the Display's socket owner. A
  restart that took a second no longer reports "luxd did not come back within
  30s", and the Hub's own port 8430 is no longer called foreign.
  A failed Hub restart now reports the pid file's record and the running pids.
  When a process of the Hub's name holds port 8430 but the pid file does not
  name it, the port check says so and names the pid file.
- `lux doctor` and `lux display serve` tell users to install the display
  extra with `uv tool install 'punt-lux[display]'` instead of `pip install`.

### Changed

- Interface text and markdown share one typeface and size: Inter (bundled, SIL OFL, four
  faces) at 10.5 pt, 14 px on Linux and 13 on macOS. The hidden 1.1 interface zoom is
  gone (`font_scale` defaults to 1.0) and the terminal keeps its look. A markdown
  `sizes.regular_size` now defaults to the interface size. A markdown frame is as wide
  as its content: a small table, a short code block or a two-line note no longer
  gets a page-wide frame, and a csv or tsv table looks like a pipe table.
- The `markdown` element renders through `imgui_bundle.rich_md` (imgui-bundle
  1.93.101). Text is selectable and copyable (Ctrl+C, right-click menu), tables
  show per-column alignment, fenced code is syntax-highlighted, `#heading` links
  scroll inside the element, and Ctrl+F searches. Markdown keeps `rich_md`'s own
  typeface, size and spacing (Roboto, with DejaVu merged in for arrows, check
  marks and maths signs), draws inline and display LaTeX, Mermaid diagrams,
  callouts, task lists and `<details>`, and a markdown frame opens at a page's
  reading width and as tall as its content up to the work area, so a table does
  not break inside words and a long page needs no resize. A note of a few
  short lines opens narrow. An anchor that matches no heading still reaches the agent
  as `link_clicked`.
- punt-service: `ServiceManager` subclasses must pass `record=` (a `PidRecord`,
  the service's own pid record) to `ServiceManager.__new__`. `PidRecord`,
  `NoPidRecord` and `ServiceProcess` are now exported, and `pgrep_pid` is
  replaced by `pgrep_pids`.
- Breaking: the `list_frames` MCP tool is now `frame_ls`, and the plugin
  command `/lux:list-frames` is now `/lux:frame-ls`. There is no alias; the
  usage-telemetry operation name changes with them (PL-2315).
- Breaking: the visual skills are renamed `lux:scene-chart`, `lux:scene-table`,
  `lux:scene-list`, `lux:scene-tree`, `lux:scene-log`, `lux:scene-files`,
  `lux:scene-markdown`, `lux:scene-form`, `lux:scene-progress` and
  `lux:scene-dashboard`. The `/lux:scene-table` command is gone: the skill of
  that name takes its place and accepts the same arguments (PL-2315).
- Breaking: `/lux y` and `/lux n` are removed; `/lux` takes `enable`,
  `disable` or no argument. Set the display preference with
  `lux display mode on|off --repo <path>`. `lux display mode off` does not close
  the window; an agent should call `scene_clear_all` to close it. Run
  `lux enable --refresh` so the deposited guide stops offering `/lux y`
  (PL-2315).

### Removed

- Breaking: the bundled beads applet. The `lux-beads` program and the `lux beads`
  command are gone, with the hidden `lux hook applet-event` verb, and the
  session-start hook no longer starts an applet. Run
  `bd` directly for the issue board. The applet support library
  (`punt_lux.applets`) stays for tool-owned applets such as vox's music player
  (PL-2316, DES-121).
- The unused `punt_lux.kernel.runtime` module (`CodeExecutor`, `RenderContext`,
  which ran agent-supplied Python) is removed from `punt-lux-client`.
- Unused `punt-lux-client` modules under `punt_lux.wire.model`: `event`
  (`ElementAdded`, `ElementRemoved`, `ElementUpdated`), `snapshot`,
  `subscription`, `inspectable`, `anonymizable`, `codec_protocols` and
  `_typing`, plus `MessageRegistry.serializers`,
  `AbcElementRegistry.leaf_kinds`, `EventHandlerHost.remove_handler`,
  `DrawCommandDecoder.registered_kinds` and `HubScopedStore.purge_hub_not_in`.

## [0.37.0] - 2026-12-16

### Added

- `make demo-stack` runs an isolated Hub and Display on a virtual X screen so
  an agent can show scenes, click, press keys and take screenshots without
  touching the operator's Lux. See `docs/demo-stack.md`.
- The `lux:form` skill asks the user for several answers at once: show a form
  whose Submit button publishes a topic, wait for the click with `topic_recv`,
  then read the answers with `scene_inspect`.
- `topic_recv` takes `timeout_seconds` (0 to 60; 0, the default, polls) and
  waits up to that long for the next event. A wait never takes an event it cannot return,
  ends when the session ends, and says when the session has lapsed. Events a
  cancelled wait hands back return to the inbox in publication order. When one
  returns to a full inbox, the newest queued event is dropped, even one an
  earlier cancelled wait handed back; the returned event is never the one dropped.
- The `lux:table` skill shows a plain data grid. Tables gain `column_align`
  (left, right or center per column), `column_colors`, `column_widths`
  (relative stretch weights) and `cell_styles`: per-cell text and background
  colours keyed by the row's `key_column` value, so a style follows its row
  when the user sorts. A style naming a row the table does not have is
  refused when it is set; a style whose row is later filtered out or patched
  away waits until the row returns.
- The `lux:dashboard` skill builds a dashboard with `scene_show`: two to four
  metric cards side by side, with a chart and a table when asked for, in a frame
  sized for them.
- The `lux:markdown` skill shows a document in a frame and answers link clicks.
  A click on an `http` or `https` link opens the browser; any other
  link (`mailto:`, an anchor, a relative path, `file:`) reaches the agent as a
  `link_clicked` event on the topic the block's handler publishes. Markdown
  headings are drawn larger by rank.
- The `lux:progress` skill shows a long task as a progress bar: show it once,
  patch `fraction` and `label` per step, and leave the frame open on the done
  line. The percentage shown when no label is set rounds half up, so 0.125
  reads 13%.
- The `lux:tree` skill shows a hierarchy the user can explore and click. A
  tree node takes a `color` (`#RRGGBB` or `#RRGGBBAA`) and an `open` flag, and
  a tree with a `node_selected` or `node_toggled` handler publishes the clicked
  node's `id` to the agent. The Hub owns each branch's open state: when the
  user opens or closes a branch the Display reports it, and `scene_inspect`
  shows it.
- The `lux:list` skill shows a list the user searches as they type. The
  `scene_table` search box now refilters about a tenth of a second after the
  last key, with no Enter. An `input_text` takes `commit: "live"` to fire
  after each pause in typing; the default `"on_commit"` still fires once on
  Enter or when focus leaves.
  A colour edit waiting for its echo no longer breaks display-state queries, a
  display-state fault names only the reply section, and the list skill asks for
  a unique key per row. Switching an input from `live` to `on_commit` cancels its
  pending debounce; the edit still commits on Enter or when focus leaves, and a Hub that never echoes keeps at most eight commits
  queued for an input.
- The `lux:chart` skill draws bar and line charts from a short recipe. A
  `plot` axis object (`x_axis`, `y_axis`) takes `categories`, `integer_ticks`
  and `padding`, and `interaction: "static"` makes a chart the user cannot pan
  or zoom. Ticks fall on round numbers, bars start at zero, and
  a single named series shows its legend. Fractional values on an axis marked
  `integer_ticks` are refused when the scene is shown.
- The `log` element shows a long, levelled log: errors in red, warnings in
  amber, a filter box and a minimum-level menu, painting only the lines in view,
  and following the newest line until you scroll up. Agents grow it with
  `scene_update` `append_lines`, which sends only the new lines to the Hub. The
  `lux:log` skill covers when and how to show one. A line with a line break is
  stored as one line per text line.

### Changed

- No two nodes of a `tree` may share an `id`, including display-only trees,
  because the Hub records each branch's open state by id. A tree that repeats
  an id is refused when it is shown or patched. Every node still needs an `id`
  only when the tree is selectable or has a handler.
- Agents now receive their own scene ids in every published event, including
  `row_selection_changed` and `link_clicked`, instead of the Hub's internal
  store key.
- The Hub/Display Ready version is now `0.8`: a tree registers a `node_toggled`
  handler bucket and a markdown block a `link_clicked` handler, which an older
  Display rejects, so a running Display from an older release refuses scenes until
  it is restarted with `lux display restart` (or `make restart` in a source
  checkout).
- The **Projects** menu lists only repositories. A program with no repository,
  such as vox's daemon, is listed under a new **Services** menu
  (`["Services", "voxd"]` in `menu_ls`), and the terminal service's **New
  terminal** is the one item of a new **Terminals** menu. The bar reads
  Lux, Projects, Terminals, Services, Windows, Help; a menu with no entries is
  not shown. Frame titles are unchanged (`voxd :: Music`). This amends DES-103
  decision 2 (DES-117).
- The Projects menu is composed once, when a Hub's menu arrives or a Hub leaves,
  and the menu bar and `list_menus` read that same tree. A project's title no
  longer changes while it is listed: a Hub or machine joining or leaving never
  renames it. A newcomer takes the number its Hub put in its label when no
  listed project reads as that, across every machine, and otherwise the next
  free number; newcomers from one Hub are numbered in the order of that Hub's
  numbers, so a Display that restarts or a Hub that reconnects shows the titles
  `menu_ls` shows. Nothing is promoted to a freed plain name, on the Display or
  on the Hub. The machine's name leads every title (`mac :: lux`) exactly while
  two or more machines are listed, and no title otherwise. A command label a
  listed project holds does not change either. Titles and item labels are
  compared by what shows on screen: composed, without format characters,
  Hangul fillers or trailing space, and with a no-break space read as a space,
  so labels that differ only by those are numbered.

- The **Clients** menu is now **Projects**, grouped by repository checkout. Every
  session in one checkout on one machine shares one submenu; entries that read
  the same are numbered (`Beads`, `Beads (2)`). Two checkouts with the same
  directory name stay separate (`lux`, `lux (2)`). One path on two machines
  is also separate: it shows as `host :: lux` for each machine once both are
  visible, not as `lux (2)`. `menu_ls` returns the nested tree
  `Projects` > `lux`; the Display's `list_menus` query reports each entry's path
  as `["Projects", "lux"]`. There is no `Clients` alias (DES-103).
- A Projects submenu declares its project (the checkout, or for a headless
  client its session key) and its name before any number. The Display merges the
  submenus of one checkout that several Hubs on a machine relay into one, and
  numbers projects on the name before any number. A repository at `/` is the
  checkout `/`, so sessions there share a submenu.
- A Hub starts on a machine whose name is not ASCII, has a control character,
  or has a label over 63 characters: it declares the name as punycode, or
  `localhost` with a warning logged once. A name it could always declare is
  unchanged.
- One checkout relayed by several Hubs is one submenu, joined by its declared
  project rather than by its text; commands of the same label in it are
  numbered (`Beads`, `Beads (2)`). A title a project holds does not change
  while it is listed. A repository at `/` is called `/`.
- With more than one Hub connected, the Display draws one **Projects** menu
  instead of one per Hub.
- The six display-reading MCP tools are one tool, `display_info(part=...)`.
  `part` is `meta` (default), `window`, `theme`, `state`, `link` or `mode`.
  `display_window_get`, `display_theme_get`, `display_state_get`,
  `display_link_get` and `display_mode_get` no longer exist (DES-112).
- Every MCP tool description is one paragraph of at most 500 characters. The
  element catalogue, layout and frame options and patch syntax moved to the
  `lux:elements` skill. Models now see the whole description, where before
  `scene_show` showed 168 of 3,999 characters.
- The MCP server reports the `punt-lux` package version.
- Each Lux command and skill now shows once, as `/lux:<name>`. Session start
  installs only the bare `/lux` command and no longer copies the others into
  `~/.claude/commands/`, where a bare `/ping` could collide with another plugin
  (DES-113).
- Command and skill names use hyphens, not dots: `/lux:scene-show`,
  `/lux:display-info`, `/lux:scene-data-explorer`.
- New commands: `/lux:status`, `/lux:list-frames`, `/lux:topic-recv`,
  `/lux:callback-register`, `/lux:session-identify`, `/lux:service-ls` and
  `/lux:service-register`.

### Removed

- `scene_dashboard` (MCP tool, `lux scene dashboard`, the REST route,
  `client.scene.dashboard()` and the `scene.dashboard` skill). Use
  `scene_table` or `scene_show`.
- The `scene.beads` skill. `lux beads` shows the issue board.
- Session start deletes the command copies it made in earlier versions, such as
  `frame.close.md` and `frame.raise.md` in `~/.claude/commands/`. It removes a
  file only when its name and its exact content match a version Lux released;
  a command of your own, or a copy you edited, stays. Each removal is reported.

### Fixed

- A click in a scene is lost only with its own element. The Display names the
  Hub and scene that painted every click and sends it to that Hub, so a second
  Hub showing the same scene or element id no longer keeps a gone element's
  click alive or receives a click it did not paint. Moving a scene to another
  frame no longer discards its queued clicks, and a Hub's empty push is logged
  as `cleared`, not `dismissed`.
- Frame backgrounds, title bars, menu bars and popups are opaque in every theme, so a frame no longer shows the
  frames behind it. A frame with `no_background` stays transparent (PL-2219).
- A selectable table no longer reports its last row as clicked on every frame;
  only the row the user clicked is reported, so a re-click copies that row.
- A `group` with `layout: "columns"` shows every child side by side. Before, a
  full-width child such as a plot or input pushed the next ones off-screen.
  Buttons and checkboxes take a column only as wide as they are, a combo with
  no label fills its column, and everything else shares the rest equally, so a
  voice picker beside a preview button keeps its width. A columns group takes
  at most 32 children; `scene_show` refuses more with the group id and the
  count. A Display that receives a wider group from an older Hub paints it as
  successive rows of at most 32 columns and keeps the Hub connection.
- A progress bar's label is centred on the bar and readable over both the
  filled and empty parts, where it used to straddle the fill edge. A label
  wider than the bar is cut at the bar's edge. With no label, the percentage
  is rounded, so 0.29 shows 29%, not 28%.
- The terminal daemon `luxd-pty` exits when sent SIGTERM or SIGINT. A stop
  that arrived while it was handling a request could be lost, and the daemon
  ran on until killed.
- A stop sent to `luxd-pty` just after it opens its socket no longer kills it
  with the socket file left behind. Stop signals are held until its handlers
  are installed, and a stop during a failed start keeps the start's exit
  status 1. Terminal sessions still receive Ctrl-C.

### Upgrading

- Update the Lux plugin together with `punt-lux` and restart Claude Code. A
  0.36.0 plugin against this Hub still lists `/lux:scene.dashboard` and the
  `display_*_get` tools in its commands, and those calls now fail.

## [0.36.0] - 2026-12-13

### Security

- The Display no longer unpickles anything a Hub sends. A scene's elements cross
  as the same per-kind JSON an agent sends, and only the closed list of element
  kinds decodes; an unknown kind, a wrong field type, an image that names a file
  path and a malformed handler table are each refused, and the Display drops the
  Hub that sent them. Before this, whoever could write the Hub-to-Display stream
  could run code on the Display's machine (PL-566, DES-111).
- The Hub's handlers stay on the Hub. A scene says how many handlers each
  interactive element has, and the Display forwards each interaction to the Hub
  as before. The Display refuses a table that names an id two elements share or
  that declares more than 65,536 handlers in all, and an element that declares
  its own handlers, including `click` and list `publish` shorthand. The Hub caps
  the counts it sends to what the Display accepts.
- An image that names a file is read on the Hub and sent as data, up to 5 MiB
  per scene, counting images an agent already sent as data, and less when the
  rest of the scene is large, so `inspect_scene` (which returns image data
  twice) still fits in one 16 MiB frame.
  Only a PNG, JPEG, GIF, BMP, TIFF or WebP file is sent, so a path cannot ship
  any other file to the Display. A file it can't send shows the image's alt
  text, and the Hub logs the path.
- The Display refuses to decode an image larger than 7680 x 4320 pixels, and an
  image past PIL's own decompression-bomb limit now shows as a failed image
  instead of raising.
- A test fails the build when any module under `src/` or `packages/` imports
  `pickle` or a pickle-like library.
- Protocol version is now `0.6`; the Hub refuses an older Display, so restart
  `luxd-display` after upgrading (`lux service restart`).

### Added

- Restarting `luxd-pty` leaves no terminal window of the old instance in the
  Hub. After a clean stop the helper removes its windows, within 0.2 s; when
  the Hub does not answer in that time the helper logs a warning
  ("Terminal windows left behind at shutdown") and exits, and the windows go as
  after a kill. After a kill of the daemon and its helper, a new helper with a
  different identity leaves the Hub to remove each window 5 minutes after the
  old helper's listen leg went (plus at most one second for the expiry sweep).
  A new helper with the same identity cancels that countdown when it connects
  and removes the windows of sessions that are not running when it reconciles;
  if reconciling fails it retries after 2 s, growing to 30 s while the failure
  repeats, and the windows stay until it succeeds. The Hub's operator can set
  another period, in seconds, with the environment variable
  `LUX_OWNED_FRAME_GRACE_SECONDS` in the Hub's own environment. The Hub reads
  it once at start; a value that is not a positive number logs a critical
  record naming the variable and the value to `lux.log` and exits with status
  1. Importing `punt_lux.hub` never reads it. The launchd plist and systemd unit
  set no environment, so a supervised Hub needs a systemd drop-in (Linux) or a
  hand-edited plist and a `launchctl bootout` and `bootstrap` (macOS); see
  `docs/architecture/terminal-lifecycle.md`. Tests restart a real daemon both
  ways against a real Hub.
- A split pane keeps its split across the Hub-to-Display wire: it crosses as a
  `group` with a `split_ratio`, which agents may also send. A `split_ratio`
  needs layout `rows`, exactly two children, a ratio between 0 and 1 and no
  tooltip.
- `lux frame end <frame>` ends a frame exactly as its close button does, from four
  doors: the `lux frame end` command, the `frame_end` MCP tool,
  `POST /display/frames/{frame_id}/end` and `client.frame.end(frame_id)`. A frame
  whose end action is `hub_remove` has its scenes removed; an `owner` frame's owner
  is asked to end it. The caller needs no generation: the Hub ends the showing that
  is live, while a stale close from the Display is still refused. A frame whose end
  action is `none` is refused as `rejected`, an unknown frame as `not_found`, a
  blank name as `invalid_request`, and an owner frame whose owner is busy as
  `provider_unavailable` (retryable). `owner_asked` means the request was handed
  to the owner, not that the frame has ended yet; if the owner disconnects while
  the request is still pending, the Hub removes the content and keeps the end
  owed only if that showing is still current (the owed end is in-memory and does
  not survive a Hub restart). The name is your own name
  for a frame you showed, or the frame's Hub id.
- Each terminal window is now an owned frame whose close button asks the terminal
  helper. Pressing x on a terminal window ends that terminal's shell, as `exit`
  does, and the window goes. An end the Hub kept owed while the helper was away
  ends the shell when the helper reconnects, and an end for a shell that already
  ended is accepted. If the helper dies, the Hub removes its terminal windows 5
  minutes later. `LuxClient.for_identity` takes an `ends` end server, so an owner
  that builds a client per call can show `owner`-ended frames.
- A client that shows a frame as `owned` has it removed 5 minutes after its last
  connection to the Hub drops; reconnecting inside those 5 minutes cancels the
  removal, and frames shown as `detached` are never removed this way. Closing a
  frame whose end action is `owner` asks its connected owner to end it over a
  relayed `frame.end` request: the content stays until the owner clears it, and a
  refusal, fault or timeout leaves it in place and is logged. If the owner is not
  connected, the Hub removes the content at once and keeps an end notice, with the
  frame's generation, until the owner acknowledges it. The owner's next handshake
  lists every owed notice, the client library runs the owner's end handler for each
  before `on_connect`, and a notice for an earlier generation of a reused frame id
  never ends the frame that replaced it. A scene show now reports its frame's
  generation.
- Every shell `luxd-pty` starts has `LUX_TERM_SESSION` set to its session id, so a
  program in a terminal can tell which of several terminals it runs in. Tests
  replay the terminal model's swap trace (windows of two terminals must not
  exchange content after a reconnect) and prove a Display reconnect keeps three
  running terminals attached with their screens intact.
- Help > Performance opens a window showing how smoothly the Display paints:
  frames per second, frame-time percentiles and slow frames over the last
  minute, with a bar chart of fps per second. It reads the same frame meter as
  `lux display perf` and refreshes about once a second while open.
- The terminal helper serves the `terminal` service to the Hub: it registers the
  service after every handshake, in the background (the Hub marks a key still held
  by the old connection retryable, and the helper retries it at a capped back-off
  while the connection lives; any other refusal is reported once) and answers the
  relayed `new`, `ls` and `kill` requests by asking its own daemon. A request
  carrying a field the operation does not take is refused before the daemon is
  asked, and a relayed `new` must carry a retry token.
- A terminal `new` carries an optional retry `token`. The daemon remembers the
  256 most recent launches it admitted, and keeps the token of every shell it
  still holds, so a retry after a timeout, a lost provider or a fault returns the
  original terminal instead of starting a second shell. A token repeated for a
  different request (label, launcher or size) is rejected. A repeat whose process
  never got a session is refused with the token and process id. The memory is lost
  when the daemon restarts, and shutdown logs each surviving shell with its token.
  A process the daemon could not end after a failed start is held, counts against
  the session limit and is ended at shutdown.

### Changed

- After `lux enable`, Claude Code no longer asks before `lux hub` or
  `lux display` `start`, `stop`, `restart` and `doctor`. It still asks before
  install, uninstall, enable, disable, hook, `lux display serve`, and now also
  before the Lux MCP `enablement` tool. A checkout enabled earlier keeps the old
  prompts until its next `lux enable` or `lux disable`, which removes them from
  the settings file of the scope it runs for (`.claude/settings.local.json` by
  default, the tracked `.claude/settings.json` with `--scope project`) and
  prints the rules it removed. The `--json` key `refresh_notice` is renamed
  `notice`, because it now also carries the removed rules.
- `install.sh` now fails the install when `lux doctor` reports a failed check,
  instead of printing "is ready!" and exiting 0.
- A frame's × now ends only the showing it was drawn on. When a frame id is
  shown again before a delayed close arrives, the Hub refuses the late close and
  redraws the window, so the replacement stays. The Hub/Display Ready version is
  now 0.5: a Display started before this change is refused at connect and must be
  restarted with `make restart` or `lux service restart`.
- `make check` no longer runs the formal model checks. Run `make check-models`
  when a `.tex` model or its verify script changes; CI runs it on every pull
  request.
- Every `luxd-pty` failure reply names a `code`: `rejected`, `invalid_request`
  and `not_found` mean nothing ran, `fault` means the operation may have taken
  effect. A reply that names no code (an older daemon's) reads as `fault`. The
  daemon wire version is 5: restart `luxd-pty` (`make restart`) after upgrading,
  because an older helper or Display is refused at the hello. `make restart`
  restarts `luxd-pty` first, so the normal upgrade does not meet this; an older
  client that predates codes cannot read the new failure reply and redials on its
  usual back-off.
- A relayed refusal says whether the same request may succeed later
  (`retryable`), in the listen leg's refusal frame, in an operation error, in the
  REST error body, which now always carries `"retryable": true|false`, and in the
  REST client, which reads it back. A busy provider and a service key still held
  by a closing connection are retryable: the request never reached a provider. A
  timeout or a lost provider is not: the outcome is unknown, and only the caller
  knows whether repeating the operation is safe. Provider refusal text reaches
  every door as one escaped line of at most 256 characters; zero-width,
  bidirectional, tag, private-use, unassigned and blank-drawing characters are
  escaped. A daemon failure that was not raised on purpose reaches the caller as
  a fixed message, and the daemon logs the error with its traceback. A launch
  that failed after its process forked is not retryable: the retry token holds the
  process, and the answer stays final (`rejected`, not retryable) until that
  process is gone, even after the token memory drops its entry. A token whose
  shell is only awaiting a normal reap answers `rejected` and retryable.
- A service key is held by the leg that registered it: a second client that
  declares the same identity is refused until the first leg ends.
- Menu and session names also refuse format characters (such as bidirectional
  overrides) and line or paragraph separators.
- The coupling gate now treats a file's internal-import count as a ceiling
  (oo-ratchet 0.9.2, DES-110). The count may rise up to the file's limit —
  10, 15 for `__main__.py`, or a configured cap — without a bless. Over the
  limit, any rise still fails `make check-coupling`. The other coupling
  metrics still fail on any regression.

### Fixed

- A terminal daemon restarted after its menu helper's 30 second lease lapsed, but
  before the 300 second grace period ended, no longer leaves the old terminal
  windows in the Hub. The returning same-identity connection is re-granted
  exactly the elements the lapse released from it, and only those still
  unowned, so its helper closes them and another app's content in the same
  scene is never adopted (PL-1309).
- A late answer from a frame's owner about an older showing no longer lets the
  Hub send the owner a second end request for the frame's newer showing while
  the first is still pending.
- `make restart` no longer fails with "display did not come back within 30s"
  after an install. `make install` now reinstalls only lux's three packages
  and compiles bytecode, so the first start is not slowed by Python compiling
  every module and macOS rescanning every native library. The Display
  reconnects in about 3 seconds where it took 31 to 36 (PL-2097).
- `POST /display/frames/{frame_id}/remove` (and the new `/end`) now match a
  frame whose name contains `/`. Such a frame previously drew a routing 404, so
  `lux frame remove` and the library could not remove it.
- The Hub now refuses a REST request whose `Host` is not a loopback name
  (127.0.0.1, localhost, [::1]) with HTTP 421, and any REST request whose
  `Origin` is not a plain loopback origin with HTTP 403. A `/ws` upgrade with a
  non-loopback `Host`, or with a browser `Origin` that is not a plain loopback
  origin, is closed before it is accepted, which a client sees as an HTTP 403
  handshake denial. A web page that rebinds its DNS name to 127.0.0.1 could
  previously call any REST route. A repeated `Host` or `Origin` header is
  refused. Each refusal logs at WARNING why it was refused (missing, repeated
  or non-loopback header) and a clipped copy of the header, at most once a
  minute per distinct value and at most 20 lines a minute in all; the next
  line written says how many refusals were not logged. Clients that send no
  `Origin` (the CLI, the library) are unaffected. The same loopback rule serves
  `/mcp`, REST and `/ws`; `luxd-hub --host ::1` is still refused at startup,
  and the message now names the host and says clients connect to 127.0.0.1.

- An idle Display reports "No active frames in the last 60 s" in Help >
  Performance, and `lux display perf` and `GET /display/perf` carry a
  `has_active_time` field, so a window with no active time is no longer shown
  as 0.0% fluid. A Hub that reads a reply from an older Display without that
  field reports that the Display runs an older version and to run
  `lux display restart`, instead of "has_active_time: Field required".
- The Display now logs a plot's ragged series, and a bar series whose x positions
  a y-only `plot_bars` build cannot honor, once when the scene arrives, naming the
  scene, the plot, its place in the scene and the series. Painting never logs,
  so a scene redrawn every frame adds no lines, and a scene that arrives again is
  checked again. Two plots that share a series label are both reported.
- The Display no longer freezes on macOS application-rename notifications.
  `punt-lux-client` no longer depends on `setproctitle`, so tools built on it
  (vox, quarry) stop installing it into their environments; pytest-xdist renames
  its workers on every test when it is installed, and each rename reaches every
  AppKit app, the Display included. Only `luxd-hub` and `luxd-display` set their
  process title now.
- The Hub waits out a Display that is late instead of killing it. After a push
  goes unanswered it redials for up to 60 seconds; a Display that serves a
  handshake is left running, and only one that never does is terminated.
- `lux` commands name the Display when luxd answers but the Display does not:
  "luxd is running on port N but the Display is not answering", instead of
  "luxd is not reachable". The CLI log records the same message.
- SIGTERM and SIGHUP now end a stuck Display at once, and the supervisor
  restarts it. The Display no longer handles those signals itself, so a hidden
  window that macOS has stopped waking can no longer leave it running until the
  Hub's SIGKILL. launchd restarts a Display that dies by a signal; the systemd
  unit now sets `RestartForceExitStatus=SIGTERM SIGHUP`, because systemd counts
  such a death as a clean exit, and an explicit `systemctl stop` is still not
  restarted. Removing a dead Display socket-path entry logs the path, plus the pid
  the pid file recorded when it held a usable one; it does not say what kind
  of entry it was or whether anything refused a connection. A pid file removed
  with no socket entry is logged the same way. `lux display restart` and
  `lux display stop` log that the request succeeded.
  The operator's Quit exits cleanly and is not restarted.

### Removed

- The Ethos handoff gate. Lux's ethos check set no longer runs `make check`
  each time an agent stops; that run duplicated the leader's own gate and ran
  several ProB model checks at once. Its Linux runtime packaging goes with it:
  the `make build-handoff-runtime` and `make handoff-runtime` targets, their
  scripts, the handoff-runtime workflow and the snapshot that pinned the bundle.

## [0.35.0] - 2026-12-02

### Changed

- Upgrade the quality-gate dev dependency to `punt-oo-ratchet==0.9.1`, which requires openai 3.62 or newer. The
  gates now exit 2 when they cannot read all of their input (an unparseable or
  unreadable module, an unlistable directory) instead of scoring part of the
  tree. A scoped `--rebaseline` that would drop rows for files outside its
  scope is refused, `--rebaseline` needs `--reason` once a baseline exists,
  and every baseline is written atomically with its audit line. The
  single-file `--rebaseline` that wiped the Lux baseline (PL-604) is fixed in
  this version. Its ratchet state files moved from the repository root into
  `.punt-labs/oo-ratchet/` unchanged, and the demo-gate classifier
  (`make demo-class`) treats them as exempt there.
- `lux enable` and `lux disable` now control checkout integration through
  personal or project markers, pinned guidance, and scoped Claude permissions.
  Use `--scope project` for a shared change or committed opt-out.
- `/lux y` and `/lux n` are personal display preferences and no longer change
  permissions. Use `lux terminal install` and `lux terminal uninstall` for
  the machine's PTY service; the old terminal verbs are deprecated aliases.
- A frame is on screen or docked; there is no closed state. The collapse
  triangle docks a frame; the close button (×) ends its content, a separate
  gesture described below. A frame the user minimizes keeps
  its scenes, widget state and tab, and comes back unchanged from its dock pill
  or from the Windows menu, which now lists the docked frames. `list_frames` and
  `list_scenes` report `on_screen` or `docked` only: a caller that read
  `"closed"` must drop that case. The frame lifecycle model
  (`make check-models`) is re-verified with two states.
  The Hub–Display ready version is 0.4: a Display started before the upgrade is
  refused with a restart message instead of answering with the old states.

### Fixed

- `make restart` now restarts a running `luxd-pty` before the Hub and the
  Display, so a new Display never talks to an older terminal daemon. When the
  terminal wire or snapshot version changed, the old daemon used to refuse the
  new Display and its open terminal windows then showed "unknown session". A
  failed `luxd-pty` step now stops the recipe before the Hub and Display
  restart, and a failed later step says that the terminal daemon was already
  restarted and which commands finish the job. Run from inside a Lux terminal,
  `make restart` now refuses instead of dying half way; it recognises such a
  shell by the `LUX_IN_TERMINAL` marker the daemon sets, so the Display's
  `LUX_PTY_SOCKET` override does not block it. The daemon logs one warning per
  kind of refusal, naming the peer process and both version pairs; the Display
  logs the refusal once, shows its terminals as failed, and stops redialling
  every second until the daemon is replaced, retrying every 30 s.
- A CLI command whose Hub stops answering part way through now prints the
  Hub's error on one line and exits 1. It used to end with a traceback and no
  message; `lux display info`, `lux ping` and every other command that talks
  to the Hub had this defect.

### Added

- `lux display perf` reports how smoothly the Display painted over the last
  60 seconds: frame count, the p50, p95, p99 and longest frame interval, the
  number of slow frames, the share of active time that ran fluid (50 frames a
  second or better) or below it, the share spent idle, and frames per second
  for each second of the window. A frame paced down on purpose while the
  Display idles never counts as slow. `--json` prints the same fields; REST
  callers use `GET /display/perf` and the library `client.display.perf()`.
- Services: a client registers a service it serves with `lux service register`,
  the `service_register` MCP tool, `client.service` in the library, or
  `POST /services`; `lux service ls`, `service_ls` and `GET /services` list who
  serves what on which host. The Hub relays a request for a service to the
  client serving it (see the listen-leg entry below). Two new error codes
  report a relay that found no provider (`provider_unavailable`, HTTP 503) or
  lost it mid-call (`provider_lost`, HTTP 502). A REST error body now names
  its exact code beside the reason, `{"detail": ..., "code": ...}`, because
  several codes share one HTTP status.
- Every Lux daemon logs its start and how it exited (normal return, exit
  code, interrupt or error), and logs a SIGTERM or SIGHUP it received before
  dying by it, so `lux.log` shows why a daemon stopped.

- The close button (×) on a frame ends its content again. The owner of a frame
  declares per frame what × does with `end_action` — `hub_remove` (the Hub
  removes the content; the default), `owner` (the owner is asked to end it), or
  `none` (no ×) — and how long the content lives with `lifetime` — `detached`
  (the default) or `owned`. `owner` requires `owned`. Every frame shown without
  a declaration gets × and the Hub removes its content when it is pressed, so
  beads, vox and terminal frames can be ended from the Display. A show into a
  frame that declared differently is rejected. The `scene_show` MCP tool takes
  `frame_end_action` and `frame_lifetime`; library and REST callers set
  `end_action` and `lifetime` on the frame. `scene_table` and `scene_dashboard`
  take one `frame` object (`frame_id`, `frame_title`, `lifetime`, `end_action`)
  in place of the separate `frame_id` and `frame_title` parameters. A show
  declaring `owned` from a connection with no listen leg is refused as
  `push_required`, and a frame's declaration cannot change while it holds any
  scene. An `owner` frame runs `hub_remove` until owner delivery ships. A terminal ended this way loses its window; its
  shell keeps running in `luxd-pty`.
- The listen leg carries typed requests: the Hub sends a request frame to the
  client that serves a service, and the client answers with a reply or a refusal.
  A call has one outcome (replied, refused, timed out or lost), a reply counts
  only from the session the request went to, and a session's end resolves its
  pending calls as lost. A client library built with `on_request` serves them; a
  client with no handler refuses each as `not_found`.
- A **New terminal** entry in the Clients menu starts one more shell per click,
  each in its own window. A window titled `Terminal N` takes the lowest number
  no running terminal holds, and closes when its shell exits. One `luxd-pty`
  daemon now holds many terminals.
- Linux runtime packaging for Ethos handoff snapshots of `make check`.
  `make build-handoff-runtime` builds the offline bundle and
  `make handoff-runtime` installs it after verifying the pinned checksum.
  The pinned bundle is available in the
  [`handoff-runtime-v1` release](https://github.com/punt-labs/lux/releases/tag/handoff-runtime-v1).
  It was promoted from CI run `45742808386` without rebuilding it.
- `ClientIdentity.host`: a client declares the machine it runs on, carried in
  the new `X-Lux-Client-Host` header. It defaults to the local machine name.
  The host is part of the connection id, so one repository on two machines
  gets two ids; every client's connection id changes after upgrade and
  clients re-register on reconnect. `connection_for` is replaced by
  `ConnectionSeed`.

## [0.34.0] - 2026-11-25

This version was never published to PyPI or the marketplace. Its changes
first ship in 0.35.0.

### Added

- Hub-private typed peripheral registration and worker lifecycle, with one
  endpoint per kind. The Display keeps its existing transport, UI replication
  and readiness behavior; a tested second-kind seam prepares for audio without
  introducing an audio protocol or changing Vox.

- Three synchronized distributions:
  `punt-lux` installs the full product, `punt-lux-client` installs the headless
  SDK, wire contracts, kernel and generic applet helpers, and `punt-service`
  provides product-neutral daemon management without Lux or third-party
  dependencies.
- `make demo-class` (`tools/demo_class.py`) classifies the files a PR changes
  as interactive, rendering, exempt or none by AST, and prints the summary the
  demo comment quotes. It is not part of `make check`.

- Report-only design ratchet: `make design-shadow` compares against
  `origin/main` (override `DESIGN_BASE`), and PR CI appends its advisory
  verdict to the job summary even after a gate fails. Explicit architecture
  layers cover every current module. Full diagnostics include a non-failing
  design scan; neither report gates `make check` or CI.

- Named-terminal lifecycle design and protocol types `NewRequest`,
  `WatchRequest`, `SessionEvent` and `SessionLabel`, with the tracked
  `scripts/models/verify_terminal_model.sh` formal verification gate. Wire version
  remains 3; the daemon refuses `new`/`watch` until the daemon unit lands.

- Durable, privacy-safe SessionStart applet launch outcomes and display-mode
  decisions, with best-effort launch diagnostics that cannot delay applet startup.

- Private rotating Lux diagnostics and separate local Hub operation and
  Display first-paint timing telemetry, both powered by `punt-observe`.

- Generated Python API reference, with CI checks for public docstrings,
  stale parameter names, and tracker references in Python prose.

- Experimental `luxd-pty` foreground terminal-session owner with a headless
  `terminal` extra, same-user Unix IPC and versioned snapshot/byte attachment.
  Sessions survive client disconnects. The Display now attaches through
  native replicas; closing or crashing it does not end the held programs.
  Multiple viewers, per-viewer credit and repaint-on-lag are implemented.
  Wire generation two negotiates snapshot-reset frames. Machine-local
  `lux terminal enable/disable/status/restart` manage the supervised owner;
  its Terminal menu callback launches/reopens a shell scene. Display never
  implicitly enables/starts a missing owner. Lifetime flock protects startup
  and stale-socket reclamation; `--no-menu` retains empty-only idle shutdown.
  Hub I/O uses a bounded parent-watched helper process, keeping forkpty native
  ownership single-threaded. ADR-0008 supersedes the demand-start checkpoint.
  Bounded wire coalescing prevents tiny credit frames from serializing ahead
  of input. Actual-window cold-start/crash/repaint and bounded responsiveness
  measurements are recorded, with flooded-input and cold-retry limits explicit.
  Initial attach recovers after oversized parser continuation instead of staying
  permanently failed; invalid daemon stream directions are rejected. ADR-0007
  and an explicit acceptance/merge-prerequisite ledger close out the decision record.
  Control transport isolates allocation/grouped cleanup faults without swallowing
  operator stop/interrupt signals. Two actual simultaneous windows share one
  program; crash, survivor updates and rejoin are backed by screenshots/OCR.
  Repeated real-daemon lifetime cycles cover retained exits, PID/screen reattach
  and explicit kill. Short FD/RSS observations are recorded separately, not
  represented as long-duration leak/soak proof.

### Changed

- Prepare the 0.34.0 library boundary: `punt_lux` is a PEP 420 namespace with
  no root exports. Import the client from `punt_lux.client` and public values
  from `punt_lux.wire`; run the CLI as `python -P -m punt_lux.cli` rather than
  `python -m punt_lux`. Distribution metadata supplies the version.
- Move the bundled Beads product to `punt_lux.beads`, leaving generic applet
  helpers and subprocess lifetime management in `punt_lux.applets`. Wire class
  paths and Ready 0.3 remain unchanged. Client, wire, kernel and applet helpers
  have no server dependency, including annotation-only imports.

- **Breaking imports:** move all 34 top-level implementation modules into
  `punt_lux.kernel`, `punt_lux.hub`, `punt_lux.display` or `punt_lux.cli`,
  retaining filenames without aliases. The namespace root holds only layer
  packages. Hub/Display console entry points use their new package locations;
  hook callers use `punt_lux.cli.hook_cli`. Terminal lifecycle moves from
  `pty.service`/`pty.enablement` to `service.terminal_service` and
  `service.terminal_enablement`. The shared display timeout lives in
  `kernel.display_defaults`. Foreground display launch execs the package
  executable in the same Python environment, retaining PID and terminal.
  Commands form a kernel/wire-only layer shared by Hub and CLI, with unchanged
  MCP/CLI formatting. No pickle payload or Ready version change is required.

- Prepare reusable client and service packages: move operation contracts to
  `punt_lux.wire.operations`, operation ports to `punt_lux.wire.ops`, and shared
  identity headers and menu/presentation values to `punt_lux.wire.model`.
  Client accessors call ports directly; importing the library, SDK or service
  no longer initializes Hub, commands, Display or PTY code. Old module paths
  and the root `ping` command re-export are removed without aliases.
  Consumers, including vox and z-spec, must migrate their old operations
  imports before upgrading to this layout; their current `<0.34` pins do
  not protect them from a breaking release on the `0.33` line.
- Publish `punt_lux.service.ServiceSpec` from `service.service_spec` so other
  daemons can reuse the launchd/systemd installation backends. Existing Lux
  service identities and wire/Ready formats are unchanged.
- **The demo gate is agent-verified.** The leader reads back
  `lux display screenshot`'s PNG against the written expectation; the
  operator is asked only to judge interaction feel when a change alters an
  interaction (`docs/WORKFLOW.md`). `make screenshot`, `make screenshots`,
  `scripts/screenshot.sh` and `scripts/screenshot_macos.py` are removed: the
  external window capture existed only while the in-process capture was
  believed broken (DES-091 superseded by DES-104). The terminal spike keeps
  its own copy as `spikes/terminal/capture_macos.py`, with its
  evidence-integrity tests under `tests/spikes/`.

- **Breaking imports:** the PTY owner moves from `punt_lux.ptyd` to
  `punt_lux.pty` and its contracts move from `punt_lux.protocol.pty` to
  `punt_lux.wire.stream`, without aliases. `luxd-pty`, PTY behavior, and wire
  formats are unchanged. Tests mirror the new packages. The menu projection
  now imports wire contracts from `operations.models`, removing the direct
  static PTY-to-Hub edge; the operations initializer's eager Hub load remains
  debt. `CreditWindow` no longer stores its unused redundant capacity field.
  **Upgrade:** restart a running `luxd-pty` after installing this release so
  its menu helper uses the new module path. For wheel installs, run
  `lux terminal restart`. From a source checkout, `make restart` also restarts
  Hub and Display. **Restarting the terminal owner ends all its terminal
  sessions.** `make reload` replaces the wheel and restarts only Hub, leaving
  the old PTY owner running.
- **Breaking Python import changes:** the bundled Beads product lives in
  `punt_lux.beads`, including its browser, applet entry point, services, sources
  and board lifecycle. Generic applet helpers remain in `punt_lux.applets`.
  The old `apps` and Beads-specific `applets` module paths are removed without
  compatibility aliases. The `lux-beads` console script is unchanged; importing
  applet helpers or their wire contracts does not load Hub code.

- **Breaking Python import changes:** `punt_lux.hub_client`, `rest_transport`,
  `rest_http_call`, `rest_loopback`, `rest_reply`, `rest_error_body`,
  `identity_headers`, `header_value` and `cli_identity` now live under
  `punt_lux.client`, retaining their module names. `punt_lux.hub.client_identity`
  and `punt_lux.hub.applet_name_format` move to `punt_lux.wire.model`.
  No compatibility alias modules or new facade re-exports are provided;
  callers must update imports. The public `client.rest_transport` contract and
  private `client._rest_transport` implementation remain distinct. Identity
  values are not carried in Hub-to-Display element pickles, so Ready stays `0.3`.

- Hub↔Display handshake version is now `0.3` for the `wire.model` and top-level
  `hub` pickle namespaces. The Hub rejects an older or unversioned Display before sending
  scenes, closes the connection, and logs an actionable error: restart
  `luxd-display` with `make restart` or `lux service restart`.

- **Breaking Python import changes:** `punt_lux.domain.hub.*` is now
  `punt_lux.hub.*`, and the empty `punt_lux.domain` package is removed.
  Shared patch requests and validation errors move from `domain.hub.patch_batch`
  and `domain.hub.write_errors` to `punt_lux.wire.model.patch_batch` and
  `punt_lux.wire.model.write_errors`. There are no compatibility alias modules;
  callers must update imports. The Display decoder remaps old Hub pickle paths,
  including `HubPublishSink` carried by published element handlers.

- **Breaking Python import changes:** shared `punt_lux.domain.*` and
  `punt_lux.protocol.*` models now live under `punt_lux.wire.model.*`, keeping
  their relative module paths. `punt_lux.wire.stream.*` remains in place.
  `LeaseTerm` moves from
  `punt_lux.domain.hub.lease_term` to `punt_lux.wire.model.lease_term`,
  `ProgrammerError` moves to `punt_lux.kernel.programmer_error`,
  `ConnectionId` moves to `punt_lux.kernel.connection_id`, and display
  socket/process lifecycle moves from `punt_lux.paths` to
  `punt_lux.service.display_paths`. The merged model facade exports the wire
  `Element` union and the structural `ElementProtocol`. There are no
  compatibility aliases; callers must update their imports. Old Hub-pickled
  element module names are remapped during Display decoding.

- **Breaking Python import changes:** `punt_lux.service` is now a package
  rather than a module, with its existing public service-manager exports at
  the package root. Root-level install and lifecycle modules now live under
  `punt_lux.service.*`. Update `punt_lux.hub_paths` imports to
  `punt_lux.kernel.hub_paths`, `punt_lux.display_enablement` to
  `punt_lux.cli.display_enablement`, and
  `punt_lux.operations.display_mode_store` to
  `punt_lux.service.display_mode_store`. `DEFAULT_HUB_PORT` moves from
  `punt_lux.luxd` to `punt_lux.kernel.hub_defaults`. There are no compatibility
  aliases; callers must use the new import paths.

- Upgrade the quality-gate dev dependency to the published
  `punt-oo-ratchet==0.6.0`, replacing the temporary Git dependency while retaining
  existing policies and baselines.

- Depend on the published `punt-observe` 0.1.0 from PyPI instead of a Git
  revision, restoring compatibility with Lux's PyPI release workflow.

- Upgrade to FastMCP 4 while keeping luxd's MCP HTTP endpoint stateful:
  disconnect and idle expiry still clean up the last session for each key.

- **Adopt `punt-oo-ratchet==0.3.0` counting (PL-1141, PL-1188).** Rebaseline
  OO metrics through the audited bulk command: module size counts code only,
  and class counts exclude exceptions, enums and dataclasses. Raise the default
  efferent-coupling cap to 10 and remove the redundant `replicator_instance.py`
  override; three wiring hubs retain caps of 20. Merged suppression waivers
  retire, so later increases require fresh justification. Refresh the stale
  suppression snapshot from 174 to the unchanged current-tree count of 173.

- **Restore Lux ratchet policies with `punt-oo-ratchet==0.2.2` (PL-1165).**
  Configure the broad stateless-value LCOM exemption and the four wiring-hub
  coupling caps of 20. Tighten the affected coupling baselines with an audited
  `PL-1165` rebaseline; OO and suppression scores are unchanged. The restored
  bounded bulk coupling bless is available through `make bless-coupling`.
  Version 0.2.2 preserves default-mode exemptions while detecting private
  collection writes and service mutators, and records complete audit data for
  bulk blesses and justified rebaselines.

- Type the pinned pyghostty native boundary without file-wide Pyright
  suppressions, including snapshot ownership and encoder/render buffers (PL-1174).

- **Ratchet gates use `punt-oo-ratchet==0.1.0` from PyPI (PL-1159).** The
  published CLI replaces the embedded OO, coupling/cohesion and suppression
  tools and their tests, preserving merge-base and post-merge CI comparisons.
  OO and coupling baselines were re-scored through the package's audited
  rebaseline with source `PL-1159` to account for scoring differences. The
  suppression snapshot was regenerated with a `PL-1159` audit entry for the
  package's expanded counting of existing directives.

- **`lux enable` allows each surface broadly with exact `ask` carve-outs
  (PL-1031, punt-kit#471).** It adds `Bash(lux:*)`,
  `mcp__plugin_lux_lux__*` and `Skill(lux:*)` to `permissions.allow`, and
  `ask` rules for `install`, `uninstall`, `enable`, `disable`, `hook`, the
  `hub`/`display` `install|uninstall|start|stop|restart|doctor` service
  controls (`doctor --fix` removes legacy registrations and shims),
  `display serve` and `display mode` (it grants or revokes these rules).
  Those prompt even though the broad allow matches; new safe commands, MCP
  tools and skills work with no rule update. There is no `Bash(lux -*)`
  catch-all, so `lux --version` and `lux --help` do not prompt (punt-kit
  DES-039); `lux enable` and `lux disable` both remove that rule from a repo
  an earlier version enabled. `lux disable` removes both sets; the bare `Skill(<cmd>)`
  rules an earlier `lux enable` wrote stay until you delete them (no cleanup
  code, punt-kit#396). `scripts/check-skill-permissions.sh` is removed: with
  `Skill(lux:*)` there is no per-command list to keep in sync.

- **Linear is the tracker of record (Punt Labs team, label `repo:lux`); beads
  is a scoped local mirror.** The active backlog (147 issues, the six open
  epics now Linear projects) was pushed to Linear and enriched there.
  `.beads/config.yaml` carries `issue-prefix` and `linear.pull_label`, and the
  agent instructions no longer tell a session to run `bd sync` or edit beads
  locally; claim, finish and create issues in Linear and refresh the mirror
  with a by-id pull.

### Fixed

- Build once and publish `punt-service`, `punt-lux-client`, and `punt-lux`
  in order from separate package artifacts, using `testpypi` on TestPyPI and
  `release` on PyPI. Failed jobs can be retried without rerunning successful jobs.

- Beads applet claims now use
  `~/.punt-labs/lux/sessions/lux-beads-<session-pid>.pid` instead of the system
  temporary directory. Repeated starts share one lock even when their
  `TMPDIR` values differ. The old files are not read or moved; they contain no
  data that needs migrating.

- Hub state and Beads claims use private Lux directories. Provisioning can
  follow an owned `~/.punt-labs` symlink, but refuses symlinks at `lux` or
  `lux/sessions` beneath that namespace.

- Display restart requires a new PID, a live owned socket, and three seconds of
  observed connectivity on the same Hub dial within a 30-second deadline.
  Transport errors remain pending and reset stability; crashes and replacement
  processes fail readiness. Diagnostics name missing witnesses and the last Hub
  transport error, with a timestamped, bounded stderr tail from this restart.
  Hub facts carry an immutable process identity and a process-scoped dial serial.
- Restart readiness diagnostics query the service's explicit launchd GUI domain,
  avoiding misleading registration state outside the GUI session.
- Successful launchd bootout commands now log their service target at INFO,
  covering explicit stop, uninstall, and upgrade sweeps. Display stop help
  accurately describes retaining installed configuration on both platforms.
- Hub and Display restart readiness failures now reach the Lux log with the
  service label and a bounded macOS launchd status probe. Failed service
  bootstraps explicitly log the label and plist path; installation still
  reports failure without an unsafe automatic rollback or destructive retry.
- Hub and Display restart now recover launchd's service-not-found status
  (rc=113) by bootstrapping an existing plist before the normal readiness wait.
  Missing plists and other kickstart failures still fail without fallback.
- `display_screenshot` (MCP), `lux display screenshot` and `GET
  /display/screenshot` now capture the display's next painted frame to a PNG.
  The in-process capture read a 1x rectangle out of the 2x Retina framebuffer,
  which is the empty bottom-left quarter; it is now sized from the live
  framebuffer scale. The Hub sends the ordinary `screenshot` query and the
  display answers it one frame late, after the swap; the dedicated
  `screenshot_request`/`screenshot_response` wire messages are removed. The
  PNG lands in the display's own 0700 runtime directory, and the REST route
  refuses an identity-less caller the way every write route does.

- **Hub startup no longer blocks on DNS:** importing `punt_lux.luxd` used to
  resolve the host FQDN while building the Display link, which could stall
  `luxd-hub` in a macOS mDNS reverse lookup before it started. The Hub
  identity is now resolved on the first named Display handshake. An identity
  that fails validation closes the socket and raises
  `DisplayNotConnectedError`. (PL-1369)
- Bump punt-observe to 0.1.1: diagnostic logs now mask bare bearer
  credentials and home-directory prefixes, and URL query redaction keeps
  prose punctuation.

- SessionStart applet launch intent is logged before its outcome by a single
  detached logger, without delaying applet startup.

- HTTP MCP sessions can inspect and clear their own scenes by local ID even
  when the client connects without a `session_key` query parameter.

- Lux diagnostics now record a failed or successful CLI command (including a
  ping with luxd down), each Hub scene operation's outcome from any surface,
  and the terminal daemon's idle or normal stop, without scene contents.

- The Hub flushes buffered telemetry during shutdown, including on SIGTERM
  before the first periodic export.

- Terminal mouse releases reach the program after the pointer leaves the grid,
  including when Shift is pressed during a captured gesture (PL-1174).
- Terminal GUI proof scripts clean up their detached daemon and sessions on
  SIGTERM/SIGINT, including timeout termination (PL-1174).

- `lux display start` on macOS handles an already-loaded, cleanly stopped job
  with non-destructive kickstart instead of a duplicate bootstrap (rc 5).
  Unloaded jobs still bootstrap; start does not kill an existing process.

- **`punt_lux.__version__` fails fast when the package is not installed
  (`lux-h2pj`).** It read the version from package metadata but fell back to
  `"0.0.0"` when the metadata was missing, reporting a version that does not
  exist and breaking `punt release`'s version bump. The fallback is gone; an
  uninstalled package now raises `PackageNotFoundError`.
- **A missing `setproctitle` fails at import instead of being ignored.** It is
  a required dependency, but both luxd and the display silently skipped
  setting their process titles when it could not be imported, so they ran as
  `python3`, `pgrep` never found them, and `lux hub restart` and
  `lux display restart` hung with no hint of the cause. Both now set their
  titles through one helper that imports `setproctitle` unconditionally.

### Security

- **Dependency floors for the fastmcp and authlib advisories (`lux-7n0a`).**
  `punt-lux` now requires `fastmcp>=3.4.10` (was `>=3.0.0`) and
  `authlib>=1.9.1`. A PyPI install, and vox through it, could previously
  resolve a fastmcp below the GHSA fix and, through fastmcp-slim, authlib
  1.9.0, which the critical advisory affects.

## [0.33.1] - 2026-11-03

### Changed

- **Permission rules are repo-level, granted by `lux enable`.** The
  SessionStart hook used to add `mcp__plugin_lux_lux__*` (or the `-dev` glob)
  and a `Skill(...)` rule per command to `~/.claude/settings.json` in every
  session. Now `lux enable` and `lux display mode on --repo` (which `/lux y`
  runs) add lux's rules (`Bash(lux:*)`, the MCP wildcard and the `Skill(...)`
  rules) to the repo's `.claude/settings.json` and print each
  one, and `lux disable` / `display mode off` remove exactly those. The rules
  change first: a malformed, non-UTF-8 or symlinked settings file, a symlinked
  lock, or the home directory is refused with exit 1 and the display mode left
  unchanged, even under `--quiet`. It never grants the `lux-dev` rules. Rules earlier versions
  wrote to `~/.claude/settings.json` are left alone; delete them by hand
  ([punt-kit#396](https://github.com/punt-labs/punt-kit/pull/396)).

### Fixed

- **A patched button publish topic is what a click publishes (`lux-tjud`).**
  Updating a button's `publish` declaration through a scene patch changed the
  declaration but not the click handler, which still published the topic the
  button was created with. The vox music widget's pause button published
  `music.resume` for this reason. The click handler now reads the button's
  current declaration at click time, so it cannot go stale.

## [0.33.0] - 2026-11-03

### Added

- **Every owned frame names its session (`lux-xrli`, DES-100).** A frame whose
  scene has an owning session reads `label :: title` (`lux :: Board`,
  `lux (2) :: Board`) whether one session or many are connected, because the
  same applet runs in many repositories by design. The Hub rung keeps DES-089's
  elision. The Hub sends the owner's roster label with each scene
  (`frame_scope_label`); when a departure renumbers the roster (DES-064), the
  scenes of every survivor whose label moved are marked for re-push in the same
  step, and a session that comes back from a lapsed lease is marked again, so
  titles follow by push, never by polling. The Windows menu, dock bar and dock
  pills title a frame through the same `AddressRendering` seam, and the
  window's ImGui id is unchanged, so a relabel never resets its position.
- **The `i` popup and Details report the client and Hub hosts (DES-099
  amendment).** Two rows follow `Connection`: **Client host**, the address the
  Hub observed on the connection's transport (REST, the WebSocket listen leg,
  MCP), and **Hub host**, the Hub's own hostname. The client host is observed,
  never declared (DES-090): luxd turns uvicorn's `proxy_headers` off so a
  forwarding header cannot stand in for the socket peer, and the identity
  model carries no host field. A client seen from several hosts under one
  identity lists them in first-seen order; a host the Hub did not observe
  reads `unknown`. `list_clients` and REST `/clients` report the same
  `client_hosts` and `hub_host`.
- **Frame title-bar connection-info affordance (`lux-c7xi`).** Every frame's
  title bar carries a small **i** glyph; clicking it opens a popup showing
  the frame's owning-connection details (Client/Kind/Declared name/
  Repository/Agent/Connection/Connected/Lease/Topics/Scenes), reusing the
  Clients menu's own Details facts and formatting. The Hub resolves the
  scene's senior owner (`FrameOwnerFacts`, first-appearance order) and
  attaches it to the existing whole-scene resend as an optional
  `frame_owner_facts` wire field; the display caches the last-known snapshot
  on the frame, so the popup still shows correctly after the owning
  connection departs (a later, unowned push never blanks the cache). Purely
  additive — the menu's own "Details" entry is unchanged for now.
- **Agent sessions appear in the Clients menu (`lux-1qyy`).** An identified
  MCP session now earns menu presence and is grouped under **Clients** like
  an applet, with a **Details** entry (`earns_menu_presence = has_callbacks OR
  is_agent`). Previously only sessions with registered callbacks or menus
  appeared.
- **`TreeNode` stable identity + Hub-authoritative tree selection
  (`lux-kob7`).** `TreeNode` gains an `id` field (default `""` — unaddressable)
  naming a node across a wire re-push, mirroring a table row's `key_column`.
  `TreeElement` composes a `TreeSelectionModel` (`selection_mode`,
  `selected_node_ids`, `anchor_node_id`), reconciled against the live node-id
  set on every `nodes` write and validated as a `validate()` concern
  (DES-039) — the same shape `TableElement`'s selection already ships. All
  three selection fields are omitted from the wire at their display-only
  defaults, so an unselectable tree's payload is unchanged.
- **`AddressBook` — Rung-3 identity minting for the Display (`lux-9109`,
  DES-089).** The Display's `LuxAddress` closes the collision risk every
  aggregated surface (menu, frame, scene, tree node) independently risked:
  keying ImGui identity or a title on a bare label. `AddressBook` tracks the
  live set of connected Hubs and, per Hub, the live set of connections;
  computes each rung's ambiguity as a pure cardinality test on demand; and
  reuses the same collision-numbering machinery `ClientRoster` already
  applies at Rung 2 to label the Hub rung ("pembroke", then "pembroke (2)"
  for a second Hub on the same host). `address_for()` is the one
  construction path for a `LuxAddress`, and rejects a `connection_key` or
  `leaf_key` carrying the internal unit separator that joins every rung's
  key into the address's opaque `hidden_id`.
- **Hub-disambiguated frame window titles (`lux-pgkp`, DES-089).** When more
  than one Hub is aggregated, a frame's title bar names its Hub so two
  same-titled frames read apart: a lone frame stays plain (`Vox`), two Hubs
  contributing a `Vox` frame each read `pembroke :: Vox` and
  `pembroke (2) :: Vox`. The new `AddressRendering` composes the `AddressBook`
  and is the one seam a leaf renderer routes through, minting both the visible
  title (Hub label shown only while ambiguous) and the ImGui window id
  (`{hub}\x1f{frame_id}`, prepended onto the frame id so two Hubs minting the
  same id never collide). The window id is invariant to Hub-count changes —
  only the visible label moves when ambiguity flips — so a second Hub
  connecting never resets a window's position, scroll, or collapse. The Hub
  connect/disconnect lifecycle feeds Hub liveness; the connection-scope prefix
  for a single Hub's sibling sessions, and the Windows-menu/dock-pill surfaces,
  are follow-ups.
- **Demand-driven display presence (`lux-81t3.1`).** The Hub no longer treats
  a missing display as an error to route around at every send site — it
  classifies the link (`DisplayLinkage`: disconnected, held, connected-idle,
  connected-active), holds content across a disconnection, and retries at a
  slow, bounded, interruptible cadence instead of the old fixed 2-second
  fallback loop. `HubReplicator`'s disconnected branch paces its own 2s→120s
  backoff (`DisconnectedRetry`), structurally disjoint from the existing
  wedged-display backoff so a never-connected display can never advance the
  wrong counter. `DisplayLiveness`'s keepalive prober relaxes its own probe
  interval while disconnected and logs the transition once, not per cycle.
  `ClientRegistry.wait_for_reconnect` lets either actor's successful dial
  wake a parked retry immediately, without holding the registry lock. New
  read-only MCP tool `display_link_get` reports the Hub's observed link
  state without ever round-tripping to the display. The display's own
  launchd unit now restarts only on a crash
  (`ServiceSpec.restart_on_crash_only`), never on the clean, operator-
  initiated exit the demand-driven design treats as legitimate. Formally
  verified: `docs/display_linkage.tex`, ProB-proven (8 invariants +
  deadlock-freedom). The link state now has full surface parity: `GET
  /display/link`, `lux display link`, and the library client's
  `get_link()` all report the same discriminated `ConnectedLinkState` /
  `DisconnectedLinkState` shape the MCP tool does — never a proxy to the
  display.
- **`get_display_state` — a standalone, curated read of the Display's own
  widget/frame state, for Hub-vs-Display comparison.** Proxied over luxd's
  one display connection like `get_display_info`/`get_theme`; excludes every
  gesture-window slot (an open latch, a pending selection, an in-progress
  edit) since those hold true only for the width of one click, and reports
  facts only — no Hub-computed agreement verdict. Available on all four
  surfaces: the MCP tool `display_state_get`, `lux display state`, `GET
  /display/state`, and the library client's `get_display_state()`.
- **`session_ls`/`list_clients` now report `writer_bound` and
  `inbox_depth` per session** — whether the Hub holds a registered pub-sub
  writer for the connection, and how many messages are queued but
  undelivered in its inbox.
- **`make screenshot`** — captures the running lux-display window to a PNG
  for agent-driven visual verification at the demo gate. On Linux
  (Ubuntu/Wayland with XWayland, the box this was verified on),
  `scripts/screenshot.sh` resolves the lux-display window by matching
  `_NET_WM_PID` to the running `luxd-display` process (distinguishing it
  from the window manager's same-titled decoration frame), then reads its
  composited pixmap with ImageMagick's `import -window` — a read that
  survives occlusion, with `xdotool` raise/activate as a belt-and-suspenders
  fallback for compositors that withhold the pixmap of a fully-obscured
  window. Window resolution has no title-only fallback — a PID-match
  failure dies rather than risk silently capturing the wrong window — and
  every capture is rejected (file removed) if its pixel standard
  deviation is near zero, since a locked/blanked session can still
  produce a nonempty, uniformly black PNG that would otherwise pass as
  valid evidence. The output path is cleared before every run so a
  failure never leaves a stale prior capture behind. Not part of
  `make check`; it is a dev/verification target. DES-028's "no
  screenshot mechanism" finding was scoped to macOS and does not hold
  here. See DES-091.

### Fixed

- **The beads applet leaves when its session does.** An applet whose session
  ended mid-query stayed alive until `bd` answered (up to 60s), because
  shutdown joined a worker thread blocked on the `bd` child. Each call now owns
  its children, and cancelling the call ends only that call's `bd` and any
  process it started (the whole process group), with a bounded reap. A
  cancelled query is an ending, not a failure: it no longer shows a red
  "bd unavailable" board or logs a warning. The trust-anchor test now asserts
  the server's rejection of an unenrolled client rather than one client-side
  error form, which removes its flake.
- **A replaced display connection can no longer break its successor
  (`lux-ghhf`, DES-102).** Each dial of the display is now a generation that
  owns its socket, its reader and its pending replies, and dies whole. A
  listener that could not be stopped in time used to keep reading its old
  socket into the shared reply router, and on a read error closed the *new*
  connection and failed its waiters. A reply now reaches only the generation
  that asked for it: pongs are matched by timestamp, acks by a per-generation
  ledger cross-checked against the scene id, and only a query that times out
  retires its generation. Each reply kind has its own request lock, so a slow
  query no longer blocks a ping. A display that stops reading ends a stuck send
  once no byte has moved for 2.5 seconds, on either transport; a slow display
  that keeps draining a large scene is never cut off. That retires the
  connection and frees every writer queued behind it. A frame the Hub cannot decode is logged at ERROR with the
  display's endpoint and the frame's first bytes, the messages decoded before
  it are still delivered, and the connection is closed so the reconnect starts
  on a frame boundary. On the display side, a reply that cannot be sent ends
  that client's connection instead of vanishing; events are still held and
  retried. The design is model-checked in `docs/listener_lifecycle.tex`, and
  its lock order is proven deadlock-free in `docs/listener_locks.tex`.
- **A display that dies is noticed, and the right scenes are blamed
  (`lux-ghhf`, DES-102).** The keepalive now treats only bytes the display
  sends back as proof it is alive, so a display that has stopped responding is
  dropped and redialled instead of being kept alive by its own pings. A
  connection that sits idle is no longer dropped because a reader held the line
  for a moment. When the display crashes, the Hub blames only the scenes that
  display had not yet confirmed drawing, and a connection the Hub itself closed
  blames nothing. The settlement rules are model-checked in
  `docs/dial_settlement.tex` and `docs/crash_attribution.tex`.
- **A button handler's changes apply all or nothing (`lux-ghhf`).** If any
  write a handler makes is refused, for example one that would nest a tree too
  deeply, every change the handler made rolls back together, including a
  dialog it dismissed and any table filter or selection an observer had
  changed. A handler that raises partway also leaves nothing half-applied.
- **The client host is recorded for every contact.** A session that shows a
  scene, subscribes or sets a menu without ever identifying now reports the
  host the Hub observed, instead of `unknown`. An empty transport address
  counts as unobserved.
- **Callback applets leave the Clients menu exactly like agents.** Registering
  and withdrawing a callback are now lifecycle steps under the store lock, so
  an applet that registered a callback gets the same departure hook as an agent
  and its entry leaves when its lease is reaped. A withdrawal clears the entry
  even while the lease is lapsed, which covers a detach, a re-attach that drops
  callbacks, and a session re-identifying as a non-agent. A session that comes
  back from a lapsed lease re-pushes its windows, so their session labels catch
  up. The rules are model-checked in `docs/menu_presence.tex`.
- **The Clients menu entry for a connection with no commands reopens after you
  close it (`lux-ghhf`).** The per-group `Details` item, which described an
  arbitrary "senior" process, is gone; the per-frame `i` glyph answers where a
  window came from. A connection that registered no menu command (the agent
  session) now gets one entry of its own, named for the program it runs, and
  the window it opens carries the same name under its session label
  (`lux :: claude`), with the Hub's name added when more than one Hub is
  connected. The entry names the frame its scene is
  installed into, through one `DetailsFrame` value shared by the menu and the
  scene, so a closed window reopens on the next click without
  `Windows → Clear All`. Identifying a connection, and its later departure,
  now re-push the Clients menu, so the entry appears and disappears on screen.
- **Clients-menu entries track their connection's lease exactly
  (`lux-ghhf`).** An agent's entry no longer goes missing after its lease
  lapses and it renews, after a listen socket outlives a reap, or when an
  identify races a disconnect. Ghost entries no longer survive their
  connection either. Every change to who the menu lists is now one step under
  the store lock that re-pushes the menu and binds one shared departure hook,
  so repeated reconnects no longer pile up hooks. The design is
  model-checked in `docs/menu_presence.tex`.
- **Session-writer publish is now atomic (`lux-wk3p`).** The per-connection
  publish path (`_writer`) looked up the inbox and enqueued in two steps
  across a lock release, so a concurrent session departure could drop the
  message (orphan-put) or, with a same-id reconnect, deliver it into the new
  session's inbox (a cross-session leak). The lookup-and-put now share one
  `_inboxes_lock` hold, mirroring the menu-click `offer` path (model-checked
  in `docs/writer_publish_generation.tex`, invariant WG).
- **Writer publish rejects a stale generation (`lux-wk3p`).** A publish
  snapshotted under a departed session and invoked after a same-id reconnect
  no longer delivers into the successor session's inbox; `_writer` now
  verifies it is still the current registered writer (under
  `_inboxes_lock`) before enqueuing (model-checked:
  `docs/writer_publish_generation.tex`, invariant WG2).
- **Bounded the per-connection Agent Subscribe inbox (`lux-wk3p`).** Each
  connection's reserved `lux.menu` delivery inbox is now a `BoundedInbox`
  (capacity 32, drop-oldest with a warning) serialized by a
  `threading.Condition`, so `put`/`get`/`drain`/`depth` cannot tear one
  another — closing an unbounded-growth hazard and a spurious-drop race
  (model-checked in `docs/menu_lifecycle_bounded_inbox.tex`). A non-positive
  inbox capacity is now rejected at construction.
- **Agent `menu_set` items now work on click (`lux-m3xr`, DES-098).** An agent's
  `menu_set` item was dead on click: it could not carry a `frame_id` through the
  decode (gap a), and a frameless click was dropped at the Hub because the
  dispatch demanded a callback leaf id an agent item never has (gap b). Both are
  closed. A `menu_set` item now carries an optional per-item `frame_id` end to
  end (it raises that frame Display-locally on click, DES-088), and its click is
  delivered to the owning MCP session as a reserved `lux.menu` event on the
  session's inbox — drained by the `recv()` tool the agent already holds, with no
  prior `topic_subscribe`. Menu-click dispatch is unified onto one path that
  parses every leaf once and forks only at delivery by the live session's
  capability (applet listener vs. agent inbox); the bare-id drop is gone. The
  Hub menu registry is now keyed by the owning session, closing two latent bugs
  on the same code: two sessions' bars no longer clobber each other, and a
  departed session's bar leaves the display. `menu_set` now requires an
  identified session, mirroring `register_callback` — nothing anonymous owns a
  menu item.
- **Menu-item ID conflict on same-labelled cross-Hub/cross-session items
  (`lux-whb9`).** Dear ImGui derives a widget's identity from its label, so
  the Windows and Clients menus raised "N visible items with conflicting ID"
  when items from different repo-scoped sessions shared a human label (e.g.
  four vox-panel frames all titled "Vox"). The Display now keys each
  aggregated menu entry's ImGui identity on its `(source-Hub, item id)` tuple
  — hung off the visible label as an ImGui `##` id salt — so same-labelled
  leaves from many sessions, and same-named menus from two Hubs, stay distinct
  while the user still reads the plain label. A label that itself contains
  `##` is guarded with a zero-width space after each `#`, so the label's own
  `##` cannot open the id suffix ahead of the appended salt. The applet and
  Hub layers are unchanged: an applet still registers a plain label, and
  cross-Hub disambiguation is the Display's job alone (it is the one layer
  that sees more than one Hub).
- **Dev tooling: local `make check-coupling` now scores the same range CI
  does (`lux-cv7p`).** `tools/oo_coupling.py`'s `--check` defaulted to
  `HEAD~1..HEAD` — the last commit only — whenever `--base-ref` was omitted,
  which is exactly how a bare local `make check-coupling` invokes it. A
  within-cap coupling regression buried in an *earlier* commit of a
  multi-commit local branch, never re-touched by a later commit, passed
  `make check` locally and only ever failed once pushed, where CI always
  overrides the default explicitly. The CLI now resolves
  `merge-base(origin/main, HEAD)` itself when `--base-ref` is absent — the
  identical default `oo_score.py`'s `GitRepo.resolve_base` already computes —
  so both ratchets default the same way and a bare `make check` catches
  exactly what CI catches. Falls back to `HEAD~1` both when merge-base cannot
  resolve (no `origin/main` ref, no `origin` remote, or no common history)
  and when the merge-base *is* HEAD (no commits ahead of `origin/main` — the
  shape of a push whose `origin/main` was just fetched to the pushed tip, so
  the range would otherwise be empty). The resolver runs only for `--check`,
  never for `--update`/`--log`/`--json`. CI's explicit `--base-ref` on both
  triggers is unchanged.
- **Stale-connection preemption no longer kills a second, genuinely distinct
  Hub.** Single-owner preemption keyed on the declared `ConnectMessage.name`,
  and every production Hub declares the identical hardcoded name
  (`"lux-mcp"`) — so a second Hub connecting under that name forced the
  first one off, even though the two were unrelated processes. Preemption
  now keys on `HubId` (hostname + pid) instead: distinct Hubs sharing a name
  coexist, and only a reconnect under the *same* `HubId` preempts its own
  stale predecessor — at most one live connection per `HubId`. See
  lux-u9gb (W11).
- **`frame_close` no longer reports success for a frame the caller does not
  own or that does not exist.** The old path operated on the raw local id
  without resolving it against the caller's connection, so it silently
  no-op'd yet returned `Ok()` regardless of ownership or existence. It now
  resolves the caller's local id and returns `not_found` (HTTP 404 on the
  REST leg) for a foreign or absent frame, across every surface. See
  lux-03k6.
- **`get_display_state` no longer disagrees with the Display over the
  caller's own frames.** The proxy normalized scene ids but left each
  frame's `frame_id` in its connection-composed form, so a caller comparing
  the snapshot against its own local frame name (e.g. `vox.music`) never
  matched its own frame — even as the Display raised that frame correctly
  under the composed id. An owned frame's `frame_id` is now localized to the
  caller's local name, matching how scene ids and `active_tab` were already
  handled; a foreign connection's frame stays reported with its composed id.
  See lux-p3i8.
- **Regression test:** a same-identity MCP twin disconnect provably spares
  the surviving session's subscriptions (reference-counted teardown fires
  only on the last same-key leg). See lux-95zt.
- **A departed connection's dead lease no longer shadows a live reconnect
  under the same identity, on any departure path — including an idle Hub
  with nobody reading or writing.** The first pass fixed only the
  write-triggered sweep and left three gaps a refined, ProB-verified model
  (`docs/connection_lease_reaping.tex`) caught: (1) reads
  (`named_sessions`/`live_sessions`/`repos`) destructively swept lapsed
  sessions out of the registry mid-read, ownership-blind — reads are now
  pure filters that remove no one; (2) graceful disconnect
  (`drop_connection`) discarded a connection's registration without
  releasing what it owned, so a scene it installed stayed attributed to it
  forever — it now deregisters and releases in the same atomic step every
  departure path funnels through (`HubDisplay._depart`); (3) a
  long-lived, patch-only writer never renewed its own lease on `apply`,
  so it could self-reap out from under its own write — `apply` now
  renews the caller's lease first, unconditionally, before sweeping every
  *other* lapsed connection. A fourth gap — an idle Hub with a
  lease-lapsed connection and no read, write, or disconnect to trigger
  anything — is closed by a new background sweep (`LeaseReapSweep`,
  mirroring the existing `ExpirySweep` wait-sweep-repeat shape) that
  fires the same atomic deregister-and-release path on a timer,
  independent of any client activity. A still-live connection keeps its
  scenes exactly as before. A third pass closed a concurrency regression
  the second introduced: the departure sweep had computed the lapsed set
  and removed each id as two separate lock holds on
  `HubClientRegistry`, leaving a gap where a renewal on an ordinary
  MCP-call thread (`register_client`, `identify_client`, or a `/ws`
  frame — none of which take the Hub's own `StoreLock`) could land
  between them and get silently evicted anyway.
  `HubClientRegistry.reap_lapsed_locked` now finds and removes the
  lapsed set in one lock hold, so a racing renewal is strictly ordered
  before or after the sweep and is never wiped out mid-flight. A fourth
  pass closed two path-multiplicity completeness gaps the model exposed
  but the fix had not yet reached: the `update` patch path
  (`HubSceneWriter.apply`/`clear`, and `register_callback`) never
  renewed its caller's lease, so a client that showed once and then only
  patched or registered callbacks could still self-reap — every
  authenticated write now renews contact first
  (`HubDisplay.renew_contact`, the choke point `apply` already used).
  And `drop_root` routed every ABC scene-root through the
  ownership-gated `RootRemovalRouter.route`, which silently no-ops for
  an unowned root — a state a departure or a lease reap now makes
  ordinary — so a frame close or TTL on such a scene left its content
  installed forever; an unowned root is now torn down directly instead.
  (bead lux-d84d; model `docs/connection_lease_reaping.tex`.)
- **A timer-reaped or write-swept connection now loses its full departure
  cascade — subscriptions, writer binding, and inbox — not just its
  registry entry and scene ownership.** The earlier fix (above) converged
  `Depart`, `TimedReap`, and `apply`'s embedded sweep-of-others onto one
  atomic registry-and-ownership removal, but only the graceful-disconnect
  path also dropped Hub subscriptions and the writer binding
  (`Hub.on_disconnect`) and released transport-owned state (the MCP inbox
  queue). A connection reaped purely by the timer, or swept aside by a
  peer's write, kept all three live forever — and because connection ids
  are identity-derived, a same-identity reconnect could inherit a dead
  predecessor's stale subscriptions and be silently blocked from installing
  its own fresh writer. A new `DepartureCascade` (`hub/`) now runs
  all four legs — registry, ownership, subscriptions/writer, and each
  connection's registered `DepartureSink` (today, the inbox) — atomically,
  inside the same `StoreLock` hold, for every departure trigger alike.
  Closing this required a second fix: `HubDisplay.register_client`/
  `identify_client` did not take `StoreLock`, so a same-identity reconnect
  could land between a stale reap's registry removal and its cascade tail
  and have its fresh writer binding wiped out retroactively — both now run
  under the lock like every other mutator. (bead lux-vvmt; model
  `docs/connection_lease_reaping.tex`, round 3.)
- **A Hub's manifest can no longer purge another, still-live Hub's scene.**
  `SceneReplica.scenes_to_purge` conflated two independent rules into one
  condition: the sending Hub's own manifest scoping, and the orphan sweep
  for a Hub no longer connected. Both were gated by the same "not named in
  this manifest" check, so a dead Hub's scene survived whenever its local
  scene id happened to also appear in an unrelated *live* Hub's own
  manifest -- a coincidental collision. The two rules are now independent:
  a manifest is authoritative only over its own sending Hub's scenes, and
  the orphan sweep depends only on Hub liveness, never on any manifest's
  content. See lux-fsdo (W14).

### Security

- Clear Dependabot alert #128 (moderate, compact JWS size guard) by bumping
  joserfc 1.7.5 → 1.8.0 in `uv.lock`. authlib pulls it in transitively.

- Clear 9 open Dependabot alerts (1 critical, 3 high) by bumping two
  transitive dependencies of fastmcp in `uv.lock`: authlib 1.6.12 → 1.9.3 and
  dnspython 2.8.0 → 2.9.1.

- Clear 66 open Dependabot alerts (8 critical, 31 high) by bumping `uv.lock`:
  Pillow 12.3.0 → 13.0.0, PyJWT 2.13.0 → 2.15.1, anyio 4.12.1 → 4.14.2,
  certifi 2026.2.25 → 2026.10.23, urllib3 2.7.0 → 2.8.0, fastmcp 3.4.7 →
  3.4.11, mcp 1.28.1 → 1.30.0, opentelemetry-api 1.40.0 → 1.45.1.

- **Content-bearing display messages now reject an unidentified fd, not just
  a declared `kind="test"` observer.** `render_loop.py`'s scene handling and
  `hub_reconciliation.py`'s `reject_scene_if_test_kind` previously rejected a
  `SceneMessage` only when the sending fd had already declared
  `kind="test"` — an fd that had sent **no** `ConnectMessage` at all
  (`kind_of(fd) is None`) fell through and had its scene installed. Harmless
  today only because the `AF_UNIX` socket's `0700` permission already
  vouches for same-user attribution; it stops being harmless once storage is
  keyed by `HubId` (epic lux-37zg, W3), which has no key to store an
  unidentified connection's content under at all. A new `IdentityGuard`
  (`display/identity_guard.py`) is the one shared predicate every
  content-bearing handler now calls: scene installs only from a fd
  identified as `kind="hub"` (`reject_scene_unless_hub`, closing the fd like
  the existing test-kind rejection already did); menu, callback-menu, and
  theme messages install from any identified fd (`reject_if_unidentified`,
  matching their prior, unrestricted-by-kind behavior — only the
  pre-identification gap is new-closed). Extracted alongside a new
  `ContentMessageGate` (`display/content_message_gate.py`) so
  `RenderLoop._handle_message` stays a pure dispatch table. (bead lux-2kv9,
  DES-090.)
- **Cross-host `ConnectMessage`s now cross-check the declared `HubId` against
  the mTLS peer certificate's own Subject Alternative Name (Gate 2 of the
  cross-host connect sequence).** The mTLS handshake (Gate 1) proves a
  connecting peer holds a key this Display's trust anchor signed, but not
  that the `HubId.hostname` it self-reports in `ConnectMessage` is the
  machine that key was issued to — a misconfigured (not even malicious) Hub
  could self-report a hostname colliding with a different, already-live
  Hub's entry. A new `CrossHostVerification`
  (`display/cross_host_verification.py`) derives the verified hostname from
  the peer certificate's SAN and rejects the connection outright — closed,
  logged, never registered — on any mismatch; a same-host (`AF_UNIX`)
  connection is untouched (`isinstance` structurally excludes a plain
  `socket.socket`). `HubId.hostname` is now canonicalized to ASCII-lowercase
  at construction (`wire/model/hub_id.py`) so the wire token, the
  registration/preemption key, and this gate's own compare can never
  disagree about whether two differently-cased hostnames name the same Hub
  — closing an identity/preemption bypass where a peer could otherwise
  register a same-host, differently-cased `HubId` as a second, distinct
  identity. Comparison uses plain ASCII `str.lower()`, not `str.casefold()`,
  because casefold is Unicode-aware and collides distinct strings (e.g.
  `"faß"` and `"fass"`); a non-ASCII declared hostname is rejected outright
  rather than folded. (bead lux-dp9n, W9, DES-090.)

### Removed

- **`raise_frame`, `display_theme_set`, `display_window_set`, and
  `display_mode_set` are gone from every client surface** (MCP tools, CLI,
  REST, library, commands) — a client/agent may read the display but never
  modify it (DES-088, operator ruling). Reopening a closed board from its
  menu entry keeps working: the applet's click now raises the frame
  Display-locally instead of through a client round trip. Setting the theme
  or window is now exclusively the user's own gesture at the Display's own
  Lux ▸ Settings menu. `lux display theme|window|mode` remain as reads;
  `lux display mode on|off` still writes, but locally — see Changed below.

### Changed

- **`make check-oo` now runs on the shared `oo_ratchet` package, vendored from
  vox (bead punt-5aj), replacing lux's monolithic `tools/oo_score.py`.** The
  ratchet now scores a branch's whole cumulative diff — `git merge-base
  <target> HEAD`, preferring `origin/main` — against the baseline committed at
  that immutable ancestor (`git show <merge-base>:.oo-baseline.json`), not a
  `HEAD~1..HEAD` window against the mutable in-tree file. This closes two gaps
  at once: the hidden-regression gap where a multi-commit branch whose last
  commit touched no Python trivially passed while an earlier commit regressed a
  metric (what let ~10 files drift onto `main` before PR #446 squash-merged;
  tracked as lux-83ig), and the grade-your-own-homework loophole where a branch
  could rewrite its own baseline and pass against it. Renamed files inherit
  their predecessor's baseline entry instead of scoring as new. A known-owed
  regression can be waived per file via an audited `--relax FILE --justify
  "..."`, recorded in `.oo-audit.jsonl` rather than silently dropped.
  `tools/oo_score.py` is now a 17-line shim (`from oo_ratchet.cli import main`)
  so the `python tools/oo_score.py <src> [flags]` invocation the Makefile uses
  is unchanged. The existing `.oo-baseline.json` and `.oo-audit.jsonl` are
  preserved as-is — the package's schema matches lux's byte for byte, so no
  rebaseline was needed. This is an interim vendor: lux will re-point to a
  `punt-kit`-hosted package once that promotion (bead punt-bxl) lands.
- **`lux display mode on|off` no longer routes through the Hub.** The CLI
  writes the per-repo `.punt-labs/lux.md` marker file directly instead of
  making a round trip to luxd — the same "committed marker, not a client
  setter" shape vox's `.punt-labs/vox/enabled` already uses. Output is
  unchanged (`display:on` / `display:off`); `lux display mode` (the read) is
  still Hub-routed and unaffected.

## [0.32.1] - 2026-09-01

### Fixed

- **Reopening a closed frame from its menu entry now works.** After DES-088 made
  "closed" a visibility the user owns, a client's `raise_frame` — the gesture
  behind clicking a menu entry to bring a board back — could not restore a
  closed frame: the caller raised a *local* frame name (`beads-<repo>`), but the
  Hub holds frames under their connection-scoped id, so the raise targeted an id
  the display had never heard of and answered `raised: false` (and DES-088's
  content push correctly refuses to reopen a closed frame, so the click was a
  silent no-op). The Hub now resolves a caller's local frame name to *its own
  connection's* scoped id before raising — unambiguous by construction even when
  two sessions in one repo share the same local name — and a failed raise no
  longer masquerades as "the board is up." Frame identity is now carried as one
  `FrameRef` value (connection + local name) rather than a bare string threaded
  beside a scope. (`lux-81t3.2`, DES-089.)

## [0.32.0] - 2026-08-31

### Fixed

- **The lux-beads applet never registered in the Lux menu.** `session-start.sh`
  passed `$PPID` to `lux-beads --session-pid`, but `$PPID` is a short-lived `sh`
  wrapper Claude Code interposes to run `SessionStart` hooks — it exits within
  seconds, so the applet's `SessionWatch` saw its session end almost
  immediately and left before ever reaching the Hub to register. The hook now
  resolves the wrapper's *parent* — the actual `claude` process — and verifies
  its command name looks like Claude Code before trusting it, falling back to
  raw `$PPID` for any other process tree shape so an unrecognized shape fails
  safe instead of watching an unrelated long-lived ancestor forever.
- **A frame the user closes stays closed, and can be opened again.** Closing a
  frame used to remove it outright, which broke the same rule in both
  directions: `raise_frame` had nothing left to act on and answered
  `raised: false`, and because the close also forgot the frame's scene ids, the
  next background push read as a brand-new scene and reopened the window — a
  track change putting back a board the user had shut. Closing is now a
  *visibility* state like collapsing. The frame keeps its scenes, its widget
  state (scroll, selection, half-typed text), its active tab and its place in
  the cascade; it is simply not painted. Asking for it back by name brings back
  exactly what was shut. (`lux-mxvy.8`, DES-088; fixes the lux side of vox's
  `vox-640w` and `vox-7l2d`.)
- **A scene push no longer moves a window the user placed.** Whether the scene
  is new to its frame or the tenth repaint of one already there, a push writes
  content only: it never restores a docked or closed frame, never takes focus,
  and never pulls the selection off the tab being read. A frame arriving where
  none existed is created on screen and does nothing else — it takes no focus,
  opens no window, and disturbs no other frame.
- **The tab strip stops stealing the selection.** A second scene arriving in a
  frame joins the strip; the tab the user is reading stays selected. Only a
  frame's *first* scene takes the tab, having no selection to take.
- **Closing a frame no longer deletes its scenes on the Hub.** The Display used
  to send a `frame_close` event that the Hub answered by removing the frame's
  scenes, which the replicator then pushed back empty — so a closed frame was
  thrown out one round trip later regardless of what the Display did. Where a
  window sits is the Display's business, and the event is retired.

### Added

- **The Windows menu lists the frames you have closed**, one entry each, and
  clicking one brings that frame back and to the front. Without it, closing
  would be a one-way door for any client that owns no menu entry of its own.
  `Expand All` now restores closed frames alongside docked ones. The dock bar
  deliberately shows no pill for a closed frame — that is what makes closing a
  stronger statement than collapsing.
- **`list_frames`** — a new read on the display-control surface (MCP tool,
  `GET /display/frames`) listing every frame the display holds with its
  `visibility`: `on_screen`, `docked`, or `closed`. A closed frame is listed
  like any other, which is the point — closing is a visibility and not an
  erasure, so a caller can no longer tell a window the user shut from one that
  never existed by its absence. It reads the running display rather than the
  Hub's store, because where a window sits belongs to the user and is never
  replicated back.

### Changed

- **`set_frame_state` refuses a frame the user closed**, in both directions:
  undocking one would put back a window they shut with no gesture behind it,
  and docking one would give it a pill in the bar they never asked for.
  `raise_frame` is the way back, and the refusal says so. Docking and undocking
  a frame that is up are unaffected.
- **An element with no id — a separator — is no longer collected as one.**
  It cannot be addressed, so it can be neither stale to the Hub nor the target
  of a queued interaction, and carrying an empty string through either path only
  put a name on the wire that named nothing.

## [0.31.1] - 2026-08-25

### Fixed

- **`lux hub install` blocked on Ubuntu by a disabled-but-present legacy
  `lux.service`.** `SystemdLegacySweep` used `systemctl status` to decide
  whether a legacy unit was still "registered", but `status` returns 0 as
  long as the unit *file* is on disk — regardless of enabled/active state.
  On a machine where `disable --now` had already succeeded (or where the
  unit was never active), the sweep saw `status` rc=0, refused to delete
  the file, and failed the install with `ServiceMigrationError: legacy
  systemd cleanup failed`. The check now uses `is-active`, which reflects
  real runtime state; after unlink the sweep runs `daemon-reload` to
  match `SystemdBackend.uninstall()`'s pattern and clear systemd's cached
  unit state so operator rechecks see the removal. Adds a regression test
  covering the disabled+inactive-with-stale-file scenario.

## [0.31.0] - 2026-08-25

### Fixed

- **Installer hang on `lux hub install` reinstall/upgrade** (lux-94p0). Two
  compounding defects: (A) `LaunchdBackend.install()` unconditionally
  booted out and rebootstrapped an already-active service on every call
  (introduced in #382, "cure, don't hope"), contradicting `install.sh`'s
  own "idempotent" comment; (B) `luxd`'s `uvicorn.Config()` never bounded
  `timeout_graceful_shutdown`, so a SIGTERM-triggered shutdown waited
  indefinitely for every open MCP streamable-HTTP connection to close --
  the normal, expected state of a Hub with agents attached. Together,
  reinstalling a live `luxd-hub` (the common case on any re-run of
  `install.sh` against a machine already using lux) hung forever. Fixed
  both: `install()` now compares the plist it would write against what's
  already registered and is a true no-op when unchanged, and
  `timeout_graceful_shutdown=10` bounds the shutdown a genuine upgrade
  still triggers.

### Added

- **Homebrew formula** (`punt-labs/homebrew-tap`, `Formula/lux.rb`, tap PR:
  punt-labs/homebrew-tap#35). `brew install punt-labs/tap/lux` installs all four console entry
  points (`lux`, `luxd-hub`, `luxd-display`, `lux-beads`) via
  `Language::Python::Virtualenv`. `imgui-bundle`'s sdist build fails under
  Homebrew's build isolation (an ABI mismatch between its pinned C++
  bindings and an unpinned newer nanobind pulled in at build time), so the
  formula pins the prebuilt wheel directly rather than building from
  source, following the same workaround quarry's formula uses for its own
  wheel-only dependencies. Apple Silicon macOS only for now — the wheel pin
  is macOS arm64 only (no Linux stanza yet, tracked as a follow-up), and
  Intel macOS is unsupported because `imgui-bundle` ships no Intel macOS
  wheel at the pinned version.

## [0.30.0] - 2026-08-24

### Added

- **Scale-perf test suite** (`tests/perf/test_scale_budget.py`, `@pytest.mark.slow`).
  Four measured baselines for the display's render walk and Hub-side table
  operations: 1000-element mixed scene, 10k-row table (no filter, filtered to
  ~100 rows, multi-select with 0 vs 100 selections). `FrameBudget` helper
  reports raw wall-clock and a normalized cost-per-visible-unit metric. Every
  subsequent perf change in the lux-qfzu epic carries before/after numbers
  against these baselines (#410).

### Changed

- **TextureCache: LRU eviction with a size cap.** Cap default 256, overridable
  via `LUX_TEXTURE_CACHE_CAP`. Extracts `TextureLru` (ordering + capacity),
  `GLTexture` (upload/delete), and `DataKeyMemo` (payload → hash-key memo,
  coupled to LRU eviction) into their own classes composed by `TextureCache`.
  Bounds both GPU memory (texture IDs) and Python heap (base64-payload memo)
  for long-lived image-heavy sessions. Closes system.tex §7 Limitation #2
  (#411).

- **Table filter path: memoized.** `FilteredTableModel._visible_rows` cached
  by `(id(_all_rows), _search, frozenset(_combo_picks.items()))`;
  `visible_ids()` shares the cache instead of re-scanning cached rows. Closes
  system.tex §7 Limitation #3. Filter of 10k rows to ~100 dropped from
  9.1 ms to 0.2 ms (45x). No behavior change (#413).

- **Table selection path: O(selected), not O(rows).**
  `TableElement._live_ids_cache` replaces the per-call `frozenset` rebuild.
  Recomputed only on a real rows change; selection patches iterate only
  `selected_row_ids`. 10k-row multi-select 0 vs 100 selections dropped from
  a near-identical 6.1/6.0 ms (dominated by the O(rows) scan) to
  0.003/0.013 ms (now proportional to selection size, empirically proving
  the scan removal). No behavior change (#413).

### Fixed

- **Regression guard: stack-layout renders skip collapsed scenes.**
  `_render_frame_stack` has gated `_render_framed_scene` inside
  `if imgui.collapsing_header(...)` since March 2026, but the invariant had
  no test coverage. Added `tests/display/test_frame_stack_layout.py` — three
  collapsed scenes render nothing on the outer walk; opening one exposes it
  next frame; closing it again stops further renders (#412).

## [0.29.2] - 2026-08-23

### Changed

- **Dependency: `imgui-bundle` 1.92.801 → 1.92.900.** Upstream Dear ImGui 1.92.9b
  changes keyboard-typing commit semantics on scalar widgets — `input_int`,
  `input_float`, `drag_int`, `drag_float`, `slider_int`, and `slider_float` no
  longer fire `changed` per keystroke, only on Enter / tab-out / deactivation.
  `InputNumberRenderer`, `SliderRenderer`, and the `ColorChannelStrip` `drag_int`
  path now push `imgui.ItemFlags_.live_edit_on_input_scalar` around each scalar
  widget call so `ContinuousEditArbiter.observe(edited=changed, …)` continues to
  see the per-keystroke signal it needs to defer a mid-typing Hub re-push. Text
  inputs and mouse-drag paths are unaffected upstream (#406).
- **Dependency: `uvicorn` 0.46.0 → 0.52.4** (#405).
- **Dependency: `numpy` 2.4.4 → 2.5.2** (#404).
- **Dependency: `starlette` 1.3.1 → 1.6.0** (#403).
- **Dev dependency: `ruff` 0.16.2 → 0.16.3** (#401).
- **CI: `actions/checkout` 4.3.1 → 7.0.1**; `astral-sh/setup-uv` 9.0.0 → 10.0.1
  across all four workflows (`biff-notify`, `test`, `lint`, `release`)
  (#402, #400).

### Fixed

- **`ColorChannelStrip.draw` exception safety.** All four ImGui stack push/pop
  pairs (`push_id`, `begin_group`, `push_item_flag`, `push_style_color`) are
  now wrapped in a single `try`/`finally` that unwinds every stack in reverse
  order on any raise. Previously a widget-call exception in the per-channel
  loop could leak a `begin_group` or `push_id` and trip ImGui's own
  stack-balance assertions on the next frame (#406).

## [0.29.1] - 2026-08-22

### Fixed

- **Installer emitted spurious `launchctl print failed (rc=113)` warnings on
  every fresh install** — the legacy-label sweep and the self-upgrade probe
  both used `launchctl.run()`, which warns on any non-zero exit. launchd's
  rc=113 ("no such service in this domain") is the probe's answer, not a
  failure. Adds `launchctl.probe()` with `quiet_exits={113}` and routes the
  legacy sweep's `print` and plist-only `bootout` calls through it so a
  clean machine reads clean (#394).

- **Installer bailed with "luxd did not come back within 10s" on fresh
  installs, leaving the display never registered** — `install.sh` fired
  `lux hub restart` immediately after `lux hub install` on a fresh v0.29.0
  install. Install had just bootstrapped the daemon; the restart added
  nothing and its 10-second port-bind timeout raced the `[display]`
  extras' cold load (imgui-bundle ~66 MB, numpy, Pillow). `install.sh`
  now captures whether the daemons were running before install and skips
  the restart on a fresh install. `_WAIT_SECONDS` in `service/hub_restart.py` and
  `service/display_restart.py` widens from 10 to 30 to accommodate real
  cold-load timings (#394).

- **`lux-z6g7`: display connection dropped and macOS "not responding"
  spinner on Cmd-Q under Hub backpressure** — every `send_to_client`
  call without an explicit deadline could each spend up to 1s waiting on
  `select` inside `BoundedSend._wait_writable`. A burst of messages in
  one `poll_clients` pass stacked those waits into a multi-second wedge
  on the render thread, tripping the 1s ping timeout and past ~2s the
  macOS spinner. `SocketListener` now carries an optional
  `_frame_deadline` armed at the top of each frame with a 100ms budget
  shared across every in-frame send, and cleared at the end so
  post-frame one-off sends keep their own 1s budget (#395).

## [0.29.0] - 2026-08-22

### Changed

- **`luxd` console script renamed to `luxd-hub`**, matching the process and
  supervisor identity (`luxd-hub`, `com.punt-labs.luxd-hub`) that already
  shipped in the previous release. `uv tool install punt-lux[display]` now
  writes `~/.local/bin/luxd-hub`, not `~/.local/bin/luxd`.

### Fixed

- **`tests/test_e2e.py`'s `TestWalkingSkeleton` spawned the display with a
  stale CLI invocation** — `lux-5i3n`'s display CLI restructure moved the
  socket-serving entry point to `display serve --socket`, but the two
  `subprocess.Popen` calls in this test still called `display --socket`
  directly, so both tests failed to spawn the display subprocess.

- **`lux-5i3n`: `make restart` hung indefinitely** — `launchctl kickstart -k`
  restarts a service through its *existing* launchd plist; it never rewrites
  the plist, so after `lux-j169` renamed the hub binary the plist still
  pointed at the deleted `~/.local/bin/luxd` and kickstart hung waiting on a
  missing program. The `restart`/`reload` Makefile targets now run
  `lux hub install` (and `lux display install`), which regenerate the plist
  from the current `ServiceSpec.binary_name` via
  `ServiceManager.install()` before starting the service — the same fix
  that was already required to pick up the display rename above.

- **`lux-j169`: `uv tool install --force` after the `luxd` -> `luxd-hub`
  rename left a stale `~/.local/bin/luxd` shim behind** — `uv` only
  reconciles the entrypoints it currently declares, so it has no reason to
  remove a file it no longer manages under the old name. `lux hub install`
  now sweeps this legacy disk binary the same way it already sweeps legacy
  launchd/systemd registrations: `DiskBinaryLegacySweep`
  (`service/_binary_sweep_disk.py`) resolves `~/.local/bin/luxd`'s real target
  (following a symlink or a shebang line), verifies via `uv tool dir` that
  the target resolves inside this package's own uv-tool directory using
  `Path.is_relative_to()` (not a `str.startswith()` prefix check, which a
  sibling tool directory like `punt-lux-devtools` could false-positive),
  and only then removes it. An unrecognized file is left in place with a
  loud refusal (`ServiceMigrationError`), never silently deleted or
  silently ignored. `lux hub doctor` reports stale legacy binaries
  alongside legacy registrations and port conflicts; `--fix` repairs all
  three through the same objects `install()` uses.

- **`lux-ehzy`: a stale `com.punt-labs.lux` launchd registration survived
  every upgrade and held port 8430, causing every fresh `luxd` to
  `EADDRINUSE`-fail.** `LaunchdBackend._remove_legacy_plists` used
  `launchctl unload -w`, the legacy pre-`bootstrap` API — it silently no-ops
  on a `bootstrap`-registered service (returns exit 0 without deregistering
  it), and the plist file was then unlinked unconditionally regardless of
  whether the unload actually worked. The zombie LaunchAgent stayed alive in
  launchd's job table and was relaunched at every login, with no on-disk
  evidence it existed. The identical anti-pattern — legacy API, silent
  continue-on-failure — also lived nine lines away in `install()`'s own
  in-place upgrade path (`unload -w`/`load -w`), applied to the service's
  *own* label rather than a renamed predecessor's.

  Both call sites now route through `LegacySweep` (`LaunchdLegacySweep` /
  `SystemdLegacySweep`), which deregisters via `bootout`/`disable --now`,
  re-verifies via `launchctl print`/`systemctl status`, and only deletes the
  config file after confirming the deregister actually took. Every legacy
  identifier is attempted to completion — a machine that accumulated cruft
  from two rename trains sees every failure in one `lux hub doctor` or one
  failed `lux hub install`, not the first failure discovered by hand. Failure
  is fatal by construction (`ServiceMigrationError`), never a
  warn-and-continue fallthrough. `PortGuard` independently verifies the
  service's port is free or already ours before `install()` proceeds —
  fail-closed: a foreign process or a missing `lsof` both refuse, never
  "assume safe."

  `LaunchdBackend._remove_legacy_plists` itself is deleted — `LegacySweep` is
  its replacement, not an addition beside it.

  `ServiceSpec` carries the service's legacy identity as data
  (`legacy_launchd_labels`, `legacy_systemd_units`, `health_port`) instead of
  a hardcoded string comparison in the backend — a future rename train adds
  one label to one tuple, no backend or sweep-class code changes.

  **No manual migration step is required.** `lux hub install`'s sweep call is
  unconditional on every invocation and already idempotent; upgrading to this
  release and re-running `lux hub install` (or `lux hub doctor --fix`) cures
  an already-broken machine automatically. The one-time manual escape hatch
  for anyone who cannot upgrade immediately:
  `launchctl bootout gui/$(id -u)/com.punt-labs.lux; rm ~/Library/LaunchAgents/com.punt-labs.lux.plist`.

- **`setproctitle` moved from the `[display]` optional extra to base
  dependencies.** luxd itself needs its process identity (`luxd-hub` /
  `luxd-display`) for logs, `ps`, Activity Monitor, and the pgrep-diff
  restart wait — not just the display renderer. A `pip install punt-lux`
  without `[display]` used to leave luxd running as `python3`, which meant
  `pgrep -x luxd-hub` never found it and `lux hub restart` hung on the
  post-supervisor wait.
- **`lux hub restart` and `lux display restart` now wait for both a pid
  change AND liveness** before reporting success. luxd sets its process
  title at the top of `main()`, before uvicorn binds, so pgrep can see a
  new pid while the TCP port is still down. The wait now requires
  `pgrep -x` to observe a different pid AND the paths' liveness probe
  to succeed — `HubPaths.is_running()` reads the pid file which luxd
  only writes after `_startup_with_port_file`, and `DisplayPaths.is_running()`
  is a socket-connect probe that witnesses a listener actually accepting.
  The pid capture uses `pgrep -x` before the supervisor call, so the same
  predicate covers a fresh install (`None` → new pid) and an upgrade
  (old pid → new pid).
- **`lux display restart` also confirms the socket's kernel peer credential
  before reporting success.** A connect-success alone can witness the
  wrong owner: during `launchctl kickstart -k`, there is a window where
  `pgrep` already reports the new pid but the OLD display instance still
  holds the socket lease and answers connects. `DisplayPaths.peer_pid()` —
  the same primitive `DisplayPaths.reap()` uses to resolve who is actually
  answering — must also name the new pid.
- **`lux hub restart` was broken (`lux-2ph5`).** The command signalled luxd
  by reading the recorded pid from `~/.punt-labs/lux/hub.pid` and errored
  with `[Errno 2] No such file or directory` whenever the file was absent
  — every upgrade of an already-running luxd hit it. F4's socket
  peer-credential path from `lux-5uc7` does not apply here because luxd
  speaks TCP (port 8430), not a Unix socket. Restart now routes through
  the service supervisor — `launchctl kickstart -k` on macOS,
  `systemctl --user restart` on Linux — which already knows the daemon's
  pid, and then waits for `HubPaths.is_running()` (the pid-file check
  luxd only satisfies after startup completes) plus `pgrep -x` observing
  a fresh pid.
- **`install.sh` did not restart the running daemons after upgrade
  (`lux-w66z`).** `lux hub install` and `lux display install` are
  idempotent under launchd — an already-loaded service is not cycled —
  so a fresh install left the previous processes running with the
  previous bytecode, and every subsequent MCP dispatch missed any new
  code. The script now runs `lux hub restart` and `lux display restart`
  after each install and aborts loudly on failure, matching the
  `warn`→`fail` discipline `lux-2msd` established.

### Added

- **`luxd-display` top-level console script** (`lux-5i3n`), completing the
  binary rename `lux-j169` shipped for the hub only. `uv tool install
  punt-lux[display]` now installs `luxd-display` alongside `luxd-hub`;
  `DISPLAY_SPEC.binary_name` is `"luxd-display"` (was `"lux"`, launched via
  `lux display serve`). `lux display serve` still works — it now delegates
  to the same `DisplayEntryPoint.serve` the top-level binary runs.
- **`lux hub doctor` / `lux display doctor` (`--fix`).** Diagnoses (or, with
  `--fix`, repairs) a service's legacy launchd/systemd registrations and port
  conflicts. Exit codes: `0` clean (or `--fix` reached clean), `1` dirty with
  no `--fix`, `2` `--fix` ran but the machine is still not clean. `--fix` and
  `lux hub install`/`lux display install` invoke the identical
  `LegacySweep`/`PortGuard` objects, never two implementations that could
  drift.
- **`ServiceBackend.restart()` and `ServiceManager.restart()`** — a
  supervisor-native atomic restart on both platforms.  `LaunchdBackend`
  calls `launchctl kickstart -k`, `SystemdBackend` calls
  `systemctl --user restart`. Neither reads a pid file: the supervisor
  already knows the pid the daemon does not itself keep current.
- **`lux-csjb`: `e2e-macos` CI job** — runs `make test-e2e` (the e2e tier
  minus GUI-dependent tests — starts `luxd-hub` and `luxd-display` via
  launchd, no interactive ImGui window) against a real `macos-latest`
  runner's launchd GUI domain. This is the class of defect `lux-j169`
  shipped unnoticed: a renamed disk binary that `launchctl kickstart -k`
  silently hung on, invisible to the ubuntu-latest `test`/`integration`/`slow`
  jobs since launchd only exists on Darwin. **Operator action required:**
  `e2e-macos` is wired into `.github/workflows/test.yml` as a workflow job,
  but GitHub branch protection does not pick up new required status checks
  automatically — add `e2e-macos` to main's required status checks list
  (repo Settings → Branches → main → required status checks) for this job to
  actually gate merges. Until that setting is updated, the job runs and
  reports on every PR but does not block one from merging.
- **`gui` pytest marker.** Marks e2e tests that spawn a real ImGui window
  (GLFW init, a live display session) as distinct from e2e tests that only
  need process/launchd machinery. `make test-e2e` now filters `-m 'e2e and
  not gui'`; the new `make test-e2e-gui` target runs `-m 'e2e and gui'` for
  local use against a real display. `e2e-macos` runs plain `make test-e2e`
  — the marker is the exclusion mechanism, not a hardcoded file list, so a
  future GUI-dependent e2e test is excluded automatically by carrying the
  marker.

## [0.28.0] - 2026-08-21

### Fixed

- **`install.sh` called the retired `lux hub-install` verb (`lux-2msd`).**
  The rename train in `lux-0shg.4` retired flat `hub-install` in favour of
  noun-grouped `lux hub install`, but `install.sh` at the repo root was
  missed and every fresh installer on v0.27.0 hit
  `Error: No such command 'hub-install'`. The luxd LaunchAgent was silently
  never registered — the plugin then couldn't reach a Hub, but the script
  printed "lux is ready!"
  anyway. `install.sh` now calls `lux hub install`, and the failure branch
  is `fail` rather than `warn` so a registration miss aborts loudly instead
  of shipping a broken end-state.
- **Display never showed a window on macOS (#362, `lux-5uc7`).** The Hub
  spawned the display with `start_new_session=True`, which stripped the
  child from the macOS GUI-session bootstrap; the socket handshake
  completed and nothing appeared. The Hub-side spawn no longer creates a
  new session, and the display now installs as its own launchd/systemd
  service under `lux display install` so the OS supervises it directly
  (parallel to `lux hub *`). `lux display serve` in the foreground stays
  attached to its terminal.

### Added

- **`lux display install|uninstall|start|stop|restart|status`** — six
  admin verbs on the display noun group, symmetric to `lux hub *` (from
  `lux-0shg.4`). `restart` mirrors `HubRestart`: SIGTERM the recorded
  display pid, wait for the supervisor to respawn under a new pid, then
  report the new one. `start` reports the running display and skips the
  supervisor call when the socket is already alive, matching `lux hub
  start`'s already-running fast path. `install` registers a per-user LaunchAgent
  (`com.punt-labs.luxd-display`) or systemd user unit (`luxd-display`)
  that runs at login and restarts on crash; the remaining verbs toggle
  and inspect that service. The `install.sh` bootstrap runs `lux
  display install` after `lux hub install` so `curl … | sh` produces a
  working window with no extra step.
- **macOS Dock icon.** The display now applies
  `NSApplicationActivationPolicyRegular` at startup: the window gets a
  Dock icon and is listed in Cmd-Tab (standard macOS app behaviour).
  When the menubar-app epic (`lux-mxvy.3`) ships this flips back to
  `Accessory` and the menubar controls visibility instead — a foreseen
  breaking change tracked with the epic.

### Changed

- **Menu bar reordered so Clients sits second-from-left.** The bar composed
  as `Lux Windows Help [agent bars] Clients`; users scanning left-to-right
  passed the two chrome menus (used least often) before reaching the client
  roster (used most). It now composes as `Lux Clients [agent bars] Windows
  Help`. `OwnMenus.sections()` split into `lux_section()` +
  `chrome_sections()`; `MenuReplica.menu_model()` interleaves Lux → callback
  menus (Clients) → agent menus → chrome.
- **Process names.** The hub identifies as `luxd-hub` and the display as
  `luxd-display` in `ps`, `top`, and Activity Monitor. launchd labels
  and systemd unit names match (`com.punt-labs.luxd-hub`,
  `com.punt-labs.luxd-display`; `luxd-hub.service`,
  `luxd-display.service`). This covers R5 of `lux-mxvy`. `lux hub
  install` unloads and removes any orphan `com.punt-labs.lux.plist` from
  a prior version so the two labels cannot race to bind port 8430 at the
  next login.

## [0.27.0] - 2026-08-21

### Added

- **Slash-command coverage for every non-exempt MCP tool (`lux-0shg.6`).**
  21 new slash definitions under `plugin/commands/` — one per client-tier
  MCP tool — round out the four-surface parity. Filenames are flat and
  dot-separated (`plugin/commands/scene.show.md` → `/lux:scene.show`);
  no cached plugin uses nested command directories, and the design doc
  names commands with dots explicitly, so a dotted filename is the
  slash routing convention adopted here. New commands, by noun:

  - **scene** (7): `/lux:scene.show`, `/lux:scene.update`,
    `/lux:scene.clear`, `/lux:scene.clear-all`, `/lux:scene.ls`,
    `/lux:scene.inspect`, `/lux:scene.table`. The dashboard slot is
    covered by the composed `scene.dashboard` SKILL (see below), not a
    thin slash — the two would register the same `/lux:scene.dashboard`
    name and shadow each other.
  - **frame** (2): `/lux:frame.raise`, `/lux:frame.close`
  - **menu** (2): `/lux:menu.ls`, `/lux:menu.set`
  - **session** (1): `/lux:session.ls`
  - **topic** (3): `/lux:topic.subscribe`, `/lux:topic.unsubscribe`,
    `/lux:topic.publish`
  - **display** (2): `/lux:display.info`, `/lux:display.screenshot`
  - **event** (1): `/lux:event.ls`
  - **error** (1): `/lux:error.ls`
  - **callback** (1): `/lux:callback.pending`
  - **top-level** (1): `/lux:ping`

  Slash file names follow the CLI verb spelling: `scene.clear-all`
  matches `lux scene clear-all` (hyphen), even though the MCP tool
  keeps the underscored `scene_clear_all` (transport convention).

  The existing `/lux y|n` enable/disable command (`plugin/commands/lux.md`)
  is unchanged — it stays at the top level as the per-repo integration
  switch.

  **Not shipped as slash (by design).** Seven MCP tools have no slash
  equivalent, each for a stated reason:

  - `topic_recv` — non-blocking receive; a slash `/lux:topic.recv`
    would fire once with an empty result almost always. Callers wanting
    real-time delivery use the library's `LuxHubClient` listener or an
    MCP poll loop.
  - `session_identify` — identity is declared once per session at
    handshake (DES-057); a slash form invites re-identification
    mid-session, which the identity model does not need.
  - `callback_register` — callback registration is a programmatic
    step of hosting a menu entry; a slash form has no meaningful
    ergonomics (the caller has to provide an opaque callback id).
  - `display_theme_get`, `display_theme_set`, `display_window_get`,
    `display_window_set` — deferred to the display fuse follow-on
    (`lux-5pwu`); once fused, one slash `/lux:display.theme`
    covers get+set (and likewise `/lux:display.window`). Shipping
    four thin slashes now would have to be retired within the same
    epic.

- **Skills reorganized under the scene noun group.** The three existing
  skills move from `plugin/skills/{beads,dashboard,data-explorer}/` to
  `plugin/skills/scene.{beads,dashboard,data-explorer}/`. Their
  `name:` frontmatter is now `scene.beads`, `scene.dashboard`,
  `scene.data-explorer`, so an agent looking for "what can I do with a
  scene?" discovers the thin slashes and the composed skills in one
  place. The session-start hook's `Skill()` allowlist and the
  `scripts/check-skill-permissions.sh` gate are updated to match.
  The `scene.dashboard` SKILL owns the `/lux:scene.dashboard` slash
  outright — the thin scene.dashboard command file was not shipped,
  so the two never collide.

- **`LuxClient` — the public library facade with noun-grouped accessors
  (`lux-0shg.7`).** A downstream Python consumer now holds a single
  `LuxClient` and reaches the Hub through nine noun-grouped accessors —
  `client.scene.*`, `client.frame.*`, `client.menu.*`, `client.session.*`,
  `client.callback.*`, `client.display.*`, `client.event.*`,
  `client.error.*` — plus `client.ping(...)` and `client.listener(...)` at
  the top level. Every accessor method is async and returns the typed
  operation result, dispatched through the shared command singletons in
  `punt_lux.commands` so the library caller runs the same code path as the
  CLI, MCP, and REST adapters. IDE completion on `client.scene.` shows the
  same verbs `lux scene <verb>` (CLI), `scene_<verb>` (MCP), and `/scenes`
  (REST) speak.

### Changed (BREAKING)

- **Library public API swap: `LuxRestClient` / `LuxHubClient` retired from
  `punt_lux.__all__` in favour of `LuxClient` (`lux-0shg.7`).** The
  transport classes remain importable from their submodule paths
  (`from punt_lux.rest_client import LuxRestClient`,
  `from punt_lux.hub_client import LuxHubClient`) for internal callers and
  power users who need to hold a transport directly. They are no longer
  part of the primary consumer surface. Migration table lives in
  [`docs/library.md`](docs/library.md#migrating-from-luxrestclient--luxhubclient);
  a typical port is `client.render(req)` → `await client.scene.show(req)`.
  Cross-repo consumers (vox, z-spec) update in lockstep — beads `vox-oyfs`
  and `z-spec-t7w` track their migration.

- **MCP tool rename train — 22 renames + 1 new tool + frame_split.** Every
  MCP-visible tool now uses the noun_verb form of the design vocabulary.
  There are **no aliases** (PL-PP-1) — any agent invoking an old name after
  this release will error with an unknown-tool response. The full rename map:

  | Old MCP tool | New MCP tool |
  |---|---|
  | `show` | `scene_show` |
  | `update` | `scene_update` |
  | `clear` | `scene_clear_all` |
  | `clear_scene` | `scene_clear` |
  | `inspect_scene` | `scene_inspect` |
  | `list_scenes` | `scene_ls` |
  | `show_table` | `scene_table` |
  | `show_dashboard` | `scene_dashboard` |
  | `set_frame_state` | (split — see below) |
  | `list_menus` | `menu_ls` |
  | `set_menu` | `menu_set` |
  | `list_clients` | `session_ls` |
  | `identify` | `session_identify` |
  | `publish` | `topic_publish` |
  | `subscribe` | `topic_subscribe` |
  | `unsubscribe` | `topic_unsubscribe` |
  | `recv` | `topic_recv` |
  | `register_callback` | `callback_register` |
  | `get_display_info` | `display_info` |
  | `screenshot` | `display_screenshot` |
  | `list_recent_events` | `event_ls` |
  | `list_errors` | `error_ls` |
  | `get_theme` | `display_theme_get` |
  | `set_theme` | `display_theme_set` |
  | `get_window_settings` | `display_window_get` |
  | `set_window_settings` | `display_window_set` |
  | `display_mode` (get variant) | `display_mode_get` |
  | `set_display_mode` | `display_mode_set` |
  | (new) | `callback_pending` |

  The six display get/set renames above were missed in the initial
  `.5` rename train because the display fuse deferral swept them under
  it; they land here as a mechanical follow-on. No behavior changes —
  Python function names, request/response types, and wire semantics are
  unchanged; only the MCP tool identifier moves to the noun_verb form.

- **Frame split — `set_frame_state` splits into two new verbs, not four,
  and the split is not a rename.** The old `set_frame_state(minimized=...)`
  toggled the visibility of a still-alive frame. The two new verbs are a
  different operation on a different lifecycle stage:
  - `frame_raise` — unminimize a live frame and bring it to the front
    (z-order-to-front for a frame the display already holds); a frame the
    display does not hold returns `raised=false` rather than erroring.
  - `frame_close` — tear down the frame's scenes on the Hub. This ends
    the frame's life, it does not toggle its visibility.

  The old operation's minimize aspect is deferred with `frame_lower` per
  the capability-gap section below. The design's four-verb split
  (`raise|lower|close|expire`) needs display-protocol capabilities that do
  not yet exist: z-order lowering (for `lower`) and
  `FrameExpiry.set_deadline` exposed publicly (for scheduled `expire`).

  The old `set_frame_state` MCP tool, `lux frame set-state` CLI verb,
  PATCH `/display/frames/{id}` REST route, and `Operations.set_frame_state`
  facade method are all removed with no alias.

### Not shipped (by design, capability gap)

- **`frame_lower`** — needs a genuine z-order concept in the display
  protocol (only minimize exists today, which is not z-order lowering).
  Follow-on bead.
- **`frame_expire --in <seconds>`** — needs `FrameExpiry.set_deadline`
  exposed through `FrameLifecycle`, currently private to the presentation
  re-show path in `hub/`. Follow-on bead.

### Not shipped (by design, mechanical)

- **Display fuse (`display_theme` / `display_window` / `display_mode` as
  fused get/set tools replacing the six current `get_*`/`set_*` MCP tools).**
  Ratified in the design, but shipping the retirement of the six old
  commands and wiring three fused replacements is a coordinated multi-file
  Protocol refactor. OO ratchet enforcement of per-file per-metric baseline
  prevents such multi-file Protocol refactors mid-edit (the `PostToolUse`
  hook fires `make check` on every `.py` write and blocks any intermediate
  state where a single file has regressed, even briefly, against the
  committed baseline). Will land as follow-on bead once tooling accommodates
  the pattern. The six current tools (`get_theme`/`set_theme`,
  `get_window_settings`/`set_window_settings`, `display_mode`/`set_display_mode`)
  ship unchanged under their current names.
- **`menu_get` MCP tool + `GET /menus/{label}` REST route + `lux menu get`
  CLI verb.** Ratified in the design as a net-new tool; the underlying
  `Operations.get_menu` facade method and `MenuOperations.get_menu`
  implementation shipped in an earlier commit of this bead. The adapter
  wiring (command class + Protocol update + stub update + three adapter
  wirings) is the same multi-file Protocol refactor blocked by the ratchet
  mechanics above. Will land as follow-on bead.
- **`session_inspect` MCP tool + `GET /sessions/{id}` REST route + `lux
  session inspect <id>` CLI verb.** Ratified in the design as a net-new
  tool (extraction of one row from `session_ls`); needs a new
  `Operations.session_inspect(id)` facade method plus the same adapter-
  wiring refactor blocked above. Will land as follow-on bead.

- **The CLI is now noun-grouped, matching the vocabulary the MCP tools and
  REST routes use.** Every flat verb from before this release is retired,
  with no alias (PL-PP-1) — a script or muscle-memory invocation of any of
  these must be updated:

  | Old (retired) | New |
  |---|---|
  | `lux hub-install` | `lux hub install` |
  | `lux hub-uninstall` | `lux hub uninstall` |
  | `lux ensure-hub` | `lux hub start` |
  | `lux hub-status` | `lux hub status` |
  | `lux display` (start the render-loop server) | `lux display serve` |
  | `lux show beads` | `lux beads` |

  `lux hub stop` is new (previously there was no way to stop luxd without
  uninstalling the service).

- **New noun groups**, each wrapping the `commands/` singletons from the
  Humble Object commands layer through a real per-invocation identity:
  `lux scene {show,update,clear,clear-all,inspect,ls,table,dashboard}`,
  `lux frame {raise,close}`, `lux menu {ls,set}`, `lux session {ls,inspect,identify}`,
  `lux display {info,theme,mode,window,screenshot,serve}` (theme/mode/window
  are fused: no argument reads, an argument or option writes), `lux event ls`,
  `lux error ls`, `lux callback register`. Every write accepts
  `--as/--kind/--name/--repo/--agent` (per-invocation identity — the caller
  *being* a different client for one call, not privilege elevation); every
  command accepts `--json/--verbose/--quiet`. Identity flags apply to write
  verbs only — read verbs (`scene ls`, `session ls`, `display info`, ...) use
  the ambient CLI identity from `CliIdentity.resolve` and take no identity
  flags of their own, since a read has no owner to declare.

- **`lux ping`, `lux version`, `lux enable`, `lux disable` gained real
  `--json`/`--quiet` support.** `lux status`/`lux doctor` accept the flags for
  surface consistency (`--quiet` suppresses their existing text output;
  `--json` is not wired to a payload for these two yet — their output is a
  multi-line diagnostic render, not a single value).

- **`LuxRestClient` grew ~20 methods** to satisfy the `commands/` ops
  Protocols the CLI needs (`scene_update`, `scene_clear`, `scene_clear_all`,
  `scene_ls`, `scene_inspect`, `scene_dashboard`, `list_clients`,
  `set_frame_state`, `list_menus`, `set_menu`, the display info/theme/window/
  mode family, `list_recent_events`, `list_errors`, `screenshot`). Split into
  three composed classes (`SceneRestOps`, `DisplayRestOps`, plus
  `LuxRestClient` itself) to stay under the 300-line module-size target.

- **`lux hub stop` implemented**: `LaunchdBackend.stop()` /
  `SystemdBackend.stop()` stop the running luxd process while leaving its
  service registration in place (distinct from `uninstall`, which removes the
  registration too).

- **`CallbackOps` split into `CallbackRegisterOps`/`CallbackPendingOps`**
  (`commands/_ports.py`): the two operations it bundled have different
  reachable transports — `register_callback` has a REST route a REST-backed
  client can implement, `pending_callbacks` does not and never will (see
  below) — so no REST-only client could ever satisfy the combined Protocol.

### Not shipped (by design, not oversight)

- **`lux topic *` (`publish`/`subscribe`/`unsubscribe`/`recv`) and
  `lux callback pending` have no CLI verb.** Both would need a REST route,
  and `tests/rest/test_app.py`'s `_MCP_ONLY` exemption set forbids one by
  ratified design: delivery for these operations runs over the Hub↔Display
  listen leg's push/drain, which a stateless CLI/REST request cannot bind to.
  A route that returns 200 but can never actually deliver is worse than no
  route.
- **`lux mcp` (a stdio MCP server) is intentionally not shipped.** The
  streamable HTTP endpoint at `http://127.0.0.1:8430/mcp` is the
  authoritative MCP transport (the one-code-path epic `lux-7gcz` removed the
  stdio/mcp-proxy path); the Claude Code plugin connects to it directly, with
  no per-session process in the tool path.

- CLI parity guard (`tests/cli/test_parity.py`): every non-admin
  `commands/` singleton must have a reachable Typer entry, or a stated
  exemption. Mirrors the REST route-parity guard
  (`tests/rest/test_app.py`).

## [0.26.0] - 2026-08-19

### Changed

- **The shippable plugin surface moved to `plugin/`, so a marketplace install
  fetches only the plugin.** `.claude-plugin/`, `commands/`, `hooks/`, and
  `skills/` now live under a single `plugin/` directory, which lets the
  marketplace entry use Claude Code's `git-subdir` source (`"source":
  "git-subdir"`, `"path": "plugin"`). That source is a blobless partial clone
  plus a `sparse-checkout set --cone`, so an install stops fetching whole
  directories: `src/`, `tests/`, `docs/`, `tools/`, `scripts/`, `.github/`,
  `.beads/`, this repo's `.claude/` dev config, and the vendored
  `.punt-labs/ethos` persona registry are all absent. Measured against this
  branch on GitHub: 34 files / 1.7 MB of working tree (3.8 MB including
  `.git`) versus 1,177 files / 15 MB (21 MB including `.git`) for an
  equivalent shallow full clone — a 35x file-count and 8.8x working-tree
  reduction. Note that cone mode always materializes the files sitting in the
  *repo root*, so roughly 1.6 MB of root-level documents still travel with an
  install (`.oo-audit.jsonl` 501 KB, `DESIGN.md` 299 KB, `uv.lock` 265 KB,
  `.oo-baseline.json` 186 KB, `CHANGELOG.md` 113 KB); `plugin/` itself is only
  84 KB. Shrinking that remainder means moving root documents into a
  subdirectory, which this change does not attempt.
- Nothing in the surface reaches outside itself at runtime — the MCP server is
  luxd's HTTP endpoint, not a file in the plugin — and both
  `${CLAUDE_PLUGIN_ROOT}/hooks/*.sh` in `hooks.json` and `session-start.sh`'s
  own `dirname "$0"/..` walk stay correct because the whole surface moved
  together. The wheel is unaffected: `uv_build` ships `src/punt_lux` only, so
  the plugin surface was never packaged. **One consequence for anyone working
  in this repo:** dev-plugin loading is now `claude --plugin-dir plugin`, not
  `--plugin-dir .` — the argument is the plugin root, and pointed at the repo
  root it would resolve a `hooks/` that no longer exists there. No user-visible
  behavior change; existing installs are unaffected until the marketplace entry
  is repointed.

### Added

- **`make check` now enforces that the plugin surface stands alone.**
  `scripts/check-plugin-surface.sh` (over `tools/plugin_surface.py`) verifies
  every path the surface uses to address itself, and it also runs in the lint
  workflow — as does `check-skill-permissions.sh`, which was previously in
  `make lint` only and so never ran in CI. The invariant that nothing under
  `plugin/` reaches outside it was documented and true but structurally
  unenforced: every other gate runs against the full source tree, where the
  target of an escaping path is present, so a `../../src/...` reference or a
  `source "$REPO_ROOT/..."` would pass CI and break every sparse-checkout
  install. Four checks: each `${CLAUDE_PLUGIN_ROOT}`/`$PLUGIN_ROOT` reference
  must resolve inside the surface, exist, and — for a shell script, identified
  by its shebang as well as its suffix — be executable;
  no symlink may resolve out or onto nothing; no `source`d file may land outside;
  and the surface may not name the repository root. **Containment is asserted on
  the resolved path, and existence only afterward** — a textual `../` scan and an
  `exists()` check both pass a symlink pointing out of the surface, because its
  text is clean and its target is right there in the source tree, while the
  install gets a dangling link. That ordering governs every check that resolves a
  path, symlinks included: a link contained by the surface but pointing at
  nothing ships broken just as surely. The gate also fails closed if `hooks.json`
  stops carrying a placeholder, since that would mean the extraction pattern
  rotted rather than the surface getting clean. Every file the surface ships is
  read, with binary content skipped by inspecting the bytes rather than the
  suffix: a suffix allowlist has a blind spot shaped exactly like the files it
  omits, and since a hook needs no `.sh` name to be a hook, an extensionless
  script was a place an escaping reference could live while the gate still
  reported the surface clean — and the same reasoning governs the executable-bit
  check, which asks what a file *is* rather than what it is called, so a hook at
  mode 0644 cannot ship merely by having no suffix. The `source` scan reads from
  that same universe minus documentation: a sourced fragment carries no shebang
  and needs no exec bit, so gating the scan on shell classification left its
  plain-relative `source "../../lib/x"` checked by nothing — no placeholder, no
  repo-root variable, no symlink. Markdown stays out because a `source` line in a
  command file is an example, not wiring. Twenty-one tests in
  `tests/test_plugin_surface.py`
  drive it as a subprocess, including negative controls for each rejected shape
  and a control that documented prose is never mistaken for a dependency;
  a guard that never fires is indistinguishable from no guard.

### Fixed

- **`scripts/restore-dev-plugin.sh`'s directory guard could invert its own
  answer under `pipefail`.** It piped `git ls-tree` into `grep -q .`; `grep -q`
  exits on the first match, so once the listing exceeds the 64 KB pipe buffer
  `git` takes SIGPIPE and returns 141, `pipefail` promotes that to the
  pipeline's status, and the `if` reads a populated directory as empty —
  skipping the restore. Demonstrated at 141 against a listing large enough to
  fill the buffer. The listing is now captured into a variable and tested with
  `[[ -n ]]`: one exit status, no race.
- **`scripts/release-plugin.sh` stripped release-only commands from a
  directory that has never existed.** Its `COMMANDS_DIR` pointed at
  `.claude/commands`, which is absent from every commit in this repo's history,
  so the `*-dev.md` removal step was a permanent no-op that reported "No -dev
  commands found — name swap only" whether or not dev commands were present.
  The plugin's own `commands/` — the directory `session-start.sh` deploys from,
  skipping `*-dev.md` — is the one that was meant; both it and the matching
  restore path in `scripts/restore-dev-plugin.sh` now name `plugin/commands`.
- **`scripts/restore-dev-plugin.sh` never restored dev commands, because its
  guard could not be true.** It tested `git ls-tree -d <commit> -- <dir>/`,
  but a trailing-slash pathspec makes `ls-tree` recurse into the directory and
  report the blobs it contains, and `-d` then filters every one of those blobs
  out — so the command printed nothing whatever the commit held, `grep -q .`
  failed, and the restore step was skipped every time. Confirmed against the
  pre-move layout too: `ls-tree -d <commit> -- commands/` was equally empty.
  With the two bugs together the dev-command round trip was inert in both
  directions. The guard drops `-d`; a round trip against a scratch clone now
  strips a seeded `foo-dev.md` on release-prep and restores it afterward, and
  the `-d` variant still reports zero entries where the fixed one reports two.
- **Three suppressed failures in the release and session-start scripts.** Each
  turned a broken state into a quiet wrong answer.
  `restore-dev-plugin.sh` staged the commands directory unconditionally with
  `git add ... 2>/dev/null || true`, which swallowed both "nothing was
  restored" and a genuine `git add` error, so a half-restored state could be
  committed; the `git add` now sits inside the guard that does the checkout, so
  `set -e` aborts on failure. `release-plugin.sh` treated a missing commands
  directory as an empty result — the mechanism that let the `.claude/commands`
  typo survive, every run reporting "No -dev commands found" while tagging a
  release that still carried them; it is now a preflight that refuses, placed
  before the name swap so a failure leaves the worktree untouched, and it is
  the only guard that can work because `find` runs in a process substitution
  whose exit status `set -e` never sees. `session-start.sh` probed
  `plugin.json` with `grep ... 2>/dev/null` and let `DEV_MODE` default to
  false, so a wrong `PLUGIN_ROOT` silently took the *prod* branch and wrote the
  prod MCP tool glob into the user's `settings.json` while a dev plugin was
  loaded; a missing `plugin.json` now fails loudly, which is safe because the
  hook is registered `async`.

## [0.25.0] - 2026-08-17

### Security

- **Scenes and frames cannot alias across connections (DES-086, `lux-ledm`).**
  `HubDisplay` stored every scene and frame under the literal string a client
  submitted, so two connections choosing the same `scene_id` did not error;
  the second silently evicted the first's roots. Two Claude Code sessions
  running vox both pushed `scene_id="music-player"` and the second
  overwrote the first on the shared display. The Hub now composes a
  `ConnectionScopedId` — `f"{connection_id}\x1f{local_id}"` — from the
  writing connection's own `ConnectionId` and the caller's raw string, at
  every scene write and read. Collision becomes unrepresentable, not
  merely checked: two connections cannot construct the identical composed
  key because neither controls the other's `ConnectionId` half. `frame_id`
  is namespaced the same way. The agent↔Hub and Hub↔Display wire protocols
  are unchanged — callers keep passing the same short local `scene_id`;
  vox needs no code change. Model-checked with a fidelity control at
  `docs/scene_id_namespacing.tex` and `_buggy.tex`; the buggy variant
  reproduces the pre-fix collision in 7 states.

### Added

- **`SceneSummary.local_id`.** `list_scenes` now surfaces both the composed
  store key (`scene_id`) and the caller's raw label (`local_id`) so an
  agent can recognize the scene it called `music-player` without parsing
  the composed form.

## [0.24.0] - 2026-08-14

### Fixed

- **Two applets in one session no longer collapse onto one Hub connection.**
  `AppletIdentity.for_session(session_pid)` derived identity from `(repo,
  session_pid)` alone, so lux-beads and a tool's own applet — vox-panel is
  the first case in the wild — both produced the same identity, landed on
  the same Hub connection, and the later `register_callback` clobbered the
  earlier one. The signature is now `AppletIdentity.for_session(program,
  session_pid)`; the caller names its own program (`"lux-beads"`,
  `"vox-panel"`), which becomes a fourth distinctness token in the wire
  `name`. `menu_label` is untouched — the OS menu still reads the repo name,
  the composite is a wire-level distinctness token, not something to read
  aloud. Callers of `AppletIdentity.for_session` must update to the new
  signature; there is no shim.

### Removed

- **The `signal-beads.sh` PostToolUse hook.** It fired `lux hook post-bash`
  on every `Bash` tool call to grep for a `bd` subcommand and push an
  unprompted `lux show beads` refresh — a stand-in from before the beads
  menu had its own applet. The session-owned Beads menu entry (DES-058,
  `lux-beads`) now owns that refresh instead: clicking the entry re-fetches
  and re-pushes the board, so an already-open board goes stale after a `bd`
  command until the next click rather than updating automatically. Removed
  the hook, its `hooks.json` wiring, `handle_post_bash`/`read_hook_input`/
  `_BD_CMD_RE` from `service/hooks.py`, and the `lux hook post-bash` CLI dispatcher.

## [0.23.1] - 2026-08-08

### Changed

- **`scene/` is gone; its state lives under `display/replica/`.** The package
  wore a domain-noun name for state that only ever existed on the Display
  tier — `SceneManager` is now `SceneReplica`, `MenuManager` is `MenuReplica`,
  both in `display/replica/` beside `Frame`, `FrameBook`, `WidgetState`, and
  the new `WidgetStateStore`. `scene/rgba_buffer.py` moved to
  `display/renderers/rgba_buffer.py` beside its text and float siblings.
- **`display/server.py` is `display/render_loop.py`; `DisplayServer` is
  `RenderLoop`.** A class in `display/` no longer needs `Display` in its name
  to say what tier it is on. Move and rename only — the module's own
  1,082-line decomposition is still owed, separately.
- **`display_client.py` is `hub/display_link.py`; `DisplayClient` is
  `DisplayLink`.** It is the Hub's socket client of the display, not
  Display-tier code, despite the old name and location — moving it closes the
  one Display→Hub import in the tree. The unrelated agent-side wire-decode
  factory the same file held moved to `wire/model/agent_factory.py`.
- **`QueryDispatcher` is `QueryRouter`; `SocketServer` is `SocketListener`.**
  Both now live under `display/` with their callers. No bare `*Dispatcher` or
  `*Server` names a job.

Every module above is a pure move and rename with no behavior change; the
full design and rationale is
`docs/architecture/scene-display-packaging-design.md` (removed; in git history). Any code importing the
old paths or class names directly (outside this package) needs updating.

### Fixed

- **A click on an already-dismissed dialog's descendant could still fire.**
  `HubInteractionDispatch` resolved a clicked element by id without checking
  whether it, or an ancestor, had been marked removed — a dialog dismissed out
  from under a race, or a click delivered after dismissal, could still run a
  confirm/delete handler on the Hub's authoritative copy. A new `DismissalWalk`
  drops the click instead, restoring behavior the earlier `Display.interact()`
  had and the D21 migration lost.

### Security

- **`cryptography` 49.0.0 → 50.0.0.** Fixes a PKCS#7 EnvelopedData decryption
  Bleichenbacher oracle, vulnerable range `>=44.0.0, <50.0.0`
  ([Dependabot alert #52](https://github.com/punt-labs/lux/security/dependabot/52)),
  reached in production via `fastmcp` → `authlib` → `cryptography`.

### Removed

- **`punt_lux.wire.model.display.Display`.** The display-tier scene mirror had no
  production caller left once `DomainPump` went, and it carried a second
  implementation of ownership, dismissed-ancestor, and click validation beside
  the Hub's. `HubDisplay` is the one store and `HubInteractionDispatch` the one
  dispatch surface; the tests that drove the mirror now drive them.

## [0.23.0] - 2026-08-03

### Added

- **Every client's submenu carries a `Details` command.** It shows that
  connection's state as a frame of its own: what kind of client it is, the name
  it declared, its repository, how long it has been connected, its lease, the
  topics it subscribed to, and the scenes it owns. The wire identity the labels
  no longer carry lives here, where state belongs. The Hub answers this command
  itself — it reports its own record of the connection and runs nothing outside
  luxd — and it reports the same facts `list_clients` returns, so the menu and
  the introspection read can never describe a client differently.
- **`list_clients` reports each client's lease.** The `lease` field carries the
  effective term — the one its kind holds when it declared none — not just what
  the client asked for. It is one of two states, `{"kind": "expiring",
  "seconds": N}` or `{"kind": "permanent"}`, rather than a number with a magic
  value in it: luxd's own built-ins never lapse, and written as a float that
  reads as `Infinity`, which no JSON can carry.
- **Applets — small session-bound programs that own a menu entry.** An applet
  runs for the life of one Claude Code session, in that session's repository
  and shell, holding its own connection to luxd. It exists because luxd cannot
  do this work itself: launchd starts luxd with no `PATH`, no repository, and
  no repository credentials, while the session has all three. Applets are for
  software Punt Labs did not build; `lux-beads` is the first.
- **A session gets one applet, however many times its hook fires.** `/resume`
  and `/clear` both fire SessionStart again against the same process, and
  every firing used to start another `lux-beads` under the same session
  identity — one identity is one Hub connection, so each new applet took the
  session's callbacks from the one before it and the menu entry flapped
  between them. An applet now claims its session before it serves it, under a
  lock on `$TMPDIR/lux-beads-<session pid>.pid`: the holder serves, and a
  second one says the session is already served and exits without connecting
  to anything. The lock arbitrates rather than the pid written inside it,
  because the kernel drops a lock when its holder dies — no stale claim to
  recognise, no recycled pid to mistake for a live applet, and two applets
  starting at the same instant cannot both find the session free. The
  session-start hook checks for a running applet before it spawns one, so the
  ordinary re-fire costs no process at all.
- **The Beads menu entry is automatic.** The plugin's session-start hook
  launches `lux-beads`, which registers the entry on connect and refreshes the
  board when it is clicked. Neither the hook nor the `/lux:beads` skill asks
  the agent to register a callback or poll for clicks any more. Measured on
  the author's machine: 0.43–0.56s from spawn to the entry being visible in
  the menu.
- **A click says where its time went.** The applet reports one line per click,
  timing each stage separately and ending with the whole wait — for example
  `click beads: answered 97 ms, fetched 2340 ms, built 12 ms, pushed 45 ms,
  total 2494 ms`. A board that was slow to arrive now names which stage was
  slow — the `bd` query, the board build, or the push to luxd — instead of
  leaving them to be told apart by guesswork, and a user who reports it can
  paste one line that carries the whole story. A click that failed reports the
  stages it reached, which is how far it got. The applet logs at INFO, so the
  line is written for every click, into the log the session-start hook gives it
  — `$TMPDIR/lux-beads-<session pid>.log`. A click that broke the 100 ms answer
  budget goes out at WARNING instead, so it is read even where the floor has
  been raised above INFO.
- **The read from `bd` is broken down, on lux's side of the boundary.** Reading
  the issues is four things, and only one of them is `bd`'s: lux starts a
  process, waits on it, reads what comes back, and turns it into rows. Each is
  now measured separately and reported with the stage that did it — a real
  click reads `fetched 4899 ms (spawn 4, bd 4894, parse 0, 66 kB, 50 rows)`, so
  the 4894 ms is `bd`'s and everything lux does around it is 5 ms. `bd`'s own
  wall time stays one figure, because what happens inside it is not lux's to
  instrument, and the counts are there because a four-second wait for fifty rows
  and a four-second wait for fifty thousand are different problems. The reload
  behind a standing board carries the same breakdown. This changed how lux runs
  `bd`: `Popen` instead of `subprocess.run`, so the spawn and the wait are two
  numbers rather than one, with the same 60-second bound now applied to the wait
  and an overrunning `bd` killed and reaped rather than left behind.
- **A click shows the board the applet already has.** Reading the issues is a
  query to a hosted database and it is the whole wait — one measured click spent
  4873 ms of its 4915 ms there. So the click stops waiting on it: the applet
  loads a board as soon as its entry is registered, and holds the board from
  every click after that, so a click answers with real issues and reloads behind
  them instead of opening "Loading issues…" and waiting. That board goes up on
  every click, whatever the frame raise answered: a frame coming forward says a
  board is up, not which board, so a refresh whose push never landed cannot
  leave a stale board in front of a user while the applet holds newer issues.
  The fresh board replaces the standing one in place and never takes focus. A load that fails
  leaves that board standing and says why in the log, so a `bd` that has stopped
  answering costs a log line rather than the board. When the warm-up and a click
  overlap — the case the warm-up exists for — the board kept is the one whose
  load *began* last, because a query's snapshot is fixed when it starts: a slow
  warm-up that returns after a click read fresher issues cannot put the staler
  ones back on screen. A session with no board yet
  opens the placeholder and waits, exactly as before. The click's line says
  which it was: `click beads: answered 28 ms (cached board), refreshed 4310 ms,
  total 4341 ms` — one figure for the reload, because the user was reading their
  issues throughout it and waiting on no stage of it.
- **A click is answered while the click before it is still loading.** Servicing
  ran on the connection's receive path, which reads the next frame only when the
  handler for this one returns — so a second click could not be raised or
  acknowledged until the first click's reload had finished, which is a menu
  entry that does nothing for the length of a `bd` query. A click is now started
  and the frame behind it read at once, so every click gets its own answer
  inside the budget. The work behind them is one piece of work: a click arriving
  while a query is running answers from the board the applet holds and stands
  down rather than starting a second `bd`, and the running query's board goes
  into the frame it just raised, so it serves both. Drumming on the entry costs
  one answer per click and no extra queries. The click that stood down says so
  rather than reporting figures for a query it never ran — `click beads:
  answered 24 ms (cached board), stood down 0 ms (a load was already running),
  total 25 ms`.
- **An applet leaves when its session does.** It is handed the session's
  process id at spawn and checks every five seconds whether that process still
  exists, exiting when it does not — so an applet cannot outlive its session
  even when the session is killed rather than closed, which is exactly when a
  shutdown hook would not fire. Measured: 4.4–6.4s from the session ending to
  the applet exiting. The Hub's lease sweeps the menu entry underneath this
  regardless.
- **Every process on the click path now times its own work.** The applet
  already reported its stages; the two processes between it and the glass said
  nothing. luxd logs one line per mutating operation — `op render
  scene=beads-lux 14 ms` — covering the scene installs, the frame raise, the
  menu push, and the clears, and the display logs the other half from the
  message arriving to the buffer swap that first painted it: `paint
  scene=beads-lux 41 ms`. A frame raise is logged where it actually takes
  effect (`raise frame=beads-lux applied`), which is the visible half of a
  click. No process vouches for another's clock: each figure is measured by
  the process that did the work, so a slow click is attributed rather than
  argued about. Read-only queries are not timed — they change nothing a user
  sees, and a line each would bury the mutations. Both lines are at INFO,
  which is at or above each process's default floor.

### Changed

- **The menu bar has one `Clients` menu — the live roster of what is connected
  to the display.** Every client that registers a command now appears under it
  as its own submenu, whatever kind of client it is: voxd's music player, a
  session's Beads applet, an on-demand tool. Before, each one took a top-level
  submenu of its own, and with several live the bar filled with near-identical
  entries labeled `lux · lux · #4b97` — the label crammed kind, repository, and
  process id together because a flat bar had nowhere else to carry the
  difference. Now the hierarchy carries it and the labels stop trying to.
- **Clients are named the way a person names them.** A client is called after
  the repository it works in — `lux`, `quarry` — or after itself when it works
  in none, as a machine-wide daemon like `voxd` does. Two clients that read the
  same way are numbered: `lux`, `lux (2)`. A number lasts only while there is
  another client to be told apart from: when one leaves, the name it frees goes
  back to a client still numbered against it, so nobody is left wearing `(2)`
  alone. Nothing else moves a name — while two clients of one name are both
  connected neither label changes and the two never swap, so a menu entry never
  renames itself under the pointer.
- **Command names are plain again.** A leaf under a client reads `Beads` or
  `Music`, with nothing appended, because the client it belongs to is the menu
  above it.
- **A menu callback may only be registered by a connection that can be pushed
  to.** `register_callback` is refused — over MCP, REST, and the client library
  alike — unless the calling connection holds luxd's listen leg, with a named
  reason saying what to hold and how. A caller that could never be told its
  menu item was clicked must not own one, and no interval a client would
  actually poll at can meet what a menu implies.
- **One beads board per repository.** `lux show beads`, the post-`bd` refresh,
  and a session's menu entry now all refresh the same `beads-<project>` scene,
  so they land in the tab already on screen instead of opening a second
  identical one.

### Removed

- **The per-session stdio MCP proxy (`lux mcp-serve`).** The plugin connects
  straight to luxd's HTTP endpoint again, as it did in 0.21.0. The proxy was
  reintroduced to give a session a connection its menu clicks could be pushed
  down; applets provide that without putting a hop in front of every one of a
  session's MCP calls.
- **`pending_callbacks`, the polling pickup leg** — the MCP tool and the
  `GET /menus/callbacks/pending` route. With push the only delivery, it could
  no longer return anything: a registered session is pushed its clicks, and a
  session that cannot be pushed to now owns no callback to have clicks for.
  Apps receive clicks through `LuxRestClient.listener(...)`, registering from
  its `on_connect` hook.

### Fixed

- **A malformed menu costs its own menu and nothing else.** The display now
  checks a replicated menu where it arrives from the Hub rather than trusting
  the payload downstream: a menu whose `items` is not a list, whose label is
  missing, or whose entry carries neither an id nor the `---` separator is
  refused there and logged by field name (`callback_menus.0.items: expected a
  list, got 7`). Before, such a payload raised while the model was composed —
  blanking the *whole* menu bar for the frame — and raised again inside
  `list_menus`, so the introspection query answered nothing at all instead of
  answering about the menus that were fine. The display now accepts exactly
  what the Hub accepts from an agent, so neither tier quietly repairs the
  other's payload.
- **The display's `list_menus` query reports where each line sits.** Every menu
  line now carries the menus above it (`["Clients", "lux"]`) instead of one
  label, so two clients that both offer `Beads` can be told apart in the
  display-side read, and the Hub's menu and the display's can be compared line
  for line. The field replaces the old single `menu` name.
- **A published event now carries what happened.** An element that declares
  `"publish": ["my.topic"]` fired its topic on every interaction and sent an
  empty payload with it, so a subscriber learned that *something* happened on a
  topic and nothing else — which row was clicked, what a slider was set to, and
  which element it was all went to the sink and were dropped one call before it.
  The publish now carries the event's own data: its kind, the scene and element
  it landed on, and its fields — a table selection's `row_ids` and `anchor`, an
  input's `value`, a tab bar's `tab_id`, a header's `open`. The event renders
  that mapping itself, so a new interactive kind publishes correctly without the
  decorator learning anything about it. The shape is documented in
  [the library guide](docs/library.md#what-a-published-event-carries).
  A subscriber that read nothing from the payload before is unaffected; one that
  wants the clicked row reads `anchor`, which the unordered selection set cannot
  name. A button's `publish` *mapping* form (`{"topic": ..., "payload": ...}`) is
  unchanged — that payload is the app's own message, sent verbatim.

- **One click on a collapsing header moves it once.** The renderer wrote the
  Hub's value into ImGui's own stored header state every frame, so a click
  opened the section, the next frame snapped it shut (the Hub had not heard
  yet), and the confirming re-push opened it again — three rendered states
  for one click. The header now holds the click's own transition until the
  Hub answers, fires once per click rather than once per frame, and a
  rejected toggle converges back to the Hub's value. The reconciliation is
  specified in Z (`docs/header_toggle_reconciliation.tex`) with three
  fidelity controls that reproduce the shipped defect and both careless
  half-fixes. An interaction evicted from the pending buffer — aged or
  overflowed, so no Hub answer will ever come — now gives up the state it
  latched: the header's optimistic open, a pending tab switch, and a
  committed-but-unanswered input value all revert to the Hub's authority
  instead of standing forever, and a stored flag slot is read as a flag or
  not at all (a stray non-bool value can no longer hold a header open or arm
  a refocus).
- **One identity is one connection even when the client does not encode its
  headers.** Identity crosses as `X-Lux-Client-*` header values, and the two
  transports disagree about everything but ASCII: the WebSocket client sends
  UTF-8 bytes where the HTTP client sends latin-1, and luxd decodes both as
  latin-1. A client that sends its name raw — every released `punt-lux`, and any
  client that does not use `ClientHeaders` — therefore gave luxd two different
  names for one identity as soon as that name held a non-ASCII character. The
  name is what the connection id hashes, so the client's listen leg bound one
  connection and its REST calls another: `register_callback` was refused for
  holding no listen leg, permanently, and neither log said why. luxd now
  recovers such a value on the read — bytes it decoded as latin-1 that spell
  valid UTF-8 are re-read as UTF-8 — so both legs resolve to one connection
  whichever way the client encoded them. Percent-encoding on the way out
  (shipped earlier in this release) only ever governed the clients we ship;
  this is the half that covers the ones we do not.
- **The display log is readable again.** Every renderer's `render`, and the
  paint loop that called them, carried a call-tracing decorator that logged one
  DEBUG line per element per frame. Against a live window that is sixty lines
  per element per second: a log sampled while this was running held 31,464 DEBUG
  lines, of which 31,254 — 99.3% — were the trace, and the 197 lines that said
  something were buried among them. The trace is removed from the per-frame path
  and kept on the event-driven paths, where one line still means one thing
  happened.
- **`make restart` no longer puts the display at DEBUG nobody asked for.** It
  exported `LUX_LOG_LEVEL=DEBUG` as a default onto the display it spawns, which
  overrode the display's own INFO floor on every restart. The variable is now
  passed through rather than defaulted: an operator who exports it still reaches
  both processes, and an operator who has asked for nothing gets luxd at DEBUG
  for its timings and the display at INFO. An empty `LUX_LOG_LEVEL` is read as
  unset rather than as a mistyped level, so clearing the variable no longer
  warns on every start.
- **A transient socket hiccup no longer makes a live display unreapable.**
  Reading the socket owner's peer credential failed the whole read on one
  refused connect, so `reap` could report that a display which was plainly
  running could not be resolved and refuse to act. The read now retries across
  a bounded window, matching how the liveness probe already treats an ambiguous
  connect.
- **One identity, one connection id.** A declaration read from request headers
  omits an absent field while one dumped from a `ClientIdentity` carries an
  explicit `None`; the two hashed to different connections. An app deriving its
  own connection id from the identity it holds now gets the connection its own
  socket will bind.
- **Identity crosses both transports intact.** Identity header values are
  percent-encoded on the wire, so the WebSocket leg (UTF-8) and the HTTP leg
  (latin-1) read the same bytes as the same identity. Before, a repository
  path with a non-ASCII character split one session into two connections and
  its menu entry silently never appeared. Plain-ASCII values cross unchanged.
- **Menu entries survive a reconnect and leave with their owner.** A
  session's entries are withdrawn the moment its listening connection ends —
  no more ghost entries whose clicks report success into a queue nobody
  drains — while a transient drop heals automatically: the connect hook
  re-registers on every handshake. A superseded or lease-swept connection's
  teardown removes only what it owns, so it can never strip its successor's
  entries, writer, or subscriptions. The succession rules are
  ProB-model-checked (`docs/listen_lifecycle.tex`).
- **A click on a menu entry launches instead of waiting on a database.** The
  first thing a Beads click did was run `bd`, so nothing at all happened until
  the query returned — and the board was usually already on screen, so the
  common case was waiting on a database to be shown what was already there. A
  click now raises the board's frame first, which is the whole answer in that
  case; a click with no board up opens one with a "Loading issues…" placeholder;
  and `bd` runs behind whichever happened. Measured on the author's machine:
  median ~55 ms from click to visible response, with the one breach in each run
  being the first click — the cold path, which has no frame to raise and pays a
  second round trip to open one. The per-click line carries this number and
  every stage behind it, and the applet writes it at INFO for every click; over
  budget, it goes out at WARNING instead.
- **A frame can be raised.** `POST /display/frames/{id}/raise` (and
  `LuxRestClient.raise_frame`) brings a frame to the front, restoring it first
  if it was minimized. A frame the display does not hold answers `raised: false`
  rather than failing, so a caller learns to push one. This is the only focus
  change a client may ask for, and only on the user's behalf: a menu click
  naming a frame is the user reaching for it.
- **The bar never shows an entry whose callback has gone.** A reconnect that
  beats its predecessor's teardown clears the predecessor's entries as it takes
  the connection, and the bar is now re-pushed at that moment. Before, the
  clearing was silent and nothing was guaranteed to correct it: the arriving
  session may register nothing of its own, and clicking a cleared entry found
  the fault rather than repairing it.
- **A dropped click says so.** A session's pending-click buffer is bounded, and
  reaching that bound discards the oldest click — one that was already reported
  as routed. luxd now logs which connection and which callback lost it, instead
  of discarding it silently.
- **A failed click no longer costs the session its menu entry.** A click
  whose board build fails renders the error in the window; a click that
  cannot reach the Hub (a `make restart` mid-click, a slow push) logs
  visibly and leaves the listening connection intact. A slow `bd` no longer
  starves the lease keepalive, so servicing a click can no longer expire the
  session doing the servicing.
- **`lux doctor` no longer hangs** when `claude plugin list` does not
  answer: the probe is bounded at 10 seconds and reports "did not answer"
  distinctly from "not installed".
- **The World menu and the menu bar are one menu.** Both now render from a
  single menu model as two projections — identical entries (agent bars and
  the session-registered callbacks alike) with identical click routing from
  either surface. Dynamically registered entries such as a session's Beads
  or voxd's Music appear in the World menu, which previously showed only
  hard-coded sections. Both surfaces also fail identically: one guarded
  render path keeps the ImGui window stack balanced even when a menu
  action's event emission fails mid-click.
- **Scene updates no longer steal focus.** Re-pushing an existing scene — a
  beads refresh, a now-playing update — repaints it in place: a minimized
  frame stays minimized, the focused frame keeps focus, and the selected tab
  stays selected. Only a genuinely new scene raises its frame and takes
  focus. The user controls what is front-most; updates do not.

## [0.22.1] - 2026-07-29

### Removed

- **The built-in luxd-side Beads Browser.** luxd no longer registers a
  permanent-lease "Lux — Beads Browser" session and no longer runs `bd`
  in-process. luxd's launchd environment has no `PATH`, no repository
  credentials, and no repository working directory, so a click on the built-in
  produced `bd unavailable — No such file or directory: 'bd'`. Beads now
  belongs to the session that has a repo shell: each lux-enabled session
  registers its own Beads menu callback and services a click by running `bd`
  from its own working directory. `BuiltinBeadsCallbacks`, its startup
  registration, `BeadsBrowser.render()`, and the `BeadsBoardInstaller` are gone;
  the `bd` load-and-shape payload machinery the CLI's `lux show beads` uses is
  unchanged.

### Added

- **`register_callback` MCP tool.** A session registers its own menu callback
  over MCP (the same operation the `POST /menus/callbacks` REST route exposes),
  guarded by the same identity challenge as a scene write. This lets a
  lux-enabled Claude Code session put its own repo-labeled Beads entry in the
  menu and service the click from its shell.

## [0.22.0] - 2026-07-29

### Removed

- **The `register_tool` menu path.** The `register_tool` MCP tool, the
  `POST /menus/items` REST route, and the display's per-connection
  registered-items machinery are gone — a menu item is a session callback
  now (`register_callback`), withdrawn with its session's lease. Agent menu
  bars via `set_menu` are unaffected.
- **The legacy render path is gone** — the element migration's final step.
  Every element kind renders through the Element-ABC / Hub-Display
  architecture; the legacy dataclass classes, their codec registry, and the
  four legacy display renderers (about 4,900 net lines) are deleted, with a
  structural test guarding against reintroduction. **The `paged` group layout
  is removed from the wire contract** (operator-ruled): an agent sending
  `layout="paged"` or the `pages`/`page_source` fields gets a named rejection
  explaining the removal. Native scrolling covers the use case; pagination
  can return later as a purpose-built feature. The display also now survives
  a version-skewed peer: an undecodable pickled element is rejected by name
  instead of killing the display process, and container decode errors name
  the parent container holding the bad child.

### Added

- **The menu bar shows live sessions.** The display renders the Hub's
  session-then-callback tree — one submenu per live session ("name — repo"),
  its callbacks as entries — updated whenever a session registers, withdraws,
  or lapses. A click travels from the pixels through the Hub to the owning
  session's delivery leg, end to end. Agent-defined menu bars (`set_menu`)
  are unchanged, and the built-in beads browser is now itself a
  permanent-lease callback session invoking through the same path.
- **Buttons can publish.** An in-scene button may declare
  `publish: {topic, payload}`; a click fires Hub-side and publishes the
  payload to the topic on Hub pub-sub, reaching WebSocket and MCP
  subscribers. Composes with regular click handlers; a blank topic rejects
  the element tree before render.
- **Menu items are session callbacks now.** An identified session registers a
  named callback (`POST /menus/callbacks`, guarded by the same identity
  challenge as a scene write); the menu shows one submenu per live session that
  registered one, labeled from the session's identity and the repository it
  connects from, with its callbacks as the leaves — the uniform
  session-then-callback shape, whatever the count, and two sessions are never
  merged. A callback lives on its session, so it leaves the menu the moment the
  session's lease lapses. A click routes to the owning session's bounded hold;
  the delivery legs that drain it, and the display rendering, arrive in the
  following slices. See `docs/architecture/menu-capability-model.md` (removed; in git history).
- **Menu clicks are delivered to their owning session.** A click's held
  invocation reaches the session three ways, chosen by how the session connects,
  never by a client-kind branch: an MCP session polls the `pending_callbacks`
  tool, a periodic/cron client polls `GET /menus/callbacks/pending` (both drain
  the caller's own hold), and a persistent daemon is **pushed** the click the
  instant it lands, over a new WebSocket listen leg at `/ws`. The persistent leg
  works click-to-handler end to end.
- **`LuxHubClient` — the persistent hub client.** Import it from
  `punt_lux.client.hub_client` (or use `rest_client.listener(...)`, sharing one identity).
  It holds a
  live WebSocket to `luxd`, subscribes to pub-sub topics, and dispatches both
  those events and the menu callbacks routed to its session to app handlers in a
  blocking receive loop that renews the lease on contact and reconnects on a
  dropped connection. The Hub buffers clicks missed during a gap and drains them
  on reconnect. The wire frames are typed (pydantic, discriminated by `kind`).
- **Sessions declare their own lease.** `ClientIdentity.lease_ttl` (5 s–1 h,
  rejected outside the bounds, carried on both REST and WebSocket identify) —
  a daemon declaring 30 s vanishes from the menu on the lease timer if it
  dies; sessions that declare nothing keep their kind defaults, so luxd's
  built-ins stay permanent. Daemons identify explicitly via
  `LuxRestClient.for_identity(ClientIdentity(...))`; `connect()` remains the
  CLI's context-deriving path, and `ClientIdentity` is now a public export.
- **`LuxRestClient` is the public Python library API.** Now imported as
  `from punt_lux.client import LuxClient` — typed requests and results, no display extras required, and
  client identity built in. Python programs use the library; shell scripts and
  cron jobs may still call the REST routes directly.
- **The CLI identifies itself on every run.** Identity derives from the git
  root (override with `LUX_CLIENT`, headless fallback otherwise), so scenes
  installed from a repo are owned by that repo — `lux show beads` boards now
  attribute truthfully.
- **Client sessions carry TTL leases.** Any authenticated contact renews;
  expired sessions are swept opportunistically, so identified REST callers no
  longer accumulate forever. Per-kind defaults: MCP sessions 30 min, CLI runs
  90 s, apps permanent.
- **Anonymous REST writes are rejected.** An identity-less scene-owning write
  now returns 401 with the identification-required challenge (reads stay
  open), completing the phased shutdown of anonymous ownership.
- **Scene owners are real identities now.** Ownership records carry the
  declared identity (kind, name, repo) snapshotted at install — attribution
  survives the owning connection's departure — and `list_scenes` reports
  structured owners. The anonymous shared `rest` pseudo-session is gone:
  every REST request resolves its own identity, two anonymous callers never
  share a connection, and an identity-less write still works but carries an
  identification-required signal (the first step of phasing anonymous REST
  out). Reads stay silent.
- **Clients can identify themselves.** A new `identify` MCP call lets a
  session declare who it is — kind (`mcp-session`, `cli`, or `app`), name,
  repository, and optionally an agent handle — and `list_clients` shows the
  declared identity beside each connection. This is the first slice of the
  client-identity model: an "identification required" error shape now exists
  (HTTP 401 on REST) for operations that will demand identity in the next
  slice. Identity is attribution only — nothing about scene lifetimes
  changes.

- **The table's grid/detail split is draggable.** Every `show_table` view with
  a detail pane now renders the grid and the detail as two panes separated by
  a horizontal divider you can drag to reallocate their heights. The dragged
  ratio is display-local view state — it survives scene re-pushes (the beads
  poller included) and clears when the scene is removed. The initial split
  still comes from the Hub-side default, biased toward the detail.

- **The table migrated to the Element-ABC path — all 25 kinds now on the new
  architecture.** The core `table` is a basic data grid: columns, rows, a
  `key_column` attribute (index or column name) giving every row a stable id,
  and a `selection_mode` of `none`, `single`, or `multi`. Row selection is
  Hub-authoritative and survives sorting, filtering, and row reordering
  because it names key values, never positions. Multi-select uses ImGui's
  native API (ctrl/shift/box gestures); column sort now actually works (the
  legacy flag drew arrows that did nothing); the built-in 10-row pager is
  replaced by native scrolling. Filter bars, search boxes, and detail panels
  are no longer table features — they are compositions of existing elements
  wired through Hub-side handlers, with `FilteredTableModel` holding the full
  row set and full selection so filtering never forgets a hidden selection.
  `show_table` gained `key_column` and `table_id` parameters and builds the
  composed experience server-side; the beads browser and data-explorer are
  rebuilt on the same composition. Columns auto-size proportionally to their
  content when no explicit widths are given, and the grid reserves scroll
  space so a detail panel stays visible below it. REST gained
  `PUT /scenes/{id}/table` and `/dashboard` routes that construct the
  composition server-side — pushing a composed table as plain JSON through
  the generic render route cannot carry the Hub-side filter and detail
  handlers, so table/dashboard callers must use the dedicated routes.
- **Tree, plot, and draw migrated to the Element-ABC path.**
  The three kinds now self-validate at the Hub: a malformed plot series
  (non-string label, non-numeric coordinate), a wrong-schema draw command, or
  a label-less tree node is rejected back to the agent with an error naming
  the offending index and field — payload classes that previously crashed the
  display or rendered silently wrong. Tooltips are functional on all three
  kinds. Tree node expansion stays display-local view state. The legacy tree
  node-click event was removed with the migration; it had no consumers.
- **Geometry introspection.** `inspect_scene` (MCP and REST) accepts
  `want_geometry`; the reply carries each painted element's on-screen
  rectangle plus z-order — a paint-sequence number per element and a window
  stacking index — read from the display's last completed frame. An element
  that didn't paint (collapsed, clipped, closed) is absent from the map.
  Geometry stays display-local state; the query only reads it. Capture costs
  about 40 µs per frame for a 50-element scene. Agents can now verify size,
  position, overlap, and stacking without a human looking at the screen.
- **Inline image data renders.** An `image` element with base64 `data` now
  decodes and paints (content-hash cached), where it previously fell through
  to its alt text. A malformed payload degrades to alt text with one warning
  in the display log — never a crash, never once-per-frame log spam (missing
  image files also now log once instead of every frame).
- **Optional frame TTL.** A frame can carry `ttl_seconds` at show time (MCP
  `show` and REST `PUT /scenes/{id}` via `frame.ttl_seconds`); the Hub retires
  the frame when the TTL elapses, removing its scenes from both the Hub store
  and the display. No TTL means the frame is permanent until dismissed. TTLs
  exist at the frame level only.

### Changed

- **Every agent scene renders in a frame.** A `show()` (MCP, REST, or CLI)
  that names no frame gets one synthesized — `frame_id` is the scene id, the
  title comes from the request — so all agent content is closable, can carry
  a TTL, and is removed cleanly; frameless rendering is reserved for the
  display itself (the background and idle screen). The unframed render path
  is deleted. Frame options (`frame_size`, flags, layout, `ttl_seconds`) now
  take effect whether or not a `frame_id` is named.
- **Element migration batch B4: `window` and `modal` are on the Element-ABC
  path** (21 of 25 kinds migrated). A modal is now dismissal-convergent:
  the close button and Escape route through the Hub, a dismissed modal is
  removed (a re-push cannot resurrect it), and if the dismissal cannot reach
  the Hub the popup visibly reopens rather than silently diverging. Clicking
  outside a modal deliberately does not dismiss it — a modal blocks. A window
  element keeps its view state (drag/resize) local to the display and
  deliberately has no close affordance — dismissal belongs to frames.
  Renaming an open modal or window no longer dismisses it or resets its
  position.
- **Interaction events are element-owned.** Each interactive element declares
  its wire kind, payload validation, and event construction on its own
  `RemoteDispatchSpec`; the central event-building ladder is deleted. A
  remote invocation naming the wrong kind — or no kind at all — gets a named
  denial instead of being guessed at, and a new interactive kind registers in
  exactly one place.
- **Element migration batch B1: `image`, `separator`, `spinner`, and
  `markdown` are on the Element-ABC path** (19 of 25 kinds migrated; the
  legacy code for each is deleted). User-visible effects: `tooltip` now works
  on all four kinds (the legacy path silently dropped it); an `image` is
  either a path image or a data image, validated one-or-the-other with named
  errors; a `spinner` rejects a zero or negative `radius` instead of
  invisibly painting nothing.
- **An element with an empty `id` is rejected at decode with a named error**
  (separators excepted — they are anonymous by design). Previously an empty
  id could crash the display window mid-install.
- **Scenes survive their session.** A disconnected or idle-reaped MCP session
  no longer takes its rendered frames with it — subscriptions, inbox, and menu
  items are still cleaned up, but what's on screen stays until the user closes
  the frame, the agent clears or empties the scene, or a frame TTL expires.
- **An empty-element push now removes the scene** (and closes its frame)
  instead of storing an empty husk. A zero-row table is still content — only a
  push with no elements at all is a removal.

### Fixed

- **Clearing is scene-scoped and honest.** A new `clear_scene` MCP tool and
  `DELETE /scenes/{scene_id}` REST route clear one scene; `clear()` empties
  only the caller's scenes. Clearing one scene no longer blanks every board on
  the display, a cleared scene blanks into its own frame (custom frame
  bindings preserved), and a clear that removes nothing says so — an unknown
  scene returns not-found and an unowned scene a rejection, never a false
  "cleared". The dead global-clear wire machinery is deleted.
- **Markdown arrows render.** The markdown renderer now uses a packaged,
  subsetted DejaVu Sans quad (~648 KB) instead of imgui_md's bundled Roboto
  subset, which lacks the arrow glyphs entirely — so U+2192 and kin render in
  markdown text and tables instead of tofu. Markdown body text changes
  typeface to DejaVu. If the packaged fonts are missing the display warns and
  falls back to the default font rather than failing.
- **Display clicks survive a Hub connection drop.** The display no longer
  severs its one client on a transient would-block send (a slow-but-alive peer
  defers; only a dead peer disconnects), interactions are held in a short
  bounded buffer across a dropout and delivered in order on reconnect, and
  luxd runs a keepalive that detects a dead display connection within seconds
  instead of waiting for the next scene push. Previously one full socket
  buffer during a busy frame silently killed row selection and every other
  interaction for minutes. The buffer bound is derived from the keepalive
  constants so a tuning change cannot silently break the coverage; an
  interaction that still ages out is compensated (a modal reopens, an
  optimistic row selection clears) so the two tiers never silently diverge.
- **The beads board's search, filters, and detail pane work again.** `lux show
  beads` (and the Hub-menu beads item) built the table chrome client-side and
  pushed it through the generic render route, whose wire decode cannot carry
  Hub-constructed handlers — so search, status/type filters, and the detail
  pane were dead while sort and selection worked. The CLI now sends the board
  as data over `PUT /scenes/{id}/table` and the Hub composes the chrome with
  live handlers. The detail pane also got a cleanup: a fields table (ID,
  status, priority, type, owner, dates), a rule, then the description as
  paragraphs — and the generic `show_table` detail card now renders one field
  per line instead of collapsing them inline. A board render rejected by the
  Hub now shows a visible error scene instead of silently doing nothing.
- **Multi-client event broadcast no longer stops at the first successful
  send** — every connected display client receives the event.
- **A `window` element rejects non-finite placement** (infinite or NaN
  position/size) at validation instead of passing it to the renderer.
- **Closing a frame in the window now removes its scenes from the Hub.**
  Previously the click closed the frame locally and the Hub kept the scene —
  the tiers silently diverged and empty "husk" frames accumulated across
  sessions.
- **The `screenshot` tool reports capture as unsupported** (with the DES-028
  reference) instead of leaking an internal display error, and its docstrings
  no longer promise a PNG path.

## [0.21.0] - 2026-07-22

### Added

- **Direct HTTP MCP connection to luxd, no mcp-proxy in the path.** With luxd on
  streamable HTTP, Claude Code can connect natively at
  `http://127.0.0.1:8430/mcp` through its HTTP MCP configuration. A copy-paste
  config is in `.claude-plugin/mcp-http.example.json`, and
  `scripts/direct_connection_probe.py` drives a real session end to end
  (initialize, list tools, call a tool) as runnable proof. See DES-055.

### Changed

- **luxd's MCP leg moved from WebSocket to streamable HTTP.** luxd now serves
  MCP over the mcp SDK's streamable-HTTP transport, mounted beside the REST
  routes on the same FastAPI app and loopback port at `/mcp`. Every MCP session
  capability is preserved — per-session identity (including the reserved-REST
  refusal, now a 403), the register/cleanup lifecycle (menu drop plus the
  disconnect cascade of scenes, subscriptions, writer, and inbox), pub-sub
  `recv` delivery, and the byte-identical tool surface (the characterization
  corpus stays green without regeneration). The loopback trust policy migrates
  onto the SDK transport's Host (421) and Origin (403) validation. luxd now
  refuses a non-loopback `--host` at startup with one clear line rather than
  binding a wider interface than its guards trust. See DES-055.

- **The plugin connects to luxd directly over HTTP.** `.claude-plugin/plugin.json`'s
  `mcpServers.lux` block is now `{"type": "http", "url": "http://127.0.0.1:8430/mcp"}`
  — the `mcp-proxy` stdio bridge and its `lux serve` fallback are gone. The
  installer pins `luxd` to `--port 8430` in the launchd plist, so the static URL
  is correct for installed systems; on a non-default port, read it from the port
  file (`~/.punt-labs/lux/hub.port`). This completes the WebSocket-to-HTTP swap
  on the install path: a plugin shipped before this could not reach the
  WebSocket-less luxd. See DES-055.

- **The command-line tool is the third thin client of the engine.**
  `lux show beads` and `lux ping` now reach luxd over its typed REST API through
  a small `LuxRestClient`, instead of opening the display's Unix socket. The CLI
  no longer constructs a `DisplayClient`, so the display socket has become
  Hub-internal plumbing with exactly one client — luxd. A guard test names the
  allowed set (the client module and luxd's connection registry) and fails on
  any new direct consumer. `lux show beads` builds the same beads scene as
  before and `PUT`s it to `/scenes/{id}`; `lux ping` calls `GET /display/ping`.
  When luxd is not running, both fail with one actionable line
  (`luxd is not running. Run 'lux hub-install' to register the service.`) and a
  non-zero exit, rather than a traceback. See DES-055.

### Removed

- **The deprecated WebSocket MCP transport.** luxd's `/mcp` WebSocket route, its
  `mcp.server.websocket.websocket_server` import, and the two `reportDeprecated`
  suppressions that import required are gone — no dual transport. With the WS
  server dependency removed, the `mcp<2` cap lifts to `<3` (the `>=1.28.1`
  security floor stays; FastMCP governs the effective upper bound).
- **`--socket` on `lux show beads` and `lux ping`.** The CLI addresses luxd by
  its port (read from the hub port file), not the display socket path, so the
  `--socket`/`-s` option on these two commands is gone; `lux ping` keeps
  `--timeout`. `punt_lux.DisplayClient` and the `LuxClient` alias are no longer
  exported from the package root — the display client is Hub-internal.
- **`mcp-proxy` leaves lux's path entirely.** With the plugin on direct HTTP,
  the `lux serve` (stdio MCP) and `lux setup-proxy` commands and the
  `punt_lux.remote` module (the `mcp-proxy` TOML config writer) are removed, and
  `install.sh` no longer installs or configures `mcp-proxy` — the installer's
  job is luxd, the marketplace, and the plugin. A Hub-bypassing in-process stdio
  server contradicts the single-engine model; luxd is the one front door.

### Fixed

- **A vanished MCP client no longer strands its session.** luxd hands the SDK
  session manager a `session_idle_timeout` (1800s), so a client that dies
  without a clean disconnect is reaped and its Hub-side state (scenes, menus,
  subscriptions, inbox) released, instead of living until restart.
- **Session teardown is isolated.** Each cleanup leg (menu drop, disconnect
  cascade) runs independently and logs any failure against the session key, so
  one failing leg cannot starve the other or surface as an unattributed SDK
  "session crashed".
- **The live session count reflects instances, not unique keys.** Two sessions
  admitted under the same key count as two, and the first to disconnect leaves
  the peer counted (previously a same-key disconnect could drop a still-live
  peer from the count).
- **Shutdown drains sessions before stopping the writer.** The caller lifespan
  (the display replicator) is the outer scope, so each session's cleanup cascade
  runs while the replicator carrying its display effects is still alive.

## [0.20.0] - 2026-07-22

### Added

- **Typed REST surface on luxd** — a second thin client of the operations
  facade, mounted beside the WebSocket MCP leg on luxd's one FastAPI app. Every
  routable capability gets a typed route (`PUT /scenes/{id}`,
  `PATCH /scenes/{id}`, `DELETE /scenes`, `GET /scenes`, `GET /scenes/{id}`,
  `GET /clients`, and the `/menus`, `/display`, `/display-mode`, `/events`, and
  `/errors` routes). Each route binds a request model, calls one operation, and
  maps the discriminated result to HTTP through one shared table —
  `invalid_request` → 422, `not_found` → 404, `rejected` → 409, `fault` → 502,
  `display_unavailable` → 503, `timeout` → 504 — so a route body is
  parse-call-format only and a new operation inherits the mapping. The request
  and response models are the operations layer's own; nothing is duplicated.
  `/health` becomes a typed route returning `HubHealth`, a plain liveness probe
  (process up + session count, not hub/replicator health). A route-parity guard
  test fails if a facade operation gains no route, so REST cannot silently fall
  behind the engine. Session-scoped pub-sub (publish/subscribe/receive) and the
  tree-composing conveniences stay MCP-only, where their callers are: a
  connection-less REST publish in one fixed scope can never deliver, so it is
  not exposed until the REST-session decision lands. See DES-055.
- **`fault` operation error / HTTP 502** — a new `OpError` code for an
  engine-side failure on a *valid* request, distinct from a caller error
  (`rejected`/`invalid_request`) and a down display (`display_unavailable`). Any
  malformed display reply the model cannot narrow — a screenshot with no path, a
  ping with no round-trip time, a frame ack for the wrong or a missing frame, or
  any theme/window/info/events/errors reply that fails validation — now reports
  `fault`, not `rejected`. A config-file read or write that raises `OSError`
  (the display-mode file is a directory, its parent is a file) is also a `fault`
  rather than an uncaught crash: the config file is a backing resource, caught at
  the `DisplayModeStore` boundary. `rejected` stays reserved for the engine
  refusing a caller's write. REST maps `fault` to 502.
- **Self-validating elements** — elements now check their own inputs. `show`
  decodes the element tree, then a hierarchy walk calls each element's
  `validate()` and collects *every* error across the tree (no fail-fast),
  recursing into every container (`group`, `window`, `modal`, `tab_bar`,
  `collapsing_header`, `tree`). An invalid tree is rejected before render and
  the full error set is returned to the agent so it can self-correct; a valid
  tree renders unchanged. Validation is component-appropriate and lives on the
  element: `TableElement.validate()` checks each row's cell count against the
  column count and that cells are renderable scalars — reporting, not crashing,
  when `columns`/`rows` arrive malformed; `TreeElement.validate()` checks its
  node structure instead of silently dropping malformed nodes. Contract:
  `SelfValidating` / `HasChildElements` protocols, a `ValidationError` value
  object, and a `ValidationReport` aggregate; the Element ABC supplies an
  empty-leaf default so every kind participates. A structural guard test fails
  if a new container kind is added without exposing its children, so nested
  elements can never silently skip validation. See DES-039.
- **Render engine — `Element.render()` is the paint path** — a fixed
  Template-Method skeleton (`_begin` / `_paint_self` / `_render_children` /
  `_end`) on the Element ABC, with per-kind ImGui adapters resolved through the
  factory, replaces the hardcoded leaf-vs-composite branch. Migrated kinds now
  *paint* through `render()` — not merely flip type/routing — so
  `render_path == "abc"` means the element renders via the new path. See
  DES-042.
- **`group` container on the ABC path (rows / columns)** — the first container.
  A `group` decodes to the ABC `GroupElement` only when its whole subtree is
  migrated-ABC (the all-ABC gate); otherwise the renamed `LegacyGroupElement`.
  A legacy container forces its nested groups legacy, so an ABC container is
  never nested in a legacy one — the `[unsupported element]` regression is
  structurally impossible (DES-041). Columns render via imgui stack layout.
- **`progress` display-only leaf on the ABC path** — the first display-only
  primitive; a single ABC `ProgressElement` with a `[0,1]`+NaN `validate()`
  (the fraction is validated pre-render instead of clamped by ImGui), enforced
  on both the `show` and the `update`/patch write paths.
- **`collapsing_header` interactive container on the ABC path** — the first
  interactive container: a `GroupElement`-shaped box composed with a single
  Hub-authoritative `open` flag (the checkbox interaction pattern). A user
  toggle fires `header_toggled`, which routes to the Hub (D21), the Hub mirrors
  the new `open` and re-pushes; an agent drives the same field by patching
  `open` and the ImGui adapter honours it every frame via `set_next_item_open`.
  A Hub-driven change never re-fires (echo-suppression), so no fire→Hub→re-push
  loop can run. The single `open` field replaces the legacy `default_open` on
  the ABC path. Decodes to the ABC `CollapsingHeaderElement` only when its whole
  subtree is migrated-ABC; otherwise the renamed `LegacyCollapsingHeaderElement`
  (a legacy container forces it legacy). `resolved_props()` reports the
  authoritative `open` view-state. The all-ABC gate is now the shared
  `ContainerAbcGate`, reused by `group` and `collapsing_header`. See DES-045.
- **`tab_bar` interactive tabbed container on the ABC path** — a container
  composed with a Hub-authoritative active-tab selection. Every tab carries a
  stable `tab_id` — the agent-supplied id when present, else a content slug of
  the tab's label (deduplicated with a numeric suffix only when a label repeats)
  assigned by `TabIdSynthesizer` — and the selection names that id, never a
  positional index (DES-045); reconciliation on a structural change is a
  membership check — an added tab leaves the selection unchanged, a removed
  active tab resets to the first live tab, a relabel is stable. The
  reconciliation invariant is enforced on every mutation, so an `active_tab`
  patch naming a stale tab resets rather than installing a dangling selection.
  A user tab click fires `tab_changed` → Hub → re-push; an agent drives the same
  field by patching `active_tab`, and the ImGui adapter honours it, distinguishing
  a Hub write from a user gesture via per-scene `WidgetState` so a Hub-driven
  change never re-fires (echo-suppression). On the first frame the declared
  `active_tab` is force-selected, so a non-first initial tab is never clobbered
  by ImGui's tab-0 default. The tab strip is painted through a small
  `TabContainerRenderer` sub-protocol and a `_render_children` override; every
  tab's children cross the wire (only the active tab is drawn). A present-but-not-
  a-list `tabs`/`children` is rejected rather than silently emptied. Decodes to
  the ABC `TabBarElement` only when the whole subtree is migrated-ABC, else the
  renamed `LegacyTabBarElement`; `resolved_props()` reports `active_tab` and the
  tabs. See DES-045.
- **`slider` interactive numeric input on the ABC path** — the second non-atomic
  mutable control (after `input_text`). A single ABC `SliderElement` (float
  `value`/`min`/`max`, a printf `format`, an `integer` variant flag) carrying a
  commit-on-idle drag reconciliation: while idle the thumb tracks the Hub value,
  while dragging the local buffer wins so a Hub re-push landing mid-drag cannot
  clobber the value under the thumb, and exactly one `ValueChanged` fires on
  release (never per drag frame). Through the echo-latency window the just-
  committed value is honoured optimistically, so a re-grab builds on it. The
  discipline is the *same* verified state machine `input_text` uses
  (`docs/commit_on_idle_reconciliation.tex`) — the model is type-agnostic, so the
  shared `ContinuousEditArbiter[T]` drives it for the float carrier via a
  `FloatValueAccessor` (the `ValueAccessor[T]` seam) unchanged; exact float `==`
  is the correct reconciliation predicate (values are
  copied not recomputed, JSON round-trips doubles exactly). `validate()` rejects
  an inverted range, an out-of-range value, a non-finite `value`/`min`/`max`
  (`NaN`/`±inf` — the soundness precondition for value-equality reconciliation),
  and a malformed `format`; because `min`/`max` are patchable the range invariant
  is re-checked at the element boundary (a combined patch is judged on its final
  state, so a value arriving before its widening `max` is accepted). Decodes to
  the ABC path when its subtree is all-ABC; `resolved_props()` reports
  `value`/`min`/`max`/`format`/`integer`/`tooltip`.
- **`color_picker` interactive color input on the ABC path** — the third
  non-atomic mutable control (after `input_text` and `slider`). A single ABC
  `ColorPickerElement` (hex-string `value`, orthogonal `alpha`/`picker` flags)
  carrying a commit-on-idle drag reconciliation over an **RGBA-tuple carrier**:
  while idle the picker tracks the Hub color, while dragging a sub-control the
  local buffer wins so a Hub re-push landing mid-drag cannot clobber the color
  under the cursor, and exactly one `ValueChanged` fires on release. The
  color_edit/color_picker sub-controls each fire an independent deactivate, so a
  gesture across the SV square and hue bar commits the whole color once per
  sub-control release — never a partial channel. The discipline is the *same*
  verified state machine `input_text`/`slider` use
  (`docs/commit_on_idle_reconciliation.tex`) — the model is type-agnostic, so the
  shared `ContinuousEditArbiter[T]` drives it for the RGBA-tuple carrier via a
  `ColorValueAccessor` (the `ValueAccessor[T]` seam) unchanged. All three
  non-atomic controls (`input_text`, `slider`, `color_picker`) now fold onto that
  one generic arbiter plus three trivial `@final` accessors, replacing the
  bespoke per-element arbiters. Tuple `==` is elementwise, so the optimistic-echo
  window closes
  atomically only when every channel echoes back; the renderer commits the
  *quantized* (8-bit round-tripped) tuple so the committed value bit-equals the
  echo (no full-precision→8-bit color pop). `validate()` rejects a malformed hex
  (the reconciliation-soundness precondition — a well-formed hex parses to finite
  channels, so no `NaN` is reachable and no `math.isfinite` loop is needed);
  length is not checked against `alpha` (a 6-digit value under RGBA pads to
  opaque, an 8-digit value under RGB drops its alpha). A new frozen `RgbaColor`
  value object owns the hex↔tuple↔hex conversion. Decodes to the ABC path when
  its subtree is all-ABC; `resolved_props()` reports
  `value`/`alpha`/`picker`/`tooltip`.
- **`input_number` interactive numeric input on the ABC path** — the fourth
  non-atomic mutable control (after `input_text`, `slider`, `color_picker`). A
  single ABC `InputNumberElement` (float `value`, a printf `format`, an `integer`
  variant flag, and genuinely-optional `min`/`max`/`step` where `None` means
  unbounded / no stepper) carrying a commit-on-idle typing reconciliation: while
  idle the field tracks the Hub value, while typing the local buffer wins so a Hub
  re-push landing mid-edit cannot clobber the value under the cursor, and exactly
  one `ValueChanged` fires on commit (blur / Enter / a stepper release) — never
  per keystroke. The discipline is the *same* verified state machine the other
  three controls use (`docs/commit_on_idle_reconciliation.tex`) — the model is
  type-agnostic, so the shared `ContinuousEditArbiter[T]` drives the float carrier
  via the existing `FloatValueAccessor` (the `ValueAccessor[T]` seam) **unchanged**;
  the `integer` variant is a coercion at the `input_int` widget seam (`int` payload,
  `float` carrier), `float(int)` round-tripping exactly. `validate()` rejects an
  inverted range, an out-of-range value, a non-finite `value`/`min`/`max`/`step`
  (`NaN`/`±inf` — the value-equality soundness precondition), a non-integral
  `value`/bound/step under the integer variant, a negative `step`, and a malformed
  `format`; because the bounds are patchable the invariant is re-checked at the
  element boundary (skipping any absent bound), so a combined patch is judged on
  its final state. The range/finiteness/format predicate is extracted into a
  composed `NumericInputChecks` value object so the element module stays within the
  size budget. Decodes to the ABC path when its subtree is all-ABC;
  `resolved_props()` reports `value`/`min`/`max`/`step`/`format`/`integer`/`tooltip`.
- **Number-input tooltips are now shown** — a `tooltip` on a numeric input was
  previously dropped on the wire (the legacy codec never emitted or read it); it
  is now carried and rendered, matching `input_text`/`slider`/`color_picker`/`checkbox`.
- **Color-picker tooltips are now shown** — a `tooltip` on a color picker was
  previously dropped on the wire (the legacy codec never emitted or read it); it
  is now carried and rendered, matching `input_text`/`slider`/`checkbox`.
- **Slider tooltips are now shown** — a `tooltip` on a slider was previously
  dropped on the wire (the legacy codec never emitted or read it); it is now
  carried and rendered, matching `input_text` and `checkbox`.
- **Hub-authoritative writes (`update` / `clear`)** — the MCP `update`
  (field-patch, remove) and `clear` tools now mutate the authoritative
  `HubDisplay` store and re-push the affected UI, instead of patching the Display
  directly, so the Hub wins every disagreement. One model-agnostic write contract
  at a single seam: an Element-ABC element is patched in place (`apply_patch`,
  preserving handlers/observers); a legacy element is realized by
  `dataclasses.replace()` (sharing untouched fields by reference) — no legacy
  class is modified, so the seam is *deleted*, not unwound, when a kind migrates.
  A batch is all-or-nothing; the authoritative mutation runs once (only the
  idempotent re-push is retryable); every write is ownership-checked and validated
  with the same walk `show` uses. `id` and `kind` are immutable; a structural
  field (`children`/`pages`/`tabs`, which carries child elements) or a legacy
  element nested below a legacy composite is rejected fail-loud and directed to
  `show` (the always-correct whole-tree resend) — no bridging. See DES-047.
- **Tree-level element-id uniqueness** — the Hub rejects a submitted tree that
  reuses a named element id (two elements sharing an id, or an id used as both a
  root and a nested child) before install, returning the same `DuplicateIdError`
  the Display already raises; anonymous (empty-id) elements such as separators
  may repeat. Closes a path where a duplicate id desynced the Hub's root tracking.

### Removed

- **The Display-side incremental patch path.** The `UpdateMessage` wire type and
  the `Patch` protocol export are dropped from the public API (`punt_lux.__all__`
  / `protocol`), and the `patch` element kind, `patch_applier`, and `widget_sync`
  are deleted. `update` / `clear` now route through the Hub-authoritative write
  path (DES-047) with a whole-UI re-push — the target's whole-UI-resend
  replication model — so the Display no longer applies field-level patches
  locally, and bad-patch crash-freedom moves Hub-side (reject-before-install).

### Fixed

- **`get_display_info` no longer rejects its own valid payload (DES-055, PR B).**
  The tool's MCP output schema is now derived from the `DisplayInfo` result model
  rather than hand-maintained, so a schema built from the model cannot reject a
  payload the model accepts — the drift that made the tool refuse a live display's
  metadata is gone.
- **Plot series without labels no longer flicker or fight for one legend slot.**
  Two series that share a label — including the label-less default "data" —
  used to collide on a single ImPlot item. Each series and each plot is now
  scoped on the ImGui id stack, so labels and titles render verbatim (a label
  ending in "#" is no longer truncated) while every item still gets a distinct
  id. A non-str wire label is rejected rather than rendered as garbage.
- **MCP tools no longer block on the display; the 38-minute hang class is closed
  by construction.** Every mutation tool (`show`, `show_table`, `show_dashboard`,
  `update`, `clear`) now writes only to the Hub's authoritative store and returns
  at once — `show*`/`update` return `"shown:<scene_id>"`, `clear` returns
  `"cleared"`. A single background `HubReplicator` is the sole writer to the
  display: it coalesces changes, sends them with a time-limited socket
  (`SO_SNDTIMEO`), and alone reaps and respawns a wedged display or reconnects a
  dead one. Because no send sits on the agent's path, a stuck display can never
  again freeze an agent (previously a `clear` to a wedged display blocked ~38
  minutes). `recv` loses its `timeout` and drains the inbox without blocking;
  the `set_*` tools do a time-limited round-trip and return `"timeout"` rather
  than hanging or killing the display; the `lux show beads` CLI checks
  `DisplayPaths().is_running()` before it sends. The concurrency discipline is
  ProB-verified (`docs/hub_replicator.tex`).
- **lux MCP tool calls now fail fast on an unresponsive display** — the
  `mcpServers.lux` entry in `plugin.json` gains a per-server `timeout` of 5s.
  Without it, calls inherited the ~30-minute default MCP idle timeout, so a
  single hung call (e.g. `clear` against a stalled Display or `mcp-proxy`→`luxd`
  WebSocket) blocked the agent for tens of minutes. lux renders are tens of
  milliseconds; anything past ~5s means the surface is broken, so the call
  aborts there rather than waiting on a dead display.

- **Color-picker channel bars now scale with their value in both modes** — every
  RGB(A) channel fill is painted proportional to its 0..255 value (0%..100%)
  instead of ImGui's fixed 3px color marker, which drew an identical sliver for
  `R=216` and `R=37`. Both the inline `color_edit` variant and the full `picker`
  variant route their channels through a shared `ColorChannelStrip` that
  replicates ImGui's grouped layout while painting its own scaled fill; the full
  picker keeps the SV square, hue bar, and hex readout via a `FullColorPicker`
  widget (with a fixed 240px item width constraining the previously oversized
  square). Every sub-control stays inside one `begin_group`/`end_group`, so the
  single `is_item_active` / `is_item_deactivated_after_edit` read still aggregates
  over the whole control and the `ContinuousEditArbiter` commit-on-release seam is
  untouched — exactly one `ValueChanged` fires per gesture. The full picker's
  right-click context menu is disabled.
- **Interaction re-push no longer duplicates a container's children** — the Hub's
  `scene_roots` returned every indexed element (roots *plus* every descendant), so
  a re-push after an interaction hoisted each container child to a top-level root
  and rendered it twice. Roots are now tracked separately from children, so a
  re-push carries exactly the original root set.
- **Transient display state survives a narrow re-push** — a whole-root re-push
  from an `update` no longer clears a surviving element's display-local widget
  state (table selection, scroll, in-progress text). Only a removed element's
  keys are discarded — including a removed dialog's open/dismiss latches, so a
  re-added same-id dialog reopens instead of reading a stale "dismissed" latch.
- **No stacked display windows from a direct `lux display` or a concurrent
  spawn** — the display server now self-arbitrates at bind. `SocketServer.setup()`
  probes for a live display and exits cleanly if one is already serving,
  serializes its cleanup→bind→listen critical section under a dedicated bind-lock
  (distinct from the spawn lock, with a fixed spawn→bind acquisition order so the
  two can't deadlock), and treats a lost `bind()` race (`EEXIST`/`EADDRINUSE`) as
  "another instance won → exit 0" — the losing process exits before opening a
  window. The `listen()` backlog was raised (5→128) so a briefly-stalled display
  (not draining accepts) isn't misread as dead by a probe getting `ECONNREFUSED`
  on a full queue. (lux-h29e)
- **No agent patch can crash the display** — a bad `update()` patch (out-of-range
  / NaN / wrong-type value, an unknown field, a remove of a missing id) is now
  rejected **Hub-side, before install** (validate-before-install on the
  authoritative store; DES-047), so it never reaches the Display at all. This
  supersedes the earlier display-side per-patch catch (DES-043): the incremental
  patch-application path it guarded (`patch_applier`, and its ProB model) is
  removed in favour of the Hub-authoritative write path plus whole-UI re-push
  (see Removed).

### Changed

- **Operations layer — the single home of front-of-house logic (DES-055, PR A).**
  `render`, `update`, `clear`, the four pub-sub operations (`subscribe`,
  `unsubscribe`, `publish`, `receive`), and the two display-mode operations moved
  out of the MCP tool bodies into a new `operations/` package of typed concern
  classes. Each operation takes a Pydantic request and returns a discriminated
  result — its own success type or a shared `OpError` — instead of a magic
  string. The `show`, `show_table`, `show_dashboard`, `update`, `clear`,
  `display_mode`, `set_display_mode`, `subscribe`, `unsubscribe`, `publish`, and
  `recv` MCP tools became thin adapters that parse arguments, call one operation,
  and format the result. This is an internal restructure: the tools' string
  contract is unchanged and pinned byte-identical by the characterization corpus,
  so agents see no behavior difference.
- **Query, menu, and display-control surface on the one code path (DES-055, PR
  B).** The read and control tools moved into the operations layer, removing the
  tool→display reach-around. `inspect_scene`, `list_scenes`, and `list_clients`
  now read Hub-authoritative state (`HubDisplay` and the Hub session registry)
  instead of asking the display replica; menus become Hub-owned — `set_menu` and
  `register_tool` write a Hub menu registry and the background replicator pushes
  the bar to the display (the sole writer, no reach-around), and `list_menus` is
  a Hub read; the remaining display facts (`list_recent_events`, `list_errors`,
  `get_display_info`, `get_theme`, `set_theme`, `get_window_settings`,
  `set_window_settings`, `set_frame_state`, `screenshot`, `ping`) reach the
  display through one bounded Hub connection that returns an `OpError` instead of
  hanging or raising. The structured-output tools (`get_display_info`,
  `get_theme`, `get_window_settings`, `list_scenes`, `inspect_scene`,
  `list_clients`, `list_menus`, `list_recent_events`, `list_errors`) now return
  typed result models with the MCP output schema derived from the model; the
  string-return tools keep their exact status lines, pinned byte-identical by the
  characterization corpus. `list_clients` now answers with the Hub sessions and
  their scopes — the meaningful client list now that the display has one socket
  client (luxd).
- **Hub-side session logic relocated out of `tools/`.** The connection-scoped
  element decode (`hub_factory`) and the per-session inbox queues (`inbox`) moved
  into `hub`, where the rest of the Hub session machinery lives.
- **`ValueChanged.value` widened to `bool | int | float | str`** (from
  `bool | str`) so a slider commit can carry its `float` (or `int` for the
  integer variant) alongside a checkbox `bool` and an input_text `str`. The
  Hub-side interaction-dispatch guard admits the same scalar set; the firing
  element re-validates the value's shape for its kind. `RemoteDispatchGroup`'s
  wire stamping already carried an opaque `value`, so no transport code changed.
- **CI runs the integration tier as a standing gate** — `.github/workflows/test.yml`
  now has an `integration` job running `make test-integration` (`pytest -m
  integration`, including the `tests/e2e/` business-event-loop harness, DES-044)
  on every PR and push to main, on the same `ubuntu-latest` runner the `test` job
  uses. It is wired as a **blocking** CI job (no `continue-on-error`), so a
  failure fails the check run; to enforce it as a required merge gate,
  `integration` must be added to main's branch-protection required status
  checks. Together these mean the e2e harness — the standing gate
  against the illusion of progress — can no longer rot into a
  manually-run-only suite. A
  separate `slow` job runs `make test-slow` (the `@pytest.mark.slow` timing class)
  with `continue-on-error: true`, so the frame-budget and probe-responsiveness
  smokes run for visibility/anti-rot but a rare timing hiccup on a loaded runner
  **never blocks a merge** — preserving the lux-gqai quarantine of wall-clock
  assertions out of the gating path. The `pyproject.toml` `addopts` default filter
  is unchanged; each job overrides the marker via its Make target.
- **Timing-sensitive tests isolated behind `make test-slow`** — the frame-budget
  smoke now carries `@pytest.mark.slow`, so the default serial gate (`make test`,
  `make check`) no longer runs it; `make test-slow` runs it alone. Its budget is
  loosened to 20 ms — ~70x above the ~0.28 ms measured cost — because an absolute
  wall-clock bound on a pure-CPU loop tracks machine load, not code. That
  headroom catches only a catastrophic blow-up (an infinite loop, accidental
  per-element I/O, O(n^2) work over the 600 render calls); it is deliberately not
  a 10x regression guard, since a 10x slowdown to 2.8 ms/frame still passes. The
  socket-probe test now asserts the probe returns `ACCEPTING` in the default gate
  (behavior, not wall-clock), with the timing guard preserved as a separate
  `@pytest.mark.slow` test that bounds `_probe` at 0.5 s — between the ~0.2 s
  handshake window and the ~1.0 s connect timeout — so a regression that blocks
  the whole connect timeout on a silent-but-live owner is still caught, just out
  of the serial gate. The `test_query` harness now joins its server thread before
  closing the socket and releases the timeout hold via an event — eliminating the
  recurring `Bad file descriptor` teardown warning and the fixed 3 s sleep. See
  `tests/CLAUDE.md`.
- **Beads board selects by stored status, not dependency-readiness** — the
  board's default query is now `bd list --json --status open,in_progress`
  instead of `bd ready --json`. Selecting by stored status shows every `open`
  issue plus whatever is `in_progress`, replacing `bd ready`'s
  dependency-readiness filter. Claimed beads no longer vanish the moment their
  status flips to `in_progress`, and open-but-dependency-blocked issues that
  `bd ready` hid are now visible too. The `--all` view is unchanged.
- **Element-ABC renderer-factory DI made real and honest** — the Display now
  rebinds its real `ImGuiRendererFactory` onto every received ABC element (a new
  `Element.bind_renderer_factory`), so `Element.render()`'s dependency is
  production-wired rather than the fail-loud sentinel it silently carried. The
  renderer-factory docstrings were corrected to describe what the code actually
  does (they had claimed a decode-time factory threading that never happened),
  and the interactive remote-dispatch wrap was made Open-Closed via a per-element
  `RemoteDispatchSpec` hook (removing an `isinstance` switch and a domain→protocol
  layering inversion). Internal only — wire output byte-identical. Prerequisite
  for the render-path unification.
- **Table and layout element codecs moved onto their dataclasses** — the
  module-level `_<kind>_to_dict`/`_from_dict` functions became `to_dict`/
  `from_dict` methods (PY-OO-5), and the container-recursion dispatcher was
  extracted to `container_dispatch.py`. Wire output is byte-identical (132
  characterization snapshots unchanged).
- **`hub_*` path helpers promoted to a `HubPaths` class** (`kernel/hub_paths.py`),
  mirroring `DisplayPaths` — extracted from `paths.py`, no behavior change.
  (lux-bsrs)
- **Display lifecycle formally specified and model-checked** — `docs/display_lifecycle.tex`
  is a Z specification of the spawn/reap/bind concurrency, `fuzz`-clean and
  ProB-verified for singleton-serving, never-unlink-live, no-two-winners,
  lost-racer-clean-exit, and deadlock-freedom. A regression artifact for future
  lifecycle changes.

### Security

- **Upgraded the `mcp` SDK dependency (previously transitive, now pinned
  directly as `mcp>=1.28.1,<2`)**, closing three HIGH advisories: WebSocket
  Host/Origin validation, HTTP session principal verification, and cross-client
  task access. The version is capped below 2.0 because that release removes the
  WebSocket server transport that luxd uses for the luxd-to-mcp-proxy leg.
- **Bumped the `Pillow` floor in the `[display]` extra from `>=11.0.0` to
  `>=12.3.0`** (`uv.lock` currently resolves to 12.3.0; the requirement stays
  a floor, not a pin), closing 13 Dependabot advisories — 10 HIGH
  and 3 medium. These cover heap out-of-bounds writes in `ImageCmsTransform`,
  `Image.paste`, and `RankFilter`; decompression-bomb bypasses in the BDF, PCF,
  FontFile, and GdImageFile font-loading paths; a PdfParser bomb DoS; a
  JPEG2000 scratch-buffer DoS; an mmap out-of-bounds read in the McIdas reader;
  a TGA RLE heap serialization flaw; WindowsViewer command injection; and an EPS
  infinite loop. 12.3.0 is the first release that patches every one.

## [0.19.1] - 2026-07-04

### Changed

- **Starlette upgraded to 1.x** — `luxd` now requires `starlette>=1.3.1,<2`
  (was `>=0.46.0`), a major-version upgrade. The hub's WebSocket/HTTP app and
  the MCP transport run on Starlette 1.x; the MCP stack (mcp/fastmcp) imposes
  no upper bound, so it resolves cleanly. Verified: 1347 tests pass and luxd
  serves the MCP round-trip on 127.0.0.1:8430 under 1.3.1. Fresh `lux install`
  now resolves the patched 1.x rather than 0.x.
- **rich upgraded 13 → 15** (`rich>=15,<16`) — lux has no direct rich usage
  (only via typer's CLI output); `make check` and the CLI verified on 15.0.0.
- **imgui-bundle upgraded 1.92.600 → 1.92.801** — the display renderer.
  Verified live: the display spawns and renders (OpenGL3, ~47 fps, zero
  errors). This build ships `imspinner` and `imgui_md`, so the two
  previously-skipped renderer import tests now run and pass (1347 → 1349).

### Fixed

- **Display windows no longer accumulate; `make restart` reaps reliably** — the
  display singleton guard now reads liveness from the Unix socket (a tri-state
  connect/handshake probe) instead of a PID file, and resolves the running
  display's owner via the OS peer credential (macOS `LOCAL_PEERPID` / Linux
  `SO_PEERCRED`) so it is reaped regardless of how it was started. A stale or
  missing PID file can no longer orphan a live display or spawn a duplicate
  window. Spawn, reap, and cleanup are serialized under a single per-socket
  lock, and `make restart` now ensures exactly one live display (and fails
  loudly if one cannot start, instead of silently backgrounding a dead process).
  (lux-w8t5)

### Security

- **Cleared 17 Dependabot advisories.** Required `starlette>=1.3.1` (5 alerts:
  SSRF/NTLM via UNC paths, form-limit bypass, arbitrary HTTP-method dispatch,
  path concatenation, Host-header poisoning) and bumped the vulnerable
  transitive deps `pyjwt`→2.13.0, `python-multipart`→0.0.32, `cryptography`→49,
  `pydantic-settings`→2.14.2, `idna`→3.18 (12 alerts). Real exposure was low —
  luxd is localhost-only with CSWSH — but the dependency tree is now clean.
- **Least-privilege CI permissions** — the `test`, `lint`, and `docs` workflows
  now declare `permissions: contents: read` instead of inheriting the broad
  default `GITHUB_TOKEN` (clears 3 code-scanning alerts).

## [0.19.0] - 2026-07-03

This release is mid-migration, not a finished state. The Hub/Display io-model
and the OO decomposition are both **in progress**: only Text, Checkbox, and
Dialog elements are on the new Element ABC path, and `display/server.py` and
`display/element_renderer.py` remain over the module-size target. Entries below
describe what shipped, framed as increments.

### Changed

- **BREAKING — `set_display_mode` and `display_mode` MCP tools now require a
  `repo` argument** (absolute path of the caller's project). Config is
  read/written at `<repo>/.punt-labs/lux.md`. Previously the path resolved
  against the server process's cwd, which under launchd (cwd `/`) wrote to a
  read-only `/.punt-labs` and raised `[Errno 30]`. Callers must now pass their
  workspace path explicitly. (lux-r929)
- **Internal decomposition (ongoing, not complete)** — the original
  `display.py` (4,208 lines) was split into `display/`, `scene/`, `tools/`, and
  `wire/model/` packages; `protocol.py`, `messages.py`, and `elements.py` became
  sub-packages; `MessageRegistry` and `ElementCodec` registries replaced
  if/elif dispatch. `display/server.py` (~1,400 lines) and
  `display/element_renderer.py` (~1,100 lines) are still above the 300-line
  target — further extraction remains.
- **Protocol dataclasses are `frozen=True, slots=True`**; draw-command `*Cmd`
  classes renamed to nouns (they are records, not commands).
- **Architecture spec refreshed** — `docs/architecture/system.tex` brought
  current: 24 element kinds, 24 MCP tools, frame architecture, introspection
  protocol. README MCP tool table expanded from 11 to the full 24-tool surface;
  `display_mode` documented as read-only alongside `set_display_mode`.

### Added

- **Initial Hub/Display io-model architecture** — Element ABC with two-tier
  handler dispatch, `HubDisplay` authoritative state, and a Hub-scoped Agent
  Subscribe publish/subscribe channel separate from the UI observer mechanism.
  Text, Checkbox, and Dialog elements are migrated to the ABC; remaining element
  kinds still use the legacy path. (lux-wb55, and the PR 0–4 migration chain)
- **Interactive checkbox** — fires a `ValueChanged` event through remote
  dispatch, routing the interaction back to the owning Hub. New `ValueChanged`
  event type; `RemoteDispatchGroup` widened from `ButtonClicked` to any `Event`.
- **Dialog modal clicks** — dialog buttons dispatch through the D21
  `remote_dispatch` path to the Hub's authoritative copy.
- **Typed draw-command decoder** — removes silent `.get()` defaults from the
  draw-command wire path. (lux-4n1b)
- **Concept papers from PR #109** — self-extending display vision
  (`concept-self-extending-display.md`), extension architecture
  (`concept-extension-architecture.tex`), and Working Backwards PR/FAQ
  (`concept-prfaq.tex`). Concept-stage exploration, not versioned roadmap.
- **Sub-agent write permissions** — `.claude/settings.json` allows Edit/Write
  for `src/`, `tests/`, `docs/`, `tools/`, `.tmp/` so background sub-agents can
  modify code without interactive approval.

### Fixed

- **luxd reads no display config at startup** — removed the MCP session
  lifespan's display-config gate and its eager-connect retry machinery. Under
  launchd the daemon runs with cwd `/`, so the gate's no-argument
  `ConfigManager()` resolved to a nonexistent `/.punt-labs/lux.md`: the read
  never matched the caller's project and the eager connect never fired. The
  gate was also redundant — `set_display_mode(y)` eager-connects on explicit
  enable and every tool call connects lazily. This eliminates both the
  read-only `/.punt-labs` failure class and the silently-disabled eager
  connect; luxd now holds no display-config state.
- **D21 remote dispatch: grouped handler wrapping** — `RemoteDispatchGroup`
  replaces per-handler wrapping so one button click yields one
  `RemoteEventHandlerInvocation` instead of N. Hub replays the full handler
  chain once on its authoritative copy.
- **D21 remote dispatch: owner resolution** — `_hub_interaction_dispatch` now
  resolves the real element owner from `HubDisplay.owner_of()` instead of
  hardcoded `"display-fallback"` sentinel.
- **D21 remote dispatch: race condition guard** — `owner_of` call moved inside
  the existing try/except block so a concurrent `drop_connection` cannot crash
  the dispatch handler.
- **D21 remote dispatch: PY-TS-10 compliance** — replaced `getattr` duck-typing
  in `_logical_handler_count` and `_is_remote_dispatch_group` with `isinstance`
  checks against `RemoteDispatchGroup`.
- **Display-tier publish safety** — `RaisingPublishSink` replaces
  `NoOpAgentSideSink` on the Display so misrouted publishes fail loud instead
  of silently dropping.
- **Hub scene replacement** — `HubDisplay.replace_scene` consolidates the
  remove-old + install-new loop from `tools.py` into the domain layer where
  ownership, root observers, and child indexes are rebuilt through `apply()`.
- **Coherent log-level control** — `LUX_LOG_LEVEL` now configures both the
  luxd hub and the display process; an invalid value warns instead of silently
  falling back.
- **launchd-aware `make restart`** — restarts both luxd (via launchd) and the
  separate display process, so code changes are actually picked up.
- **Beads auto-render hook** — uses `bd ready`, surfaces `bd` failures instead
  of swallowing them, and applies a 60s timeout.
- **Display restart on upgrade** — `lux install`/upgrade restarts the display
  so it does not keep running stale code.

### Removed

- **Dock-hiding behavior on macOS (macOS only)** — removed the
  `NSApplicationActivationPolicyAccessory` call in
  `DisplayServer._on_post_init`. The `lux-display` process now appears as a
  normal Dock app per GLFW's default activation policy, restoring standard
  macOS app presence and making operational debugging easier. Pairs with the
  v0.7.0 "Dock hiding" Added entry. No effect on Linux.

## [0.18.0] - 2026-05-12

### Changed

- **Canonical file and class renames** — `server.py` → `tools.py`,
  `client.py` → `display_client.py`, `LuxClient` → `DisplayClient`.
  Aligns module names with the distributed architecture proposal where
  `tools.py` holds MCP tool definitions and `display_client.py` is the
  client library for connecting to `lux-display`. `LuxClient` is
  available as a backward-compatible alias.

### Added

- **`luxd` session hub daemon** — WebSocket server (Starlette + uvicorn) that
  multiplexes MCP sessions onto a single display connection. Phase 1 of the
  distributed architecture: `/mcp` endpoint for mcp-proxy, `/health` for
  monitoring, CSWSH protection, session tracking. Managed by launchd (macOS)
  or systemd (Linux) with `KeepAlive=true`.

- **Hub CLI commands** — `lux hub-install`, `lux hub-uninstall`,
  `lux ensure-hub` (with `--restart`), `lux hub-status`, `lux setup-proxy`.

- **Session multiplexing in MCP tools** — `_session_key` ContextVar for
  per-session state isolation. Per-session menu registration tracking with
  cleanup on WebSocket disconnect. `run_mcp_session()` entry point for hub.

- **mcp-proxy config management** — `remote.py` reads/writes
  `~/.punt-labs/mcp-proxy/lux.toml` with atomic writes and 0600 permissions.

- **Generic query infrastructure** — `QueryRequest`/`QueryResponse` protocol
  types with generic dispatcher in the display server. Adding a new
  introspection operation now requires only a handler function and an MCP
  tool — no protocol changes. Existing `inspect_scene`, `list_scenes`,
  `screenshot` registered as query handlers alongside their dedicated paths.

- **mcp-proxy plugin fallback** — `plugin.json` tries mcp-proxy → luxd when
  `lux.toml` is configured, falls back to direct `lux serve`. `install.sh`
  adds mcp-proxy install, luxd service registration, and proxy config steps.

- **`inspect_scene` MCP tool** — query the display server for a scene's element
  tree as JSON. Enables agent self-debugging: see exactly what elements are
  rendered for a given scene_id without human intervention. Inspired by
  Postern's dashboard introspection pattern.

## [0.17.1] - 2026-05-11

## [0.17.0] - 2026-05-11

### Added

- **`make install` target** — builds wheel and installs locally with `[display]`
  extras, preventing the silent loss of display dependencies that occurs when
  running `uv tool install` on a bare wheel without extras.

- **`show_table` `frame_id`/`frame_title` parameters** — convenience wrapper
  now forwards frame parameters to `show()`, enabling tab-isolated tables
  (e.g., per-project beads boards) without falling back to raw `show()` calls.

### Changed

- **Beads browser fetches live data from DoltDB** — `load_beads()` now calls
  `bd list --json` via subprocess instead of reading the stale `.beads/issues.jsonl`
  file. The `/lux:beads` skill uses the Bash tool with `bd list --json` instead
  of the Read tool with JSONL files.

### Removed

- **Clock and Calculator applets** — removed along with the `render_function`
  element kind and consent dialog. Code-on-demand was a proof of concept; the
  core product is ImGui via JSON, not agent-submitted Python.
- **`show_diagram` MCP tool** — removed the 450-line auto-layout engine. ImGui
  has no native diagram support; this fought the framework. The `draw` element
  remains for custom 2D rendering.
- **`consent.py` and AST safety scanner** — only used by `render_function`.

### Fixed

- **Applications menu appears at display startup** — Beads Browser is registered
  by the display server at init,
  not by the MCP client on first tool call. The menu is visible immediately.

- **`/lux:beads` skill frame isolation** — skill now passes `frame_id` and
  `frame_title` to `show_table` so the beads board renders in its own frame
  instead of replacing the main scene.

## [0.16.1] - 2026-04-09

## [0.16.0] - 2026-04-09

### Added

- **Programmer Calculator applet** — multi-base integer calculator with bit grid,
  bitwise operations (AND/OR/XOR/NOT/shift), and computation history. Available
  via Applications > Calculator.
- **Analog Clock applet** — smooth-sweeping analog clock face with hour, minute,
  and second hands rendered via ImGui draw list. Transparent, borderless floating
  window. Available via Applications > Clock.
- **Frame flags `no_title_bar`, `no_background`, `no_scrollbar`** — new ImGui
  window flags for `frame_flags` on `show()`. Enable borderless/transparent frames.
- **`TextElement.color` field** — hex color string (e.g. `"#FF3333"`) for text
  elements, applied across all text styles.
- **TreeElement `flat` flag** — `flat=True` renders tree nodes without child
  indentation. Branch nodes use `NoTreePushOnOpen` for arrow+label toggle,
  leaf children render as flush-left selectable items. Useful for inline
  disclosure patterns where hierarchical indentation wastes horizontal space.
- **`InputNumberElement`** — numeric input field with optional step buttons,
  min/max clamping, and integer mode. Wraps `imgui.input_int`/`input_float`.
- **`ModalElement`** — modal popup dialog that blocks background interaction.
  Container element with children; emits `"closed"` event on user dismissal.
- **`ButtonElement` arrow/small variants** — `arrow` field renders directional
  arrow buttons (left/right/up/down); `small` field renders compact buttons.
- **`ColorPickerElement` alpha/picker modes** — `alpha=True` enables RGBA
  editing via `ColorEdit4`; `picker=True` renders full color picker widget.
- **Beads board sortable columns** — table now includes `sortable` flag.
- **`make depot` target** — builds the wheel and copies it to the local depot
  (`../.depot`) for cross-project dev iteration. Sibling projects that list
  the depot in `uv.toml` pick up the local wheel instead of the stale PyPI
  version.

### Fixed

- **PostToolUse hook stdin on Linux** — `signal-beads.sh` used `< /dev/stdin`
  which fails on Linux where `/bin/sh` is dash. The redirect opens
  `/proc/self/fd/0` as a separate file descriptor, losing pipe data. Removed
  the explicit redirect; stdin inherits naturally per hook standards § 3.
- **Debug scene dump flushing** — `Dump Scene JSON` menu item used `print()`
  without `flush=True`. With stdout redirected to a file (via `ensure_display`
  Popen), full buffering prevented the dump from reaching disk until process
  exit. Added `flush=True`.
- **Orphan scenes on disconnect** — scenes from a disconnecting client now
  persist instead of being dismissed. If another client shares the frame,
  ownership transfers; otherwise scenes are marked as orphans and the frame
  stays open until the user closes it or a new client adopts it. Fixes
  fire-and-forget CLI usage (`lux show beads`) where the beads frame would
  flash and disappear.
- **Eager connect retry with backoff** — MCP server lifespan retries the
  initial display connection up to 3 times (2s, 5s, 10s) instead of giving
  up silently on the first failure.
- **Development Status classifier** — reverted to `3 - Alpha` in `pyproject.toml`
  to match the project's actual stage.
- **TextElement tooltip hover** — tooltips on unstyled text elements now use
  `selectable()` for reliable hover detection. Styled text (heading, caption, code)
  uses the standard generic tooltip handler.

### Security

- **`cryptography` → 46.0.6, `pygments` → 2.20.0** — CVE-2026-34073,
  CVE-2026-4539.
- **`fastmcp` → 3.2.0** — CVE-2026-32871, CVE-2026-27124.
- **`PyJWT` ≥ 2.12.0** — high-severity vulnerability where the library
  accepted unknown `crit` header extensions.

## [0.15.1] - 2026-03-16

### Changed

- **Shared frame ownership** — frames now accept scenes from multiple clients.
  `owner_fd` replaced with `owner_fds: set[int]`. When a client disconnects,
  only its scenes are removed from the frame; other clients' scenes persist.
  Frames close when no scenes remain, regardless of connected owners.

## [0.15.0] - 2026-03-15

### Added

- **Frame stack layout** — new `frame_layout="stack"` option for multi-scene
  frames. Scenes render as vertically stacked collapsing headers (all visible,
  individually collapsible) instead of the default tab bar. Set via
  `frame_layout` parameter on `show()` / MCP `show` tool.

### Fixed

- **Updates no longer steal window focus** — `UpdateMessage` previously called
  `_focus_owning_frame`, raising the target frame to the front on every patch.
  With multiple frames receiving concurrent updates, this caused z-order
  fighting. Only `show` (scene creation) now raises frames.

## [0.14.2] - 2026-03-14

### Fixed

- **Markdown font size matches ImGui default** — `MarkdownElement` body text
  was noticeably larger because imgui_md loads its own Roboto fonts at 16px
  while Lux uses system fonts. Set `regular_size=13.0` via
  `with_markdown_options` (not `with_markdown=True`, which triggers a
  static guard that silently drops custom options). See DES-026.
- **Markdown text wrapping** — long lines now wrap at the parent container
  boundary via `push_text_wrap_pos(0.0)` instead of overflowing to the
  window edge.

### Changed

- **Base font size** — primary font increased from 15px to 16px for better
  readability at default scale.

## [0.14.1] - 2026-03-14

### Fixed

- **Eager connect now auto-spawns display server** — the `is_display_running()`
  guard prevented the MCP server from starting the display on session start,
  defeating the purpose of eager connect. Removed the guard and moved
  `_get_client()` to a background thread via `asyncio.to_thread()` so
  auto-spawn doesn't block the async event loop.
- **Thread safety for `_get_client()`** — added `threading.RLock` to prevent
  race conditions between the lifespan thread and MCP tool threads that
  could create duplicate `LuxClient` instances with leaked sockets.
- **Eager connect error visibility** — failures now log at `warning` level
  instead of `debug`, so users who set `display=y` can see why the display
  didn't start. Separated config-read errors from connect errors with
  distinct log messages.

## [0.14.0] - 2026-03-14

### Added

- **`lux ping` CLI command** — round-trip ping to the display server with
  configurable timeout (default 2s). Exits 0 on pong, 1 on timeout or no
  server. Does not auto-spawn the display server.
- **Eager connect on display=y** — the MCP server connects to the display
  server and registers applications immediately on startup when display
  mode is enabled, and again when `display_mode` is set to `y`. No more
  waiting for the first tool call.

### Fixed

- **Dock bar pill clicks broken by dock space** — `dock_space_over_viewport`
  covers the entire viewport, making the `is_window_hovered(any_window)`
  guard always true and blocking all pill clicks. Replaced with explicit
  per-frame hover tracking so pills only reject clicks when a visible
  frame window overlaps the dock bar.

## [0.13.0] - 2026-03-13

### Added

- **Beads Browser application** — the Applications menu now shows "Beads
  Browser" instead of "Hello World". Clicking it opens the beads issue
  board in a frame, same as the `/lux:beads` skill. The hook-based
  auto-refresh after `bd` commands continues to work alongside the menu
  entry.

### Changed

- **Extractable beads module** — `load_beads` and `build_beads_payload`
  moved from `show.py` to `apps/beads.py`, a self-contained module with
  no Lux display internals. Designed for future extraction into the beads
  repo as an optional dependency.

### Removed

- **Hello World demo app** — replaced by the Beads Browser application.

## [0.12.0] - 2026-03-13

### Added

- **Paged group Prev/Next buttons** — paged groups now render built-in
  `<< Prev` and `Next >>` buttons flanking the combo, wired directly to
  widget_state with no round-trip required.
- **ImGui docking** — frames can be drag-merged into tabbed dock nodes
  via `dock_space_over_viewport` and `DockingEnable` config flag.

### Fixed

- **imgui_bundle 1.92.600 compatibility** — replaced removed
  `style.colors[col.value]` API with `style.color_(col)`, fixing a
  crash in dock bar rendering.
- **imgui_bundle 1.92.600 docking regression** — docking was silently
  disabled in the new version; now explicitly enabled via config flag
  and viewport dock space.
- **Dock bar pill clicks** — replaced unreliable `invisible_button`
  inside an unfocused overlay window with raw mouse hit-testing, fixing
  click-to-restore on minimized frame pills.
- **Collapse vs dock conflict** — collapse-to-minimize no longer fires
  during ImGui docking transitions (`is_window_docked` guard).

### Changed

- **imgui-bundle pinned** — locked to `==1.92.600` to prevent future
  API breakage.

## [0.11.0] - 2026-03-13

### Added

- **Push-based event handling** — `LuxClient` gains a background listener
  thread with callback registry for autonomous UI event dispatch.
  `on_event(element_id, action, callback)` registers handlers keyed by
  `(element_id, action)` tuples (following standard UI framework
  conventions). Fire-and-forget methods (`show_async`, `update_async`,
  `clear_async`) are safe to call from callbacks. The listener
  auto-restarts on reconnect when callbacks are registered. Existing
  pull-based `recv()` continues to work — unmatched events and acks
  route to their respective queues.
- **Frame minimize/restore** — the collapse triangle (▼) in frame title
  bars now minimizes to a bottom dock bar instead of collapsing in-place.
  Clickable pills in the dock bar restore frames, matching Pharo
  Smalltalk's taskbar pattern.
- **Dock bar** — a persistent bar at the bottom of the display shows all
  minimized frames as pills. Click to restore and focus. The bar only
  appears when frames are minimized.
- **Expand All / Collapse All** — Windows menu shows "Expand All" when
  frames are minimized and "Collapse All" when visible, for bulk
  minimize/restore.
- **Detached World menu** — World menu is now a floating panel triggered
  by clicking the background, matching Pharo Smalltalk's World menu
  pattern. Mirrors the full menu bar (Lux, Debug, Windows, Help) plus
  agent-registered items. Appears at click coordinates, supports
  pin/unpin, and auto-closes on item click when unpinned.
- **Debug menu** — new menu with "Dump Scene JSON" for inspecting
  current display state (frames, scenes, clients).
- **Help menu** — displays current Lux version.
- **Paged group layout** — `GroupElement` gains `layout="paged"` with
  `pages` and `page_source` fields. A combo's selected index controls
  which page of children is visible, all client-side with no MCP
  round-trips.
- **Windows menu: Collapse All, Expand All, Fit All** — Collapse
  minimizes all frames to dock, Expand restores them, Fit All tiles
  frames in a non-overlapping grid layout. Items are grayed out when
  not applicable.

### Changed

- **Menu bar reorganization** — menu bar is now Lux | Applications | Debug |
  Windows | Help. Theme, Always on Top, Borderless, and Opacity moved under
  Lux > Settings. Opacity changed from slider to preset submenu
  (25%, 50%, 75%, 100%). "Window" renamed to "Windows".

### Fixed

- **Markdown initialization** — use `addons.with_markdown=True` instead
  of manual `initialize_markdown()` to prevent "Markdown was not
  initialized" warning spam.

## [0.10.0] - 2026-03-12

### Added

- **Frame auto-focus** — frames automatically focus (brought to front)
  when they receive a scene update. Minimized frames are restored.
- **Table `row_select` event** — clicking a table row emits a
  `row_select` InteractionMessage with row index and data, routable
  through `recv()`. Rows are selectable when `copy_id` flag is set,
  even without a detail panel.
- **`frame_size` and `frame_flags` on `show()`** — frames accept an
  initial size hint `[width, height]` and ImGui window flags
  (`no_resize`, `no_collapse`, `auto_resize`). Size applies on first
  use only; users can still resize afterwards unless `no_resize` is set.
- **Lightweight install** — heavy display deps (imgui-bundle, numpy,
  Pillow, PyOpenGL) moved to `[display]` extra. `pip install punt-lux`
  now pulls only lightweight deps (~2 MB); consumers that only need
  `LuxClient` no longer pay for the 66 MB display stack. End users
  install with `pip install 'punt-lux[display]'`.

### Changed

- **Public API** — `CodeExecutor` and `RenderContext` removed from
  `punt_lux` top-level exports. These are display-internal and remain
  importable from `punt_lux.runtime` directly.
- **Beads sort order** — in-progress issues float to the top of the
  beads board regardless of priority.
- **SessionStart hook** — made async; display mode discovery deferred
  to first MCP tool call.

### Fixed

- **Stale beads board on empty results** — when all issues are closed
  or no active issues exist, the beads frame now shows "No active
  issues." instead of leaving stale data from the previous refresh.

## [0.9.0] - 2026-03-11

### Added

- **ConnectMessage client identity** — clients identify themselves by name
  during handshake. Protocol validates non-empty names. Display server
  tracks client names for menu namespacing and logging.
- **Frames with orphan model** — scenes can target named frames (ImGui
  child windows). Frames persist after their owner disconnects and can be
  adopted by new clients sending to the same `frame_id`. Per-project beads
  boards each get their own frame (`beads-lux`, `beads-vox`, etc.).
- **World menu with per-client namespaces** — hierarchical menu replaces
  the flat Tools menu. Each connected client gets its own submenu
  (named from ConnectMessage). Menu items are sorted alphabetically
  within each client submenu. Environment items (Minimize All, Close All)
  appear below client submenus.
- **RegisterMenuMessage protocol type** — MCP servers can register menu
  items via the `register_menu` wire message. Items are per-client,
  merged alphabetically, and auto-cleaned on disconnect. Item ID
  uniqueness is enforced across clients.
- **Routed menu event delivery** — World menu item clicks are sent only to
  the owning client, not broadcast. Non-menu and environment events
  continue to broadcast.
- **`register_tool` MCP tool** — register a menu item in the World menu.
  Clicks are routed only to the registering server via `recv()`. Items
  auto-replay on reconnect.
- **`LuxClient.register_menu_item()`** — client library method for World
  menu registration. Accumulates items and replays on reconnect.

### Changed

- **Per-project beads frames** — each project's beads board opens in its
  own frame (`Beads: lux`, `Beads: vox`, etc.) so multiple projects
  can coexist without overwriting each other.
- **Window size** — default window increased from 800x600 to 1200x800.
  Frames fill 75% of the content region on first use.
- **PostToolUse beads hook** — fires on any `bd` subcommand, not just
  mutations. `bd ready`, `bd list`, `bd show`, etc. now refresh the board.
- **Resizable table columns** — beads board tables now have `resizable`
  flag enabled; users can drag column borders to resize.

### Fixed

- **Narrow table columns collapsing** — short-content columns like "P"
  (priority) collapsed to near-zero width when stretched beside long
  columns. Column weight floor raised from 1.0 to 4.0.

## [0.8.0] - 2026-03-10

### Added

- **SMP font coverage** — merge STIX Two Math (macOS) and Noto Sans Math
  (Linux) for Mathematical Alphanumeric Symbols block (U+1D400–1D7FF).
  Fixes diamond replacement glyphs for Z notation double-struck letters
  like 𝔽 (U+1D53D). See DES-020.
- **`make font-test`** — visual font coverage test that starts a dev display
  server for manual verification of SMP/BMP double-struck characters.
- **`lux show beads`** — CLI command that displays the beads issue board in
  the Lux window without requiring an LLM to generate the table mapping.
  Reads `.beads/issues.jsonl`, filters to active issues, and sends directly
  to the display server. Supports `--all` to include closed issues.
- **`copy_id` table flag** — when set, selecting a table row copies the first
  column value to the system clipboard. Enabled by default in `lux show beads`.
- **PostToolUse beads hook** — automatically refreshes the Lux beads board
  after `bd create`, `close`, `update`, `dep`, or `sync` commands.

## [0.7.2] - 2026-03-10

### Fixed

- **Draw element crash on RGBA list colors** — `_parse_hex_color` called
  `.lstrip()` on list inputs, raising `AttributeError` which escaped the
  draw command exception handler and killed the display server. Now accepts
  both hex strings and RGBA lists/tuples as documented in the MCP tool schema.

## [0.7.1] - 2026-03-10

### Fixed

- **Session start hook hang** — removed unnecessary stdin parsing from
  `cc_session_start`. The handler never used the data, so all 17 lines
  of non-blocking stdin reading were wasted work. See DES-027.

## [0.7.0] - 2026-03-09

### Added

- **Persistent dismissable tabs** — each `show()` call opens a new tab; multiple scenes coexist and users can dismiss them individually via close button. Same `scene_id` replaces content in-place (no new tab). Single-scene usage renders without tab bar chrome.
- **Flame idle screen** — animated candle flame with radial light rays replaces "waiting for scene..." text; theme-aware (adapts to light and dark backgrounds)
- **Clear All** menu item under Window — clears all tabs and resets to idle screen
- **Dock hiding** (macOS) — display server hides from Dock via `NSApplicationActivationPolicyAccessory`; process name shows as "Lux" in `ps` via `setproctitle`
- Optional `display` extras: `setproctitle`, `pyobjc-framework-Cocoa` (macOS only)

### Changed

- Default font scale increased from 1.0× to 1.1×
- Window title simplified from "Lux Display" to "Lux"

### Fixed

- **`/lux:beads` skill** — use `show_table` MCP tool instead of bypassing protocol with raw Python script via Bash

## [0.6.0] - 2026-03-09

### Added

- **`/lux y` and `/lux n` display mode toggle** — advisory L3 state signal for consumer plugins; persists to `.lux/config.md`
- **`display_mode` MCP tool** — get or set display mode (`y`/`n`) for LLM callers
- **`lux enable` / `lux disable` CLI commands** — terminal-facing display mode toggle
- **`lux hook session-start` CLI dispatcher** — SessionStart hook delegates to Python handler
- **`show_diagram()` MCP tool** — auto-laid-out architecture diagrams with layers, nodes, edges, and color-coded boxes via draw canvas
- **`/lux:diagram` skill** — guides agents through building layered box-and-arrow diagrams
- **Font size controls** — Increase Font / Decrease Font in Lux menu (0.5×–3.0× range)

### Changed

- Diagram layout: wider spacing, centred rows, edge port spreading, horizontal same-layer routing, angle-aligned arrowheads, edge label backgrounds

### Fixed

- Validate unique node IDs in diagram layout (raise `ValueError` on duplicates)
- Dynamic layer label column width based on longest label text
- Flip arrowhead direction for upward edges in diagrams
- Safe minimum canvas dimensions when all diagram layers are empty
- Skip empty-layer labels when computing label column width

## [0.5.2] - 2026-03-08

### Added

- **`show_table()` MCP tool** — filterable data tables with search, combo filters, and detail panel
- **`show_dashboard()` MCP tool** — metric cards, charts, and status tables in a single call
- **`set_theme()` MCP tool** — switch display theme (dark, light, classic, cherry)
- **`/lux:beads` skill** — rewritten as single-command recipe for beads issue board
- **`/lux:data-explorer` skill** — interactive filterable table with detail panel
- **`/lux:dashboard` skill** — metrics, charts, and status overview
- README screenshots: beads board, data explorer, dashboard

### Fixed

- Beads skill sort order: two-pass stable sort (updated_at desc, then priority asc)
- PyPI classifiers: added Python 3.14, fixed development status

## [0.5.1] - 2026-03-08

### Added

- **`install.sh`** — curl | sh installation script
- **`lux doctor`** — check for Unicode and symbol fonts
- **`lux install` / `lux uninstall`** — CLI commands per standard

### Changed

- Added acknowledgements for Dear ImGui, imgui-bundle, and FastMCP to README

## [0.5.0] - 2026-03-08

### Added

- **Display server** — ImGui-based visual output surface with non-blocking socket IPC
- **MCP server** — FastMCP tools (`show`, `update`, `clear`, `ping`, `recv`, `set_menu`)
  for AI agents to display text, tables, images, buttons, and interactive controls
- **Protocol** — framed JSON message protocol with element types: text, separator, image,
  button, table, markdown, group, collapsing_header, tab_bar, render_function
- **Interactive controls** — slider, checkbox, combo, input_text, radio, color_picker
  with event routing back to agents via `recv()`
- **Render functions** — `render_function` element kind for agent-submitted Python code
  with AST safety scanning, consent dialog, and sandboxed execution
- **Window chrome** — Always on Top, Borderless toggle, Opacity slider via Window menu
- **Auto-reconnect** — MCP tools automatically reconnect on broken pipe when display
  server restarts
- **Client library** — `LuxClient` context manager for Python callers
- **CLI** — `lux display` to launch the display server, `lux serve` for MCP server

### Fixed

- Table columns use `WidthStretch` with `text_wrapped` for proper text wrapping
- Default status bar (Enable idling / FPS counter) hidden
- Reset Size menu item uses `change_window_size()` for runtime resize
- Markdown initialization warnings resolved by calling `initialize_markdown()` in post-init
- `ClearMessage` properly clears render function state
