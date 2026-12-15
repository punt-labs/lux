---
name: dashboard
description: >
  Display a dashboard in the Lux window: a row of metric cards, a chart and a
  table in one scene. Use when the user asks for a "dashboard", "metrics
  overview", "status board", "KPI view", "summary screen", or wants several
  numbers, a chart and a table side by side. Also triggered by "show me the
  numbers" or "overview of the project".
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__lux__scene_show
---

# /lux:dashboard — Metrics, Chart and Table in One Scene

Build the dashboard with `scene_show`. There is no dashboard tool: a dashboard is a vertical stack of a metrics row, a chart and a table. Load `/lux:elements` if you need a field this skill does not list.

## Phase 1: Gather the Numbers

Determine what to show from `$ARGUMENTS` and the conversation. If the user was vague ("make me a dashboard"), ask which data; do not invent values.

You need:

- **Metrics** — 2 to 4 labelled values
- **A chart** — one series of x and y numbers, optional
- **A table** — column names and rows, optional

## Phase 2: Build the Elements

A metric card is a `rows` group holding a label and a value. Put the cards as the children of one `columns` group: each child gets an equal-width column of its own.

```text
Metrics row:  {"kind": "group", "id": "metrics", "layout": "columns",
               "children": [<card>, <card>, <card>]}
Card:         {"kind": "group", "id": "card-open", "layout": "rows",
               "children": [
                 {"kind": "text", "id": "card-open-label",
                  "content": "Open issues", "color": "#AAAAAA"},
                 {"kind": "text", "id": "card-open-value",
                  "content": "42", "color": "#4FC3F7"}]}
```

Rules:

- Every element needs an explicit `kind` and a unique `id`, the separator included.
- Use 2 to 4 cards. Each takes an equal share of the window width, and a value wider than its column is cut off, so keep values short ("42", "97.5%", "3.2s") and put units in the label.
- The value is plain text in a colour. Larger type for the value needs a font-size choice that does not exist yet (PL-694).
- To put two charts side by side, use a `columns` group with two `plot` children. A `columns` group works for any side-by-side layout of at most 32 children.
- Size the frame for the content. A plot is 300 px tall by default, and the table takes only the height left under the metrics and the plot, so a frame that is too short shows the table as a thin strip. Set `frame_size` and a smaller plot `height` so the table has room for its rows, about 24 px per row plus its header. The example below fits five rows.
- Put the table last.

## Phase 3: Show It

Call `scene_show` once, listing the metrics row, the chart and the table in that order. It returns `shown:<scene_id>` when the Hub accepts the scene.

```python
scene_show(
    scene_id="dashboard",
    title="Project Dashboard",
    frame_size=[900, 600],
    elements=[
        {
            "kind": "group",
            "id": "metrics",
            "layout": "columns",
            "children": [
                {
                    "kind": "group",
                    "id": "card-open",
                    "layout": "rows",
                    "children": [
                        {
                            "kind": "text",
                            "id": "card-open-label",
                            "content": "Open issues",
                            "color": "#AAAAAA",
                        },
                        {
                            "kind": "text",
                            "id": "card-open-value",
                            "content": "42",
                            "color": "#4FC3F7",
                        },
                    ],
                },
                {
                    "kind": "group",
                    "id": "card-closed",
                    "layout": "rows",
                    "children": [
                        {
                            "kind": "text",
                            "id": "card-closed-label",
                            "content": "Closed this week",
                            "color": "#AAAAAA",
                        },
                        {
                            "kind": "text",
                            "id": "card-closed-value",
                            "content": "17",
                            "color": "#4FC3F7",
                        },
                    ],
                },
                {
                    "kind": "group",
                    "id": "card-time",
                    "layout": "rows",
                    "children": [
                        {
                            "kind": "text",
                            "id": "card-time-label",
                            "content": "Median time to close",
                            "color": "#AAAAAA",
                        },
                        {
                            "kind": "text",
                            "id": "card-time-value",
                            "content": "3.2 days",
                            "color": "#4FC3F7",
                        },
                    ],
                },
            ],
        },
        {"kind": "separator", "id": "rule"},
        {
            "kind": "plot",
            "id": "trend",
            "title": "Issues closed per day",
            "x_label": "Day",
            "y_label": "Closed",
            "height": 220,
            "series": [
                {
                    "label": "closed",
                    "type": "line",
                    "x": [1, 2, 3, 4, 5],
                    "y": [2, 4, 3, 6, 5],
                },
            ],
        },
        {
            "kind": "table",
            "id": "recent",
            "columns": ["ID", "Title", "Status"],
            "rows": [
                ["ISS-1", "Fix login timeout", "Closed"],
                ["ISS-2", "Add dark mode", "Open"],
                ["ISS-3", "Update API docs", "Open"],
                ["ISS-4", "Memory leak in worker", "In Progress"],
                ["ISS-5", "Refactor auth module", "Closed"],
            ],
            "flags": ["borders", "row_bg"],
        },
    ],
)
```

If `scene_show` raises, read the error: it names the element and field that was rejected. Fix that element and call again.

## Phase 4: Tell the User

Say what the dashboard shows in one line: the metrics, the chart and the table. Do not repeat the numbers.

## Phase 5: Refresh (Optional)

Nothing refreshes by itself. When the user asks, re-read the data and call `scene_show` again with the same `scene_id`, which replaces the scene.
