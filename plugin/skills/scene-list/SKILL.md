---
name: scene-list
description: >
  Show a list in the Lux window that the user can search as they type: a table
  with a live search box, optional filter dropdowns and a detail panel. Use only
  when the user asks to show, display or browse something in Lux or on the
  screen as a searchable list, for example "show me a searchable list of the
  files in Lux" or "put the issues in a list I can filter". Do not use it for a
  plain request to list files or items in the terminal.
allowed-tools:
  - mcp__plugin_lux_lux__scene_table
  - mcp__plugin_lux-dev_lux__scene_table
  - mcp__lux__scene_table
---

# /lux:scene-list — A List You Search as You Type

Show a list with the `scene_table` tool. Its search box filters the rows as the user types, about a tenth of a second after the last key, with no Enter. The Hub does the filtering.

## Phase 1: Gather the Items

Determine what to list from `$ARGUMENTS` and the conversation. Read the items from the file, command output or API the user named. If the request is vague ("list stuff"), ask what to list.

You need:

- **Rows** — one list entry per row.
- **Columns** — 1 to 5 field names. A plain list is one column; add columns for the fields worth scanning (name, status, date).
- **A key** — each row's key must be unique and non-empty. The first column is the key by default. When its values repeat (two files named `index.py`, two people named Sam), pass `key_column` naming an ID column that is unique for every row, adding one when the data has none. `scene_table` rejects the call with `duplicate key value '<k>'` or `row N has an empty key value`, so key on an ID column.

## Phase 2: Pick the Filters

Always pass a `search` filter. Name every column the user would type against in `column`, as a list of 0-based integer column indices (`[0, 1]` for the first two columns); a column name is rejected with an error:

```python
{"type": "search", "column": [0, 1], "hint": "Type to filter..."}
```

Add a `combo` filter only for a categorical column with a handful of values, where `items` starts with "All":

```python
{"type": "combo", "column": 2, "items": ["All", "open", "closed"], "label": "Status"}
```

## Phase 3: Show the List

Call `scene_table` once. It shows the scene itself; do not follow it with `scene_show`. Pass `detail` when a row has more to say than its columns do; `detail.rows` and `detail.body` each hold one entry per table row, in the same order as `rows`.

```python
scene_table(
    scene_id="list",
    title="Repo Files",
    columns=["File", "Lines"],
    rows=[
        ["display/render_loop.py", "1210"],
        ["display/idle_screen.py", "88"],
        ["hub/display_link.py", "240"],
        ["hub/clients.py", "415"],
    ],
    filters=[{"type": "search", "column": [0], "hint": "Type to filter..."}],
)
```

Typing `display` leaves the first two rows; deleting the text brings all four back.

When the first column repeats, key the rows on an ID column:

```python
scene_table(
    scene_id="list",
    title="People",
    columns=["Name", "Team", "ID"],
    rows=[["Sam", "Hub", "u1"], ["Sam", "Display", "u2"]],
    key_column="ID",
    filters=[{"type": "search", "column": [0, 1], "hint": "Type to filter..."}],
)
```

`scene_table` returns `shown:<scene_id>` once the Hub accepts the scene, and raises an error when it does not.

## Phase 4: Tell the User

- Type in the search box; the list narrows as you type.
- Click a row to see its detail, when a `detail` was given.

## Phase 5: Refresh (Optional)

Nothing refreshes by itself. When the user asks, re-read the items and call `scene_table` again with the same `scene_id`, which replaces the scene.

For a long data set with several filters and a detail panel, use `/lux:scene-data-explorer`.
