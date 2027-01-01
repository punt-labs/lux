# Lux terminal: known limitations

The terminal ships: `luxd-pty` owns the shells, and the Display paints them
with libghostty-vt (see [the ADRs](adr/README.md) and
[the user guide](user-guide.md#terminals)). This list covers what a polished
terminal still needs and does not have.

Each Hub opens a terminal connection to the Display and forwards it to its own
`luxd-pty`. A remote Hub connects over direct mutual TLS or an SSH-forwarded
Display socket. The Hub stores the scenes that name the sessions, handles
rename requests for its own terminals, and copies terminal bytes without
reading them.

**Priority:** P0 blocks wider use; P1 is expected by users of any good
terminal; P2 is polish.

**Status:** *missing* (not built) or *partial* (works but incomplete).

## 1. Sessions and lifecycle

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 1.1 | No way to list or end individual sessions from the command line | P1 | missing | `lux terminal` has service commands and `launcher add`, `launcher ls`, and `launcher remove`. The launcher commands manage Terminals menu entries, not running sessions. |
| 1.2 | Who may start a shell is not gated | P0 | partial | A `new` request carries no command line, so it can start only the login shell or a program the user listed in `terminals.toml`, and a scene element can name only a session the daemon issued. Any process of the same user that reaches the daemon's socket can still send `new`; there is no consent check. |
| 1.3 | No restart action on an exited terminal | P1 | missing | A shell's frame closes when it exits, and a failed launcher's frame stays until closed. Click the menu entry again for another. |
| 1.4 | No environment or shell choice | P1 | partial | A launcher in `terminals.toml` sets a program and its directory. **New terminal** is always the login shell in the home directory, and neither can set environment variables or another shell. |
| 1.5 | Agents aren't told a program's exit status | P2 | partial | A failed launcher's frame shows it. No interaction event carries it to an agent. |
| 1.6 | No agent API to read the screen or send input | P1 | missing | The daemon holds an authoritative copy of each screen, so "what's on screen" and "is it waiting for input" are answerable without a Display; nothing exposes them. |
| 1.7 | A shell may load secrets from its directory's `.envrc` | P1 | missing | Lux starts a login shell. Whether it loads `.envrc` depends on the shell and the user's direnv setup. A terminal that agents can start (1.2) should account for it. |
| 1.8 | Some restarts of the daemon still end every shell | P2 | partial | `lux terminal restart` normally keeps the shells (ADR-0011). A crash, logout, `--end-programs`, or a restart of an older daemon without handover support can end them. If the Ghostty version changes, handover is refused and the old shells keep running unless you restart with `--end-programs`. |
| 1.9 | One daemon per user, 16 sessions | P2 | partial | Each machine has a Terminals submenu under Services with **New terminal** and any configured launchers. There is no terminal manager scene, and each Hub reaches only its own machine's daemon. |
| 1.10 | Frames of a daemon that never returns are not removed | P2 | missing | The Hub keeps a departed owner's scenes; the frame stays until something removes it. |
| 1.12 | Terminal input is dropped during a Hub outage | P1 | partial | The Display shows a disconnected banner, then restores, once the Hub reconnects, the same shell's scrollback and output from a full checkpoint (PL-2664). Input typed while disconnected is deliberately not buffered or replayed, and pauses every terminal; each is resumed on its own with Ctrl+Shift+Space (DES-171). Input already sent when a link drops is detected only if no output followed it. A new Display process pauses every terminal already running; a terminal service that cannot report a session's age has all its terminals paused. |
| 1.13 | An unavailable terminal may stand for a shell that has ended | P2 | partial | A terminal whose Hub is gone stays on screen, reading no input (DES-166). If the Hub restarted and the shell ended meanwhile, nothing says so; close the window. |

## 2. Input

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 2.1 | Input-method (IME) composition | P1 | partial | Committed text works; the in-progress text isn't shown at the cursor, and the IME isn't positioned at the cursor. |
| 2.2 | Option as Alt on macOS cannot be chosen | P2 | partial | Option is Alt on Apple's **U.S.** and **U.S. International** layouts and types characters on every other one, including **ABC** and **U.S. International – PC**, as in Ghostty. There is no setting to change that. |
| 2.3 | Key repeat, dead keys, non-US layouts | P1 | partial | Repeat works; other layouts and dead keys aren't tested. |
| 2.4 | Function keys above F12, media keys, keypad | P2 | partial | F1–F12 are mapped; the numeric keypad is mapped only for Enter. |
| 2.5 | Copy and paste shortcuts aren't configurable | P2 | missing | Cmd+C/V on macOS, Ctrl+Shift+C/V elsewhere. Conflicts with Lux menus aren't designed. |
| 2.6 | No context menu (copy, paste, clear, select all) | P2 | missing | Right-click is sent to the program when it has mouse tracking on. |
| 2.7 | Mouse wheel scroll speed and smooth scrolling | P2 | partial | Fixed at 3 lines per notch; trackpad scrolling isn't smooth. |
| 2.8 | The Lux keyboard boundary isn't specified | P1 | partial | Lux binds no global keys. A product needs a rule for which keys the Lux UI may take while a terminal has focus. |

## 3. Appearance

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 3.1 | Some programs keep the old theme | P2 | partial | A program is told of a change only if it set mode 2031, or is a local tmux (run directly, not through `ssh` or a script) that asked for the colours. Others see the new theme when they next ask. A shell opened after the terminal daemon restarts and before Lux reconnects starts Dark; with no terminal open, reconnecting can take 30 seconds. A program that dies with mode 2031 set leaves it set, so the next change types a report into the shell. Only tmux 3.4 on Linux has been run. |
| 3.2 | No keys for the terminal's font size | P2 | partial | Lux > Fonts > Terminal size changes it for every terminal. Cmd +, - and 0 do nothing, and one terminal cannot have a size of its own. |
| 3.3 | Three terminal fonts to choose from | P3 | partial | JetBrains Mono, Inconsolata and the system monospace (Lux > Fonts > Terminal). Another installed font cannot be named. |
| 3.4 | Bold and italic are partly faked | P2 | partial | JetBrains Mono and Menlo have real bold and italic faces. Inconsolata has neither here: bold is drawn twice and italic is slanted. Characters from the system fallback fonts (Chinese, Japanese, Korean, some symbols) are thickened for bold and stay upright in italic. |
| 3.5 | Some emoji are drawn plainly | P3 | partial | Emoji come from Twemoji, in colour. A joined emoji (a woman with a laptop) or one with a skin tone draws its parts side by side, or only the first when the program turns on grapheme clusters (mode 2027). A flag draws as its two letters. A symbol made an emoji by a selector (`❤️`) keeps the colour of text, as does one that the chosen typeface has itself: `⚡` in JetBrains Mono, and also `☕`, `⚓` and `♿` in the system one. Emoji newer than Unicode 14 draw as a missing character. |
| 3.6 | Wide characters aren't centred in their two cells | P2 | partial | Chinese, Japanese and Korean characters fit their two cells but start at the left edge: on macOS 13 px of 16. Centre each one. |
| 3.7 | Fallback fonts are a fixed list of paths | P1 | partial | macOS and common Linux paths (DejaVu, Liberation, Noto) are tried; a font installed elsewhere is not found. A fontconfig lookup would fix it. |
| 3.8 | Dashed and diagonal box lines come from the font | P2 | partial | Light, heavy and double lines, rounded corners, blocks and braille are painted from the cell. Dashes (U+2504 to U+250B, U+254C to U+254F) and diagonals (U+2571 to U+2573) are glyphs, so gaps can appear. |
| 3.9 | Ligatures | P2 | missing | Not supported (single-glyph runs). |
| 3.10 | Underline styles | P2 | partial | Only a straight underline; Ghostty reports curly, dotted, dashed and double, plus underline colour. |
| 3.11 | Cursor blink and styles | P2 | partial | Block, bar, underline and hollow are drawn; blinking isn't. |
| 3.12 | Strikethrough, overline, faint, hidden | P2 | partial | Hidden works; the others aren't drawn. |
| 3.13 | Web links and file paths need a modifier | P2 | partial | Ctrl+click (Cmd+click on macOS) opens plain web URLs and OSC 8 web links in the browser, or a recognized file path in Files in the terminal's Room. Relative paths resolve on the terminal's machine from the running program's working directory. |
| 3.14 | Inline images (kitty graphics, sixel) | P2 | missing | Ghostty decodes kitty graphics; nothing draws them. |
| 3.15 | No padding or margin around the grid | P2 | missing | |
| 3.16 | Bell | P2 | missing | No visual or sound bell. |
| 3.17 | A slanted letter can lean past its cell | P2 | partial | By design: a letter that advances one cell keeps its size, so its ink may lean over the edge. A symbol is shrunk to its cell when it passes the edge by more than one device pixel. |
| 3.18 | Pomicons and Weather Icons do not draw | P2 | missing | The bundled Nerd Fonts icons leave out these two sets (U+E000 to U+E00A and U+E300 to U+E3E3) because of their licence. They draw as boxes, except that on macOS a system face, STIX Two Math, draws unrelated symbols for 7 of the 11 Pomicons and 31 of the 228 Weather Icons. See ADR-0012. |
| 3.19 | Icons drawn as a set differ in size | P2 | partial | Each icon is sized to its cell on its own. So the parts of the Nerd Fonts progress bar (U+EE00 to U+EE05) do not line up, and the frames of its spinner (U+EE06 to U+EE0B) and icons such as the volume levels (U+F026 to U+F028) change size from one to the next. |

## 4. Scrollback and selection

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 4.1 | No scrollbar | P1 | missing | Scrolling works with the wheel and Shift+PgUp/PgDn, but nothing shows where you are. |
| 4.2 | No search in scrollback | P1 | missing | Ghostty has a search API. |
| 4.3 | Scrollback size isn't configurable | P2 | missing | Fixed at 10,000 lines. |
| 4.4 | Selection: block selection, select all, and drag-select inside mouse-tracking apps | P2 | partial | Drag, double-click word, triple-click line, and Shift+drag work. |
| 4.5 | Copy as rich text or HTML | P2 | missing | Ghostty's formatter supports it. |

## 5. Rendering and performance

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 5.1 | Worst-case redraw is slow | P2 | partial | When every cell has its own colour, a full redraw costs several times a normal one (ADR-0003). Fix with cross-row style caching or a C helper. |
| 5.2 | Synchronized output (mode 2026) isn't honoured | P1 | missing | Programs that draw a frame at a time can show a half-drawn frame. Ghostty's render-hold callback fixes this. |
| 5.3 | Smooth scrolling and overscan | P2 | missing | Ghostty supports overscan for partial-row scrolling. |
| 5.4 | Input during an output flood is slower than quiet input | P1 | partial | Bounded wire batching keeps the backlog small, but the daemon's throughput ceiling and keyboard-to-pixel latency under flood are not established. |
| 5.5 | Frame budget under many terminals | P2 | partial | The daemon's reads and the Display's socket pumps are bounded; the Display's render budget with many terminals open is unmeasured. |

## 6. Platform and packaging

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 6.1 | pyghostty is 0.1.x, pinned exactly, using private API | P1 | partial | Contained in `src/punt_lux/terminal/ffi.py` (ADR-0002). Decide on upstreaming the missing API, forking, or another binding. |
| 6.2 | No live check of the terminal window on Linux | P1 | partial | The daemon's tests run wherever pyghostty has a wheel, but fonts, keyboard and painting have been exercised only in a macOS window. |
| 6.3 | Windows | P2 | missing | No pyghostty wheel; needs ConPTY. Lux treats Windows as a bonus (DES-001). |
| 6.4 | Accessibility | P2 | missing | ImGui exposes nothing to screen readers. |

## 7. Engineering

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 7.1 | Replica pool is a class-level singleton | P2 | partial | The Display owns only replicas, through `RemoteSessions`, and the daemon owns programs. The pool behind `RemoteSessions` is global and should be injected. |
