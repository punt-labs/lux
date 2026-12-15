---
name: tree
description: >
  Show hierarchical data as a tree in the Lux window where branches can start
  open, nodes carry colour, and a click on a node reaches the agent. Use when
  the user asks for a "tree", "test tree", "test results by suite", "outline",
  "hierarchy", "file tree", "directory structure", or wants to pick a node and
  have the agent act on it. Failed branches open and red make failures visible.
allowed-tools:
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__lux__scene_show
  - mcp__plugin_lux_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__lux__topic_subscribe
  - mcp__plugin_lux_lux__topic_recv
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__lux__topic_recv
---

# /lux:tree — Interactive Tree

Show a hierarchy with a `tree` element. Each node has a stable id, an optional colour, and a flag that starts it open. A click on a node's label selects it and tells you which node it was.

## Phase 1: Identify the Hierarchy

Take the data from `$ARGUMENTS` and the conversation: test results by suite, a directory listing, an outline. If it is vague, ask which data to show.

Give every node you may want to hear about a **stable `id`**: a path (`tests/test_a.py::test_x`), never a position. A node without an `id` cannot be selected.

## Phase 2: Decide What Starts Open and What Is Coloured

- Set `"open": true` on every branch that contains something the user must see first. For test results, that is every branch with a failure. Branches with only passes stay closed.
- Set `"color"` on the nodes that carry meaning. For test results: `"#E5484D"` for a failure, `"#30A46C"` for a pass. A node without `color` uses the theme's.
- `open` is applied once, when the node first appears. The user can then close it, and a later `scene_show` with the same `scene_id` does not reopen it.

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

`selection_mode` is `"single"` so the clicked node stays highlighted. The `handlers` entry makes a node click publish to `suite.pick`.

## Phase 4: Receive a Click

Call `topic_recv()` when you want to know what the user picked. Each click is one event:

```json
{"kind": "node_selected", "scene_id": "test-tree", "element_id": "suite", "node_id": "test_wire::bad_input"}
```

`node_id` is the `id` you gave the node. Act on it: open the file, show the failure output, run that test. A click on a branch's arrow only opens or closes it and sends nothing; a click on its label selects it.

## Phase 5: Update

Nothing refreshes by itself. To change the tree, call `scene_show` again with the same `scene_id` and the new nodes. The Hub keeps the selection if the selected node still exists, and the user's open and closed branches stay as they left them.
