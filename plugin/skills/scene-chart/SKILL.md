---
name: scene-chart
description: >
  Draw a chart in the Lux window: a line, scatter or bar chart, with category
  labels, whole-number ticks and padded axes, either static (a fixed picture)
  or interactive (pan and zoom). Use when the user asks to "chart this",
  "plot the results", "graph the counts", "show a bar chart", "compare these
  numbers", "visualize the trend", or wants a figure for data.
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__lux__scene_show
---

# /lux:scene-chart — Charts

Show a chart with `scene_show` and one `plot` element. Load `/lux:elements` for
every field of the element; this skill says which ones to set and when.

## Phase 1: Pick the chart type

| The data is | Series `type` | Axis settings |
|---|---|---|
| A value per named group (tests per suite, errors per module) | `bar` | `x_axis.categories` = the group names |
| A value over time or order | `line` | `y_axis.integer_ticks` when y is a count |
| Two measurements per item | `scatter` | none |

A bar series needs only `y`; its `x` defaults to 0, 1, 2... which are the
category slots. The number of categories must equal `len(y)`. An explicit `x`
holds 0-based slot indices (whole numbers from 0 to the category count minus
one), never 1-based; a longer series, or an `x` outside the slots, is rejected.
On a categorical `y_axis` the same rule applies to `y` instead.
Only a bar series may omit `x`; a line or scatter series without `x` is
rejected.

A plot takes at most one bar series: `show` and `update` reject a second one,
naming it. Put a comparison in separate bar charts, or in line series.

Name bars with `x_axis.categories`; `y_axis.categories` on a bar chart is
rejected.

## Phase 2: Pick static or interactive

Set `interaction` on the plot.

- `"static"` is a fixed picture. Drag, scroll, box-select and the right-click
  menu do nothing, and the axes cannot move. Use it for a summary the user
  reads: a status report, counts, a result of a run, anything with a handful of
  bars or points. **This is the default choice for a report.**
- `"interactive"` (the default) lets the user drag to pan, scroll to zoom,
  double-click to fit and right-click for axis options. Use it when the user
  will explore: dense time series, thousands of points, a scatter to inspect.
  When you update the data, the view follows the new range unless the viewer
  has panned or zoomed; a view they moved keeps their position.

When unsure, use `"static"` for a few labelled bars and `"interactive"` for
anything the user must zoom into to read.

## Phase 3: Make the axes honest

- Counts are whole numbers: set `y_axis.integer_ticks` to `true` so the axis never
  shows 2.5 tests. The data on that axis must be whole numbers; fractional
  values with `integer_ticks` are rejected, naming the series. The ticks sit on
  whole numbers in round steps (1, 2 or 5 times a power of ten, such as 0, 100,
  200). An interactive chart re-ticks the range the viewer has zoomed to, one
  frame behind the zoom; a zoom that holds no whole number shows no ticks.
- Named groups: set `x_axis.categories`, in the order of the bars. A category
  axis is fixed to its declared slots, so a viewer cannot pan, zoom or fit it
  away from an unused name; the value axis stays movable.
- Bar charts start the value axis at exactly 0 (or end it at 0 for all-negative
  bars); line and scatter charts pad both sides.
- `padding` is the fraction of the data range left clear on each side
  (default `0.05`), so a line never touches the frame. Raise it for a looser
  chart. `padding: 0` on an axis whose values are all equal is rejected: it
  leaves the axis no range.
- The legend is shown when any series has a `label`, including a plot with one
  named series. It sits to the right of the plot, outside the data area, so it
  never covers a series. Leave every `label` empty to hide it. A static chart's legend
  entries do not toggle their series.
- An axis object accepts only `categories`, `integer_ticks` and `padding`; any
  other key, or a `NaN` or infinite value, is rejected.
- Always set `x_label` and `y_label` with units, and a `title`.

## Examples

A static bar chart of counts per suite:

```json
{"kind": "plot", "id": "tests", "title": "Tests per suite",
 "x_label": "Suite", "y_label": "Tests", "interaction": "static",
 "x_axis": {"categories": ["unit", "integration", "e2e"]},
 "y_axis": {"integer_ticks": true},
 "series": [{"label": "tests", "type": "bar", "y": [412, 58, 9]}]}
```

An interactive line chart with two series:

```json
{"kind": "plot", "id": "latency", "title": "Latency", "x_label": "Run",
 "y_label": "ms", "height": 320,
 "series": [
   {"label": "p50", "type": "line", "x": [1, 2, 3, 4], "y": [12, 14, 13, 11]},
   {"label": "p99", "type": "line", "x": [1, 2, 3, 4], "y": [40, 55, 47, 39]}]}
```
