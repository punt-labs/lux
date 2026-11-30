---
name: scene.dashboard
description: >
  Display a dashboard in the Lux window with charts and a summary table. Use
  when the user asks to "show a dashboard", "display metrics", "visualize
  status", "show KPIs", "monitor progress", or wants a visual overview of
  data. Also triggered by "build a dashboard", "metric cards", or "status
  overview".
allowed-tools:
  - mcp__plugin_lux_lux__scene_dashboard
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux-dev_lux__scene_dashboard
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__lux__scene_dashboard
  - mcp__lux__scene_update
---

# /lux:scene.dashboard — Visual Dashboard Composer

Compose a dashboard in the Lux window with the `scene_dashboard` tool: charts in the middle and a summary table at the bottom. Adapt to the data; include only the sections it supports.

## Phase 1: Gather Data

Determine what to display from `$ARGUMENTS` and the conversation:

- If the user specified data (e.g., "show a dashboard of test results"), use it directly
- If the user pointed to a file or command output, read and parse that first
- If vague ("show me a dashboard"), ask what matters — don't guess

You need at least one of:

- Time series or categorical data (for charts)
- Tabular data (rows and columns)

## Phase 2: Call scene_dashboard

Call `scene_dashboard` with a descriptive `scene_id` (e.g., `"test-dashboard"`) and any of:

- **`charts`** — a list of plot configs. Give each an `id` so you can patch it later. Series types: `line` (trends), `bar` (comparisons), `scatter` (correlations). Several series on one plot compare values.
- **`table_columns`** and **`table_rows`** — the summary table. Keep to 3-6 columns.
- **`title`** — the window title.
- **`frame`** — optional frame placement, as described on `scene_table`.

Leave `metrics` out. The metric row is a group laid out in columns, and the window currently draws only its first card. Put key numbers in the summary table instead.

```json
{
  "scene_id": "test-dashboard",
  "title": "Project Status",
  "charts": [
    {
      "id": "trend",
      "title": "Test Results (last 7 days)",
      "x_label": "Day", "y_label": "Count",
      "series": [
        {"label": "Passing", "type": "line", "x": [1,2,3,4,5,6,7], "y": [130,135,138,140,139,141,142]},
        {"label": "Failing", "type": "line", "x": [1,2,3,4,5,6,7], "y": [20,15,12,10,11,9,8]}
      ]
    }
  ],
  "table_columns": ["Test Suite", "Pass", "Fail", "Skip", "Time"],
  "table_rows": [
    ["unit", 95, 3, 2, "0.8s"],
    ["integration", 38, 4, 1, "1.2s"],
    ["e2e", 9, 1, 0, "0.3s"]
  ]
}
```

`scene_dashboard` returns `shown:<scene_id>` once the Hub accepts the scene, and raises an error when it does not.

## Phase 3: Refresh (Optional)

Nothing refreshes by itself. When the user asks to refresh, re-read the data and patch the scene with `scene_update` rather than re-sending it. The summary table's id is `dashboard-table`; a chart's id is the one you gave it (`chart-0`, `chart-1`, … by position when you gave none):

```json
{
  "scene_id": "test-dashboard",
  "patches": [
    {"id": "dashboard-table", "set": {"rows": [["unit", 96, 2, 2, "0.8s"]]}},
    {"id": "trend", "set": {"series": [{"label": "Passing", "type": "line", "x": [1,2,3], "y": [140,141,143]}]}}
  ]
}
```
