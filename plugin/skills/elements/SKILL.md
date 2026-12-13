---
name: elements
description: >
  Reference for the Lux scene tools: every element kind and its fields, layout
  containers, frame options and frame ending, the scene_update patch syntax,
  and the scene_table filter and detail shapes. Load it before calling
  scene_show, scene_update, scene_table or frame_end when you need an element's
  fields, a container's children, a frame option, or a patch shape.
---

# /lux:elements — Scene Tool Reference

The `scene_show`, `scene_update`, `scene_table` and `frame_end` tool descriptions
are short on purpose. This is the reference they point to.

## scene_show

`scene_show(scene_id, elements, ...)` creates or replaces the caller's scene under
`scene_id`. Each element is a dict with a `kind` field (defaults to `"text"`).
It returns `"shown:<scene_id>"` when the Hub accepts the scene, before it is
drawn, and raises a tool error if the scene or frame request is invalid or the
write is denied.

`title` names the scene. `layout` is `"single"` (default), `"rows"`, `"columns"`
or `"grid"`.

### Display elements

```text
Text:         {"kind": "text", "id": "t1", "content": "Hello",
               "color": "#FF3333", "style": "heading"}
Button:       {"kind": "button", "id": "b1", "label": "Click me"}
Image:        {"kind": "image", "id": "i1", "path": "/path/to/img.png"}
Separator:    {"kind": "separator"}
```

### Interactive elements

These change state in the displayed scene.

```text
Slider:       {"kind": "slider", "id": "sl1", "label": "Vol"}
Checkbox:     {"kind": "checkbox", "id": "cb1", "label": "On"}
Combo:        {"kind": "combo", "id": "co1", "items": ["A","B"]}
Input text:   {"kind": "input_text", "id": "it1", "label": "Name"}
Radio:        {"kind": "radio", "id": "r1", "items": ["A","B"]}
Color picker: {"kind": "color_picker", "id": "cp1", "label": "Bg"}
```

### List elements

```text
Selectable:   {"kind": "selectable", "id": "s1", "label": "Item"}
Tree:         {"kind": "tree", "id": "tr1", "label": "Files",
               "nodes": [{"label": "src", "children": [
                 {"label": "main.py"}]}]}
```

### Data elements

```text
Table:        {"kind": "table", "id": "tbl1",
               "columns": ["Name", "Score"],
               "rows": [["Alice", 95], ["Bob", 87]],
               "flags": ["borders", "row_bg"]}
Plot:         {"kind": "plot", "id": "p1", "title": "Trend",
               "x_label": "Time", "y_label": "Value",
               "series": [{"label": "y", "type": "line",
                 "x": [1,2,3], "y": [10,20,15]}]}
```

Plot series types are `"line"` (trends), `"bar"` (comparisons) and `"scatter"`
(correlations). Several series on one plot compare values.

### Status elements

```text
Progress:     {"kind": "progress", "id": "pg1", "fraction": 0.73}
Spinner:      {"kind": "spinner", "id": "sp1", "label": "Loading..."}
```

### Rich text

```text
Markdown:     {"kind": "markdown", "id": "md1", "content": "# Title\n**bold**"}
```

### Canvas element

```text
Draw:         {"kind": "draw", "id": "d1", "commands": [...]}
```

### Layout containers

Containers nest other elements as children.

```text
Group:        {"kind": "group", "id": "g1", "layout": "columns",
               "children": [{"kind": "text", ...}, ...]}
Tab bar:      {"kind": "tab_bar", "id": "tb1",
               "tabs": [{"label": "Tab 1", "children": [...]}, ...]}
Collapsing:   {"kind": "collapsing_header", "id": "ch1", "label": "Details",
               "default_open": true, "children": [...]}
Window:       {"kind": "window", "id": "w1", "title": "Panel", "x": 50,
               "y": 50, "width": 300, "height": 200, "children": [...]}
```

All elements with an id support an optional `"tooltip"`, shown on hover.

### Frame sizing

- `frame_size`: `[width, height]` in pixels. An initial size hint, used on first
  use only.
- `frame_flags`: ImGui window flag keys, each true or false: `no_resize`,
  `no_collapse`, `auto_resize`, `no_title_bar`, `no_background`, `no_scrollbar`.
- `frame_layout`: how multiple scenes share the frame. `"tab"` shows one at a
  time through a tab bar (default); `"stack"` stacks them with collapsing headers.
- `frame_ttl_seconds`: a positive lifetime after which the Hub removes the frame
  and its scenes, unless a re-show refreshes it. Omit it for a frame that never
  expires.
- `frame_id` and `frame_title` name the target frame and its title. `frame_id`
  defaults to the scene id.

### Frame ending

One declaration per frame, fixed by its first show. A show into a frame that
declared differently is rejected, naming both declarations.

- `frame_lifetime`: `"detached"` (default) or `"owned"`. An owned show requires
  the calling connection to hold a listen leg, and is refused as `push_required`
  without one.
- `frame_end_action`: what the frame's close button does: `"hub_remove"`
  (default), `"owner"` or `"none"`. `"owner"` requires `frame_lifetime` `"owned"`.
  The button removes the frame's content for every value except `"none"`, which
  draws no button. For `"owner"` the Hub logs that the declared action was
  `"owner"`.

## scene_update

`scene_update(scene_id, patches)` changes elements of a shown scene without
replacing it. Each patch targets an element by id and either sets fields or
removes the element:

```text
{"id": "t1", "set": {"content": "Updated text"}}
{"id": "b1", "remove": true}
```

It returns `"shown:<scene_id>"` when the Hub accepts the update. If the scene is
inaccessible or any patch is invalid, the tool raises an error and the whole
batch is rejected: a rejected batch does not change the scene. Same-id sets in one
batch merge.

## scene_table

`scene_table(scene_id, columns, rows, ...)` is a convenience over `scene_show`:
the Hub composes a search box, status combos, the grid, and a selection-bound
detail panel from primitives. Filtering and detail binding run Hub-side, so a
selection hidden by a filter reappears when the filter is cleared. It returns
`"shown:<scene_id>"` once the Hub accepts the table, and raises a tool error if
the table configuration is invalid or submission is denied.

- `columns`: column headers, e.g. `["ID", "Title", "Status"]`.
- `rows`: table data. Each row is a list matching the column order.
- `filters`: built-in filter controls rendered above the table. Two types:

  ```text
  Search:  {"type": "search", "column": [0, 1],
            "hint": "Filter by ID or title..."}
  Combo:   {"type": "combo", "column": 2, "label": "Status",
            "items": ["All", "Open", "Closed"]}
  ```

  The first combo item should be `"All"` (no filter). Include only values that
  exist in the data. One to three filters is ideal.
- `detail`: the drill-down panel shown when a row is selected:

  ```text
  {"fields": ["ID", "Status", "Priority"],
   "rows": [["ISS-1", "Open", "P1"], ...],
   "body": ["Full description for row 1...", ...]}
  ```

  `detail.rows` **and** `detail.body` must both be parallel to `rows`: same count,
  same order. Each entry in `detail.body` is the expanded text for the
  corresponding row.
- `flags`: table flags (default `["borders", "row_bg"]`). Available: `"borders"`,
  `"row_bg"`, `"resizable"`, `"sortable"`, `"copy_id"` (copy the first column to
  the clipboard on row select).
- `key_column`: the column whose value is each row's stable id, as a column index
  or a column name (default `0`, the first column). Selection and detail address
  rows by this id, so it survives a reorder. Pick a column with unique,
  non-empty values.
- `table_id`: the identity of the composed table within the scene (default
  `"table"`). Set a distinct id for each table when a scene holds more than one,
  so their synthesized control ids do not collide.
- `title`: the window title.
- `frame`: the frame to show into, as one object. Omit it to frame the scene by
  its own id. Fields: `frame_id` (target frame for tab isolation, e.g.
  `"beads-lux"`), `frame_title` (display title, e.g. `"Beads: lux"`), `lifetime`
  (`"detached"`, default, or `"owned"`: tied to this session, needs a listen leg),
  `end_action` (what the close button does: `"hub_remove"`, default; `"owner"`,
  which also removes and needs lifetime `"owned"`; or `"none"`, no close button).
  One declaration per frame; a show that declares differently is rejected.

An issue explorer with search, a status filter, and detail:

```python
scene_table(
    scene_id="issues",
    columns=["ID", "Title", "Status", "Priority"],
    rows=[
        ["ISS-1", "Fix login timeout", "Open", "P1"],
        ["ISS-2", "Add dark mode", "In Progress", "P2"],
    ],
    filters=[
        {"type": "search", "column": [0, 1], "hint": "Filter by ID or title..."},
        {
            "type": "combo",
            "column": 2,
            "label": "Status",
            "items": ["All", "Open", "In Progress"],
        },
    ],
    detail={
        "fields": ["ID", "Status", "Priority", "Assignee"],
        "rows": [
            ["ISS-1", "Open", "P1", "alice"],
            ["ISS-2", "In Progress", "P2", "bob"],
        ],
        "body": [
            "Login flow times out after 30s on slow connections.",
            "Add system-wide dark mode toggle.",
        ],
    },
    title="Issue Explorer",
)
```

## frame_end

`frame_end(frame_id)` ends a frame as its close button does: it runs the frame's
declared end action. `frame_id` is your own name for a frame you showed, or a
frame's Hub id as `list_frames` shows it.

The result's `outcome` is `removed` when the Hub removed the frame's scenes, or
`owner_asked` when the end request was handed to the frame's owner. The owner
then ends the content and clears its scenes, so the frame may still be on screen
when the call returns. If the owner's connection drops while the request is
still pending, the Hub removes the content and keeps the end owed only if that
showing is still current.

Refusals:

- `invalid_request`: a blank name.
- `not_found`: an unknown frame.
- `rejected`: a frame declared `end_action: none`, or whose owner is already
  being asked.
- `provider_unavailable`: the owner is busy. Retryable; call again.
- `fault`: the request could not be sent.
