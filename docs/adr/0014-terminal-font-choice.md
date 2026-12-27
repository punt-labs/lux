# ADR-0014: The user chooses the terminal's font and size

- **Status:** ACCEPTED
- **Date:** 2026-12-27
- **Tracker:** PL-2355
- **Evidence:** `src/punt_lux/display/chosen_font.py`,
  `src/punt_lux/display/terminal/terminal_text.py`,
  `src/punt_lux/display/terminal/terminal_face.py`,
  `src/punt_lux/display/terminal/font.py`,
  `tests/display/terminal/test_terminal_font_choice.py`,
  `tests/pty/test_terminal_font_live.py`
- **Builds on:** [ADR-0005](0005-cell-geometry-from-glyph-advance.md) (the cell
  comes from the glyph's advance), DES-141 (settings live in `display.toml`),
  DES-152 (the Fonts menu, and a change of font between frames)
- **Amends:** [ADR-0012](0012-bundled-jetbrains-mono-sized-in-points.md)
  (JetBrains Mono and its size are now the defaults, not the only choice, and
  the line height comes from the face instead of a constant)

## Context

The terminal had one typeface at one size. The size that suits a laptop does not
suit a large monitor, and many people have a terminal face they are used to.

Three things make a terminal's font harder to change than the interface's:

- The program inside counts columns and rows. A new cell gives a frame of the
  same size another grid, and the program has to be told.
- Faces differ in how much of a line their letters fill. A capital is 0.73 em in
  JetBrains Mono and 0.62 em in Inconsolata, so 13 points of one looks like 11 of
  the other.
- imgui-bundle ships Inconsolata in one style. Terminal programs use bold and
  italic for meaning, so both have to be visible.

## Decision

- **Lux > Fonts has Terminal and Terminal size**, under the interface's two
  menus. The faces are JetBrains Mono (the default), Inconsolata and System
  monospace. Size steps by one point from 6 to 36, apart from the interface's
  size, and the menu stays open. A face this machine lacks is dim.
- **System monospace is Menlo on macOS**, and on Linux the family fontconfig
  puts first for `monospace:scalable=true:variable=false`. Lux asks
  `/usr/bin/fc-match` once each time the Display runs. When that program is
  missing, fails or takes more than 5 seconds, the choice is dim until the Display
  restarts, and a Display that had it saved reports which of those happened.
- **The interface and the terminal share one class for the choice.**
  `ChosenFont` holds the saved face and size, applies a change between frames and
  reports a face it cannot draw once. A face that cannot be drawn changes nothing
  on screen, and the choice is kept (DES-152).
- **The same points look nearly the same size in every face.** Lux reads the line
  height and the capital height from the font file and enlarges a face until its
  capitals are as tall as JetBrains Mono's. Rounding to whole pixels can still leave
  one pixel between them: at 13 pt on a 1x screen capitals are 10 pixels tall in
  JetBrains Mono and 9 in the other two. A file that states no capital height is not
  enlarged.
- **A style the face lacks is made from one it has.** Bold is the text drawn
  twice, a 24th of an em apart, rounded to whole device pixels. Italic is slanted
  by FreeType. Neither changes the advance, so all four styles share one cell.
- **A terminal's frame keeps its size, and its grid is measured again** on the
  frame that draws the new font. The replica sends the new grid to the owner, and
  the program gets SIGWINCH. Its process and its screen stay.
- **A face stays loaded once it has been used.** The first face loaded owns the
  298 MB of system fallback fonts that the others share, so removing it would mean
  reading them again. Going back to a face costs nothing.
- **Double box lines are painted from the cell**, like light and heavy ones.
  They were glyphs, and Inconsolata's leave a gap between cells.

## Consequences

- Choices are saved as `terminal_face` and `terminal_size` in `display.toml` and
  hold for every terminal on this Display. There is no size for one terminal.
- A larger font means fewer columns. A program that needs 80 columns may wrap in
  a frame that used to fit it.
- Made-up bold is heavier in dense letters such as `M` and `@` than a drawn bold
  would be.
- The Linux lookup is tested on fontconfig's output, not on a Linux screen.

## Alternatives considered

- **List every monospace font installed:** a long list with many faces that lack
  a style, a box line or an accent. One entry follows the system's own choice.
- **FreeType's bold:** it widens the advance by a 24th of an em, so bold text
  leaves the grid.
- **A second font with an offset for bold:** ImGui rounds the offset to a whole
  screen unit. On a dense screen that is two pixels or none.
- **Bundle Inconsolata Bold:** the better letter shapes, for one more font file to
  carry and update. It can replace the made-up bold without changing anything else.
- **Resize the frame to keep the rows and columns:** a tiled frame cannot grow,
  and a floating one would leave the window after a few steps.
