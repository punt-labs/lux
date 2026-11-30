---
name: scene.data-explorer
description: >
  Display a data explorer in the Lux window with a filterable table, search
  box, and detail panel. Use when the user asks to "explore data", "browse
  results", "filter a table", "search through records", "show me the data", or
  wants to navigate tabular data. Also triggered by "data viewer", "record
  browser", "filterable table", or "drill into the data".
allowed-tools:
  - mcp__plugin_lux_lux__scene_table
  - mcp__plugin_lux-dev_lux__scene_table
  - mcp__lux__scene_table
---

# /lux:scene.data-explorer — Data Explorer

Show tabular data with the `scene_table` tool. It builds a search box and combo filters above a table, with a detail panel for the selected row below it. The user filters and drills in; the Hub does the work.

## Phase 1: Identify the Data

Determine what to explore from `$ARGUMENTS` and the conversation:

- If the user specified a data source (e.g., "explore the test results"), read and parse it
- If the user pointed to a file, command output, or API response, extract rows and columns
- If vague ("let me explore the data"), ask which data set — don't guess

You need:

- **Rows** — a list of records
- **Columns** — field names for the headers (3-6 columns is the sweet spot; more than 8 becomes unreadable)

## Phase 2: Design the Filters

Pass a `filters` list to `scene_table`. Two types exist:

| Data pattern | Filter type | Config |
|-------------|------------|--------|
| Free-text search (name, title, description) | `search` | `column: [0, 1]` — which columns to search |
| Categorical field (status, type, category) | `combo` | `column: 2, items: ["All", "open", "closed"]` |

Rules:

- 1-3 filters is ideal.
- Include a text search if the data has a name, title, or description field.
- Include only values that exist in the data as combo items.
- The first combo item is "All" (no filter).

The Hub applies the filters, so the table shows exactly the rows that match. A selection hidden by a filter reappears when the filter is cleared. Numeric ranges and cross-field filters are not available; to offer one, re-read the data and call `scene_table` again with the narrowed rows.

## Phase 3: Show the Table

Call `scene_table` once. It shows the scene itself; do not follow it with `scene_show`. Pass `detail` for the drill-down panel: `detail.rows` and `detail.body` each hold one entry per table row, in the same order as `rows`.

The layout is always a top/bottom split: the table on top, the detail panel in the bottom pane, with a draggable divider. Without `detail` the table fills the window. `scene_table` takes no extra elements, such as buttons.

```python
scene_table(
    scene_id="data-explorer",
    title="Issue Explorer",
    columns=["ID", "Title", "Status", "Priority", "Assignee"],
    rows=[
        ["ISS-001", "Fix login timeout", "Open", "P1", "alice"],
        ["ISS-002", "Add dark mode", "In Progress", "P2", "bob"],
        ["ISS-003", "Update API docs", "Open", "P3", "carol"],
        ["ISS-004", "Memory leak in worker", "Open", "P0", "alice"],
        ["ISS-005", "Refactor auth module", "Closed", "P2", "bob"],
    ],
    filters=[
        {"type": "search", "column": [0, 1], "hint": "Filter by ID or title..."},
        {
            "type": "combo",
            "column": 2,
            "items": ["All", "Open", "In Progress", "Closed"],
            "label": "Status",
        },
        {
            "type": "combo",
            "column": 3,
            "items": ["All", "P0", "P1", "P2", "P3"],
            "label": "Priority",
        },
    ],
    detail={
        "fields": ["ID", "Status", "Priority", "Assignee", "Created"],
        "rows": [
            ["ISS-001", "Open", "P1", "alice", "2026-03-01"],
            ["ISS-002", "In Progress", "P2", "bob", "2026-03-02"],
            ["ISS-003", "Open", "P3", "carol", "2026-03-03"],
            ["ISS-004", "Open", "P0", "alice", "2026-03-04"],
            ["ISS-005", "Closed", "P2", "bob", "2026-03-05"],
        ],
        "body": [
            "The login flow times out after 30s on slow connections...",
            "Add system-wide dark mode toggle with persistent preference.",
            "API docs are outdated after the v2 migration.",
            "Worker process leaks ~10MB/hour under sustained load.",
            "Auth module has accumulated tech debt — extract into clean service.",
        ],
    },
)
```

`scene_table` returns `shown:<scene_id>` once the Hub accepts the scene, and raises an error when it does not.

Adaptations:

- **No categorical fields**: use only the text search.
- **Large data sets**: the table scrolls natively; no pager is needed.
- **Hierarchical data**: use a `tree` element through `scene_show` instead.

## Phase 4: Tell the User

- The search box and filter dropdowns narrow the table
- Click any row to see its full details in the bottom pane
- A selection hidden by a filter reappears when the filter is cleared

## Phase 5: Refresh (Optional)

Nothing refreshes by itself. When the user asks, re-read the data and call `scene_table` again with the same `scene_id`, which replaces the scene.
