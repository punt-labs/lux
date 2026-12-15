# Lux terminal: known limitations

The terminal ships: `luxd-pty` owns the shells, and the Display paints them
with libghostty-vt (see [the ADRs](adr/README.md) and
[the user guide](user-guide.md#terminals)). This list covers what a polished
terminal still needs and does not have.

The Display connects directly to `luxd-pty`'s local Unix socket; the Hub
stores the scenes that name the sessions and does not carry terminal bytes.

**Priority:** P0 blocks wider use; P1 is expected by users of any good
terminal; P2 is polish.

**Status:** *missing* (not built) or *partial* (works but incomplete).

## 1. Sessions and lifecycle

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 1.1 | A window's × does not end its shell | P1 | missing | × removes the window through the Hub (DES-109); the shell keeps running until it exits or the service stops. The owner-declared end action that makes × end the shell is not built. |
| 1.2 | No way to list or end sessions from the command line | P1 | missing | `lux terminal` has `install`, `uninstall`, `restart` and `status` only. The daemon can list, watch and kill sessions, but nothing in the CLI or a menu exposes it. |
| 1.3 | Who may start a shell is not gated | P0 | partial | A `new` request carries no command line, so it can start only the login shell, and a scene element can name only a session the daemon issued. Any process of the same user that reaches the daemon's socket can still send `new`; there is no consent check. |
| 1.4 | No restart action on an exited terminal | P1 | missing | The window closes when the shell exits. Click **New terminal** for another. |
| 1.5 | No working directory, environment or shell choice | P1 | missing | A new session is always the login shell, with the user's `HOME`, `USER`, `LOGNAME` and `SHELL`. `launcher` names exist on the wire, but the daemon lists none. |
| 1.6 | Exit status isn't reported | P2 | missing | Show it, and send an interaction event an agent can read. |
| 1.7 | No agent API to read the screen or send input | P1 | missing | The daemon holds an authoritative copy of each screen, so "what's on screen" and "is it waiting for input" are answerable without a Display; nothing exposes them. |
| 1.8 | The shell inherits secrets from its directory's `.envrc` | P1 | missing | direnv exports API keys and tokens into the terminal, same as in kitty. A terminal that agents can start (1.3) should account for it. |
| 1.9 | A daemon restart ends every shell | P2 | missing | The service stops its shells with SIGHUP, then SIGKILL, and new sessions get new ids. A window of an ended shell cannot re-attach. |
| 1.10 | One daemon per user, 16 sessions | P2 | partial | The helper's **New terminal** entry is the one item of the Terminals menu, led by its machine (`mac :: New terminal`) while two or more machines offer one; there is no terminal manager scene or per-machine submenu, and the Display routes to one local daemon only. |
| 1.11 | Frames of a daemon that never returns are not removed | P2 | missing | The Hub keeps a departed owner's scenes; the frame stays until something removes it. |

## 2. Input

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 2.1 | Input-method (IME) composition | P1 | partial | Committed text works; the in-progress text isn't shown at the cursor, and the IME isn't positioned at the cursor. |
| 2.2 | Option as Meta (Alt) on macOS | P1 | missing | Option currently composes characters (é, ∑). Needs a setting, like other macOS terminals. |
| 2.3 | Key repeat, dead keys, non-US layouts | P1 | partial | Repeat works; other layouts and dead keys aren't tested. |
| 2.4 | Function keys above F12, media keys, keypad | P2 | partial | F1–F12 are mapped; the numeric keypad is mapped only for Enter. |
| 2.5 | Copy and paste shortcuts aren't configurable | P2 | missing | Cmd+C/V on macOS, Ctrl+Shift+C/V elsewhere. Conflicts with Lux menus aren't designed. |
| 2.6 | No context menu (copy, paste, clear, select all) | P2 | missing | Right-click is sent to the program when it has mouse tracking on. |
| 2.7 | Mouse wheel scroll speed and smooth scrolling | P2 | partial | Fixed at 3 lines per notch; trackpad scrolling isn't smooth. |
| 2.8 | The Lux keyboard boundary isn't specified | P1 | partial | Lux binds no global keys today. A product needs a rule for which keys the Lux UI may take while a terminal has focus. |

## 3. Appearance

| # | Limitation | Pri | Status | Notes |
|---|---|---|---|---|
| 3.1 | No theme support | P1 | missing | Colours are fixed to imgui_terminal's defaults. They should follow Lux's themes (dark and light), or offer terminal themes. Ghostty can take a full palette, foreground, background and cursor colour. |
| 3.2 | No font size control for the terminal | P1 | missing | The font is fixed at 14 px (times Lux's UI scale). Needs zoom (Cmd +/-/0) and a setting. ImGui 1.92 loads glyphs on demand at any size, so this is cheap. |
| 3.3 | Font choice is fixed (Inconsolata) | P2 | missing | Let users pick an installed monospace font. |
| 3.4 | Bold and italic are faked | P1 | partial | Bold is drawn twice, slightly offset; italic isn't drawn. Load the font's real bold, italic and bold-italic faces. |
| 3.5 | Emoji draw in black and white | P2 | partial | `LoadColor` didn't take effect with Apple Color Emoji (it's a bitmap font). Try Noto Color Emoji (CBDT/COLR) or a newer FreeType setup. |
| 3.6 | Wide characters aren't exactly two cells wide | P1 | partial | CJK is 2.14 cells, Hangul 1.57, emoji 1.79, so wide text can drift. Scale or centre each wide glyph into exactly 2 cells. |
| 3.7 | Fallback fonts are a fixed list of paths | P1 | partial | macOS and common Linux paths (DejaVu, Liberation, Noto) are tried; a font installed elsewhere is not found. A fontconfig lookup would fix it. |
| 3.8 | Box drawing and block characters come from the font | P2 | missing | Gaps can appear between lines. Polished terminals draw these themselves. |
| 3.9 | Ligatures | P2 | missing | Not supported (single-glyph runs). |
| 3.10 | Underline styles | P2 | partial | Only a straight underline; Ghostty reports curly, dotted, dashed and double, plus underline colour. |
| 3.11 | Cursor blink and styles | P2 | partial | Block, bar, underline and hollow are drawn; blinking isn't. |
| 3.12 | Strikethrough, overline, faint, hidden | P2 | partial | Hidden works; the others aren't drawn. |
| 3.13 | Hyperlinks (OSC 8) and clickable URLs | P2 | missing | Ghostty tracks hyperlinks; nothing opens them. |
| 3.14 | Inline images (kitty graphics, sixel) | P2 | missing | Ghostty decodes kitty graphics; nothing draws them. This is where Lux's rich-graphics advantage over herdr would show. |
| 3.15 | No padding or margin around the grid | P2 | missing | |
| 3.16 | Bell | P2 | missing | No visual or sound bell. |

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
