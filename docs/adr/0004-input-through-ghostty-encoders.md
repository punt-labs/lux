# ADR-0004: Turn all input into bytes with Ghostty's own encoders

- **Status:** SHIPPED (`src/punt_lux/display/terminal/input_events.py`)
- **Date:** 2026-11-15
- **Evidence:** `src/punt_lux/display/terminal/input.py`, `keymap.py`,
  `selection.py`

## Context

What bytes a key, mouse event or paste should send depends on modes the
program sets while it runs:

- cursor-key mode (Up is `ESC [ A` or `ESC O A`) and keypad mode
- the kitty keyboard protocol
- mouse tracking mode and format (X10, SGR)
- bracketed paste

The pyte widget hand-codes escape sequences, so it gets these wrong or skips
them: no mouse reporting, no bracketed paste.

## Decision

The widget never builds escape sequences itself. It turns ImGui events into
Ghostty events, and Ghostty's encoders produce the bytes from the terminal's
current modes.

- **Keys** go through `ghostty_key_encoder_*`, mapped by physical key
  (`keymap.py`). When Shift produced the typed text, it is marked "consumed",
  so the encoder sends `A` rather than a CSI-u sequence.
- **A key that types is sent with its character**, once. An input method (IBus)
  can hand the character over frames after the key, and a program using the
  kitty keyboard protocol reads a lone key and the text as two characters. So
  the key waits, and later keys wait behind it. A dead key never gets a
  character, so the wait ends after half a second in which no character came.
  Ctrl and Cmd chords, and Alt with no character in the same frame, go at once.
  When the terminal stops reading keys, everything that awaits no character is
  sent in that frame: an Enter kept for later would run a command unasked.
  ImGui's own repeat of a key that typed is ignored: the system repeats the
  character (`typed_keys.py`).
- **macOS:** ImGui swaps Cmd and Ctrl. `terminal_mods()` swaps them back, so
  physical Ctrl is CTRL (Ctrl-C interrupts) and Cmd stays free for copy/paste.
- **Mouse** goes through `ghostty_mouse_encoder_*`, only when the program has
  enabled tracking. Shift+drag always selects locally. Pointer positions use
  the same snapped cell edges as the painter (ADR-0005). Map each hit to the
  terminal's virtual 8×16 cell, not the local font dimensions. The program
  learns that virtual size from in-band resize reports (mode 2048). In SGR
  pixel mode (1016), send one-based pixel positions and preserve motion inside
  a cell. In cell mode Ghostty adds one to the cell indices itself.
- **Paste** goes through `ghostty_paste_encode`. It brackets the text when
  mode 2004 is on, and neutralises an embedded `ESC[201~`.
- **Selection** is Ghostty's: it follows scrolling, and Ghostty supplies the
  word and line rules and formats the copied text.
- **The one exception:** on the alternate screen with mode 1007, the wheel
  sends arrow keys (an xterm convention for `less` and `man`).

## Consequences

- Behaviour that follows:
  - Shell: typing, Ctrl-C, arrows (`cat -v` shows `^[[A`), paste, line wrap,
    resize.
  - vim: Shift keys, a mouse click moves the cursor, multi-line bracketed
    paste arrives intact.
  - top: `q` quits.
- Encoder results:
  - Up is `\x1b[A`, and `\x1bOA` in application mode.
  - An SGR mouse click is `\x1b[<0;3;3M`.
  - Unbracketed paste turns newlines into CR and neutralises `ESC[201~`.
- New protocols arrive with Ghostty upgrades; nothing here needs to change.
- ImGui's built-in Tab focus-cycling runs even with keyboard navigation off,
  so Tab would never reach the shell (no tab completion). The terminal's child
  window sets `no_nav_inputs` to stop it.
- **Open:** input-method composition (Chinese, Japanese) arrives only as
  committed text. The pre-edit (in-progress text) isn't shown.

## Alternatives considered

- **Hand-written escape tables (pyte widget):** wrong for application modes;
  no mouse, no bracketed paste.
- **A selection the widget tracks itself:** loses its place when output
  scrolls, and duplicates Ghostty.
