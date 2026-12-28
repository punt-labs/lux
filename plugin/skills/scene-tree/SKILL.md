---
name: scene-tree
description: >
  Show hierarchical data as a tree in the Lux window where branches can start
  open, nodes carry colour, and a click on a node reaches the agent. Use when
  the user asks for a "tree", "test tree", "test results by suite", "outline",
  "hierarchy", "file tree", "directory structure", or wants to pick a node and
  have the agent act on it. Failed branches open and red make failures visible.
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__lux__scene_update
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__lux__scene_show
  - mcp__plugin_lux_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__lux__topic_subscribe
  - mcp__plugin_lux_lux__topic_recv
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__lux__topic_recv
---

# /lux:scene-tree — Interactive Tree

Show a hierarchy with a `tree` element. Each node has a stable id, an optional colour, and an `open` flag. A click on a node's label selects it and tells you which node it was; opening a branch can tell you too.

## Phase 1: Identify the Hierarchy

Take the data from `$ARGUMENTS` and the conversation: test results by suite, a directory listing, an outline. If it is vague, ask which data to show.

Give every node you may want to hear about a **stable `id`**: a path (`tests/test_a.py::test_x`), never a position. A node without an `id` cannot be selected.

## Phase 2: Decide What Starts Open and What Is Coloured

- Set `"open": true` on every branch that contains something the user must see first. For test results, that is every branch with a failure. Branches with only passes stay closed.
- Set `"color"` on the nodes that carry meaning. For test results: `"#E5484D"` for a failure, `"#30A46C"` for a pass. A node without `color` uses the theme's. A malformed colour is rejected, so use `#RRGGBB` or `#RRGGBBAA`.
- The Hub owns each branch's open state. The Display shows what the Hub holds; when the user opens or closes a branch, the Display tells the Hub, which records it. An update that sends `open: false` closes a branch, so to keep what the user opened, copy the `open` values from `scene_inspect` into the nodes you send.
- A node without an `id` cannot be reported to you, and the user's toggling of it is local to the display.

## Phase 3: Show the Tree and Listen for Clicks

Subscribe first, so no click is missed. Pick one topic name for the tree, then show the scene.

```python
topic_subscribe(topic="suite.pick")

scene_show(
    scene_id="test-tree",
    title="Test suite",
    elements=[
        {
            "kind": "tree",
            "id": "suite",
            "label": "tests",
            "selection_mode": "single",
            "handlers": [{"event": "node_selected", "publish": ["suite.pick"]}],
            "nodes": [
                {
                    "label": "test_wire (1 failed)",
                    "id": "test_wire",
                    "open": True,
                    "color": "#E5484D",
                    "children": [
                        {
                            "label": "test_roundtrip",
                            "id": "test_wire::roundtrip",
                            "color": "#30A46C",
                        },
                        {
                            "label": "test_bad_input",
                            "id": "test_wire::bad_input",
                            "color": "#E5484D",
                        },
                    ],
                },
                {
                    "label": "test_hub (all passed)",
                    "id": "test_hub",
                    "children": [
                        {
                            "label": "test_start",
                            "id": "test_hub::start",
                            "color": "#30A46C",
                        },
                    ],
                },
            ],
        }
    ],
)
```

`selection_mode` is `"single"` so the clicked node stays highlighted. Selection modes alone send you nothing: only the `handlers` entry makes a node click publish to `suite.pick`. In `"multi"` mode a click still replaces the selection with the clicked node, because a click carries one node id and no modifier keys; only you can set several with `selected_node_ids`.

For a long tree, add `"filter": true`. A box above the tree then lists the items whose path contains every word the user types; Enter selects the first. To put the tree beside its detail with a divider the user can drag, use a `columns` group with a `split_ratio` (see `/lux:elements`).

No two nodes may share an `id`, in any tree: the Hub records each branch's open state by id. Every node needs an `id` only when the tree is selectable or has a handler. A repeated id, or a missing one where it is needed, is reported when the scene is shown.

To also hear when the user opens a folder, add `{"event": "node_toggled", "publish": ["suite.folder"]}` to `handlers` and subscribe to `suite.folder`. That is how you load a folder's children on demand.

Only a node with at least one child has an arrow, so only it can send `node_toggled`. A folder shown with empty `children` is a leaf: the user has nothing to open. Show an unloaded folder with one placeholder child that has its own unique `id`, for example `{"label": "loading…", "id": "test_hub/.loading"}`. When `node_toggled` arrives with `"open": true`, patch the folder's `nodes` entry to replace the placeholder with the real children, and set the folder's `open` to `true` in the same patch so it stays open. A folder that turns out to be empty after loading becomes a leaf, as it should.

## Phase 4: Receive a Click

`topic_recv()` returns at once. Call it again after the user acts. It returns `none` when nothing is waiting, or one event as `event:<topic>:<json>`, for example:

```text
event:suite.pick:{"kind": "node_selected", "scene_id": "test-tree", "element_id": "suite", "node_id": "test_wire::bad_input"}
event:suite.folder:{"kind": "node_toggled", "scene_id": "test-tree", "element_id": "suite", "node_id": "test_hub", "open": true}
```

`node_id` is the `id` you gave the node. Act on it: open the file, show the failure output, run that test. A click on a branch's arrow sends a `node_toggled` event (if you declared it) and no `node_selected`; a click on its label selects it.

## Phase 5: Update

Nothing refreshes by itself. To change the tree, call `scene_update` with a `nodes` patch, not `scene_show`:

```python
scene_update(
    scene_id="test-tree",
    patches=[{"id": "suite", "set": {"nodes": [...]}}],
)
```

The Hub keeps the selection when the selected node still exists. Each node's `open` is whatever you send, so copy the values you want to keep from `scene_inspect`. Calling `scene_show` again with the same `scene_id` replaces the whole scene and drops the selection.
