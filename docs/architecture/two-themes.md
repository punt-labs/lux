# Two themes: draft ADR and changelog line

## DES-138: Two themes, and terminals are part of the theme

**Status.** Proposed. Operator ruling of 2026-12-23: two themes for now, Black is
Black (default) and White is White, and terminals are part of the theme.
Supersedes the sentence of DES-129 section 7 that keeps the other named themes
selectable.

**Problem.** The menu offered every HelloImGui theme and no theme reached a
terminal, so White is White gave a white desktop with black terminals.

**Decision.**

- `LuxTheme` owns every colour and size a theme changes: tile borders, names,
  the hover chip, and a `TerminalColours` value (foreground, background, cursor,
  selection, palette 0-15). `LuxTheme.offered()` is the list; there is no second
  table. Widget colours come from the HelloImGui theme of the same name.
- `ThemeName` (`wire/model/messages/menu.py`) is the two names. A
  `ThemeMessage` for any other raises `UnknownThemeError`, naming both.
- The Display installs terminal colours as Ghostty *defaults* on its replica:
  `WindowSettings` tells `RemotePool`, which repaints each view. Nothing goes to
  `luxd-pty`: no wire or snapshot change, no daemon restart.
- Palette 16-255, 24-bit colour and OSC overrides by a program are untouched.

**Consequences.**

- Programs paint panels with the named colours, so black is near black in both
  themes and the two whites are light in White is White. The palette alone does
  not guarantee contrast; the text as painted does.
- Where text is a default or one of the 16 and is below 4.5:1 against the
  background it is drawn on (the theme's when the program sets none), the Display
  draws it black or white, whichever contrasts more (`LegibleText`, applied when
  a row is rebuilt). So plain white text on White is White draws black. 24-bit
  and 256-colour text stays as sent.
- Plain text follows the same rule, including a default text colour or
  background a program set itself (OSC 10 or 11).
- A program that overrides one of the colours 0-15 (OSC 4) keeps its override,
  and text in it is still corrected.
- Block elements (U+2580-259F) and Powerline shapes (U+E0B0-E0D7) are not
  corrected: their colour is what they show. Line drawing is.
- A visible-screen (VT) snapshot states `luxd-pty`'s palette as overrides. The
  Display resets them (`OSC 104`) after restoring it, so the theme applies. A
  program's own OSC 4 override does not survive that kind of snapshot.
- This also replaces `LuxTheme.minimal()` of DES-129 section 7.
- `luxd-pty` answers colour queries without knowing the theme. Telling it needs
  a terminal wire change.
- The choice is not saved across Display restarts.

## CHANGELOG line

Under `## [Unreleased]`, `### Changed`:

- Lux has two themes, Black is Black (default) and White is White, and open
  terminals follow the theme. The other library themes are removed.
