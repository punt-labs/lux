# ADR-0012: The terminal draws in bundled JetBrains Mono, sized in points

- **Status:** ACCEPTED
- **Date:** 2026-12-26
- **Tracker:** PL-2328
- **Evidence:** `src/punt_lux/display/terminal/font.py`,
  `src/punt_lux/display/terminal/fallback_fonts.py`,
  `src/punt_lux/display/point_size.py`
- **Builds on:** [ADR-0005](0005-cell-geometry-from-glyph-advance.md) (the cell
  comes from the glyph's advance), DES-020 as DES-127 narrows it (Lux bundles
  OFL text fonts; emoji, mathematics and East Asian scripts stay on system
  fonts)
- **Amends:** ADR-0005 (the font is no longer Inconsolata, and the terminal does
  not follow the interface zoom), DES-127 (the terminal's size)

## Context

The terminal drew in Inconsolata Medium, the one monospace face inside
imgui-bundle. It has no bold or italic: bold was drawn twice, 0.6 px apart, and
italic was not drawn. The size was 15.4 px on every platform and grew and
shrank with the interface zoom.

ImGui's font size is not the size other programs mean. It is the height of a
line, ascent plus descent; points name the em, the unit a face is drawn in. A
line of JetBrains Mono is 1.32 em, so asking ImGui for 13 px gives a 10 px em:
text about a quarter smaller than the same 13 in Ghostty.

## Decision

- **Bundle JetBrains Mono 2.304** in four faces (Regular, Bold, Italic, Bold
  Italic), under the SIL Open Font License, with the licence beside them. Bold
  and italic text use the real faces.
- **State sizes in points.** `PointSize` holds each kind of text's points and
  turns them into pixels: 72 per inch on macOS, 96 on Linux. The terminal is
  Ghostty's default, 13 pt on macOS (13 px) and 12 pt on Linux (16 px).
- **Ask ImGui for the em times 1.32**, the line height of the faces. A cell is
  then 8 by 17 px on macOS.
- **Divide the interface zoom out** where the font is put on, so the terminal
  keeps its size. The desktop's scale still applies.
- **Keep the system fallback faces, merged into all four**, sized by their em so
  that they match the text beside them. Their bytes are read once and shared:
  the macOS files are 298 MB, which four copies would multiply. They have no
  bold here, so FreeType thickens them for the two bold faces.

- **Fit a letter by its advance, a symbol by its ink.** A slanted letter that
  advances one cell keeps its size, though its ink may lean past the edge: one
  smaller letter in a word shows. A symbol whose ink is wider than its cell is
  still shrunk to it. One that advances one cell may pass the edge by one device
  pixel: an em dash is as wide as the cell, and its ink is measured in whole
  pixels.

A dense Linux screen needs nothing more. hello_imgui documents that it sets
`style.font_scale_dpi` to the screen's pixels per inch over 96, and ImGui
multiplies every font by it. Run with that factor forced to 2, the 8 by 17 cell
became 16 by 34. This has not been run on a Linux screen. On macOS the factor is
1 and the framebuffer is denser instead, which ImGui rasterizes for.

## Consequences

- The four faces add 1.1 MB to the package before compression.
- A terminal looks the same whatever fonts a machine has, except for the
  characters JetBrains Mono lacks.
- Chinese, Japanese and Korean characters fit their two cells.
- Zooming the interface no longer changes the terminal's rows and columns. There
  is no size control for the terminal yet.
- A new version of the faces must keep the 1.32 line height or change the
  constant; a test reads it from the files.

## Alternatives considered

- **Use the user's installed monospace font:** it differs by machine and may be
  missing. Choosing one can be added later.
- **Thicken and slant one face:** FreeType can do both, but the drawn faces are
  clearer at 13 px.
- **Merge the fallbacks into the regular face only:** a symbol inside bold text
  would have to be cut out and drawn in another face.
- **Follow the interface zoom:** the terminal would no longer match Ghostty, and
  every zoom step would resize every program.
