# ADR-0003: Rebuild only dirty rows, decoding each row in bulk with numpy

- **Status:** SHIPPED (`src/punt_lux/display/terminal/row_builder.py`)
- **Date:** 2026-11-15
- **Evidence:** `src/punt_lux/display/terminal/row_builder.py`,
  `render_state.py`

## Context

Python draws the terminal every frame, so the cost per frame decides whether
this works at all. The straightforward reader (as in tilix2) walks each row
cell by cell, with several FFI calls per cell. On a 200×60 grid that costs
milliseconds per full redraw, which is a large share of a 16 ms frame.

## Decision

1. **Dirty rows only.** Ghostty's render state marks which rows changed.
   `RenderState.update()` rebuilds only those into cached `Row`s (text runs
   plus background spans). An idle terminal costs a few calls per frame.
2. **One FFI call per row.** `GHOSTTY_RENDER_STATE_ROW_DATA_CELLS_RAW` returns
   the whole row as packed 64-bit cells. numpy extracts every cell's code
   point, style id, wide flag and content tag in one pass.
3. **Plain rows** (no styles, wide cells or grapheme clusters; most shell
   output) become one run with no further calls.
4. **Mixed rows** are split at style changes and special cells. Per-cell calls
   remain only for:
   - the first cell of each style (cached per row; style ids are page-local)
   - grapheme clusters and wide cells
   - background-only cells
5. **Bit positions come from the library's manifest** (`cell_layout.py`), as
   libghostty-vt requires; they aren't ABI-stable.

## Consequences

- A full redraw of normal content at 200×60 costs about a millisecond of Python
  time, roughly a tenth of the per-cell reader's. An idle frame costs a few
  calls.
- **Correctness:** the bulk reader paints the same grids as the per-cell reader
  on CJK, emoji, ZWJ sequences and 24-bit colour.
- numpy is required; it is already in Lux's `display` extra.
- **Worst case is slow:** when every cell has a different style (a 24-bit
  gradient), a full rebuild is several times the cost of normal content. Fix if
  needed: cache styles by value across rows, or move `_build_mixed` into C.

## Alternatives considered

- **Per-cell reads (tilix2):** correct, but several times slower.
- **A C/Cython row builder:** would also fix the worst case, but adds a build
  step (ADR-0002). Deferred until a real workload needs it.
- **Redraw everything every frame (pyte widget):** that widget pays a full
  redraw per frame even when nothing changes.
