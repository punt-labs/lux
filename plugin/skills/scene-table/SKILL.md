---
name: scene-table
description: >
  Show a plain data grid in the Lux window with scene_show: numbers aligned to
  the right, coloured text or cells, explicit column widths, sorting, resizing
  and row selection. Use when the user asks for "a table", "a grid", "a
  leaderboard", "right-align the numbers", "colour the failing rows", "highlight
  a cell", or "set the column widths". Given a scene id, a columns list and a
  rows list as JSON, it passes them straight to the scene_table tool, with
  optional filters and a detail panel. To design a searchable table from a
  request in words, use lux:scene-data-explorer.
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__lux__scene_show
  - mcp__lux__scene_update
  - mcp__plugin_lux_lux__scene_table
  - mcp__plugin_lux-dev_lux__scene_table
  - mcp__lux__scene_table
---

# /lux:scene-table — Data Grid

Show a `table` element with `scene_show`. The Display paints it; sorting,
resizing and selection happen in the window. For filters, a search box and a
detail panel, use `scene_table` (`/lux:scene-data-explorer`) instead.

## Pass-through: `/lux:scene-table <scene_id> <columns-json> <rows-json>`

When `$ARGUMENTS` is a scene id, a columns list (JSON) and a rows list (JSON),
with optional `key=value` pairs (`filters`, `detail`, `flags`, `key_column`,
`table_id`, `title`, `frame`, a JSON object with `frame_id`, `frame_title`,
`lifetime` and `end_action`), skip the phases below: call the `scene_table`
MCP tool with those values and report `"shown:<scene_id>"` on success. Filter
and detail shapes: see the `lux:elements` skill.

## Phase 1: Decide What the Grid Needs

From `$ARGUMENTS` and the conversation, settle:

- **Columns and rows.** Each row is a list in column order. A cell is a string,
  number, boolean or null.
- **Which columns are numbers.** Right-align them with `column_align`.
- **What deserves colour.** A status column, a failing value, a threshold. Use
  colour to mark meaning, not decoration.
- **Whether rows are selectable.** `selection_mode` is `none` (default),
  `single` or `multi`. A selectable table needs a `key_column`: the column whose
  value is each row's id, which must be unique and non-empty.

## Phase 2: Build the Element

```json
{
  "kind": "table",
  "id": "scores",
  "columns": ["Name", "Score", "Status"],
  "rows": [["Alice", 95, "pass"], ["Bob", 42, "fail"]],
  "flags": ["borders", "row_bg", "resizable", "sortable"],
  "key_column": "Name",
  "selection_mode": "single",
  "column_align": ["left", "right", "left"],
  "column_colors": ["", "", "#9AA5B1"],
  "cell_styles": [
    {"row_id": "Bob", "column": 1, "color": "#FF5555"},
    {"row_id": "Bob", "column": 2, "bg": "#5A1E1E"}
  ],
  "column_widths": [3, 1, 1]
}
```

| Field | Meaning |
|-------|---------|
| `flags` | Names to turn on: `borders`, `row_bg`, `resizable`, `sortable`, `copy_id`. Default `["borders", "row_bg"]`. |
| `column_align` | One `"left"`, `"right"` or `"center"` per column. A column past the end of the list is left-aligned. |
| `column_colors` | One text colour per column, `"#RRGGBB"` or `"#RRGGBBAA"`. `""` keeps the theme colour. |
| `cell_styles` | Per-cell overrides. Each entry names the cell by `row_id` (the row's `key_column` value) and `column` (a 0-based index), and sets `color` (text), `bg` (cell background), or both. A cell's own style wins over its column's. |
| `column_widths` | Relative width of each column (stretch weights, not pixels). Omit to size columns to their content. |
| `key_column` | A column index or a column name. Defaults to column 0. |
| `scroll_reserve_lines` | Text lines to leave free below the table, for a sibling element. Default 0. |

A table is as tall as its header plus its rows, with no empty body under the last row. A table too long for the space left in its frame scrolls instead; `scroll_reserve_lines` shortens that space. There is no height field.

Colours are hex strings. `row_id` is a row's `key_column` value as text, so a
cell style follows its row when the user sorts. Whenever `cell_styles` is set,
`key_column` must be a real column whose values are all different, because a style
names exactly one row; otherwise the Hub rejects the table, saying which `row_id`
matches several rows. A `row_id` must name a row when the styles are set, and every
`column` a column. After that, a style whose row is no longer shown (a search hides
it, or a refresh of `rows` drops it) stays on the table unpainted and paints again
when the row returns. `column_align`, `column_colors` and `column_widths` may not
list more entries than the table has columns.

## Phase 3: Show It

```python
scene_show(
    scene_id="scores",
    elements=[ ...the table element above... ],
    title="Scores",
)
```

Layout behaviour to expect:

- A table with only a few rows is as tall as its rows, with no empty space
  below, counting each line of a multi-line cell. A table with many rows fills
  the frame and scrolls, with the header row kept visible.
- Showing the same table again with different `column_widths` applies the new
  widths once, and keeps the user's sort and scroll. Showing it again with the
  same widths changes nothing, so widths the user dragged stay.
- Removing `column_widths` fits the columns to their content once. After that
  they stay where the user leaves them.
- Showing the table again with different column names, a different order, or a
  different number of columns resets the widths the user dragged, because the
  window cannot tell which dragged width belongs to which column. The user's
  sort stays on its column when that column is still there, and is dropped when
  it is not.

## Phase 4: Change It Later

Use `scene_update` to patch a table in place:

```python
scene_update(
    scene_id="scores",
    patches=[{"id": "scores", "set": {"rows": [...], "cell_styles": [...]}}],
)
```

`rows`, `columns`, `flags`, `column_align`, `column_colors` and `cell_styles`
can be patched. To change `column_widths`, show the table again with
`scene_show`.

Element fields, containers and the patch syntax are in `/lux:elements`.
