---
name: scene-files
description: >
  Build your own file tree with a preview panel in the Lux window, answering each
  click yourself. Use only when the user wants a tree you control, such as one
  that lists chosen files or shows your notes beside each, or when Files is not
  running. To open or browse a file or folder on disk, use files-open instead.
allowed-tools:
  - Read
  - Glob
  - Bash(ls:*)
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__lux__scene_show
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__lux__scene_update
  - mcp__plugin_lux_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__lux__topic_subscribe
  - mcp__plugin_lux_lux__topic_recv
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__lux__topic_recv
---

# /lux:scene-files — File Browser

To open or browse something on disk, use `/lux:files-open`: one call, and Files
answers the clicks. Use this skill for a tree you control yourself, or when Files
is not running.

Show a directory as a `tree` beside a preview panel. The Display never reads a
file: you list every folder and read every preview, and send them as scene
content. Opening a folder tells you which folder; you answer with its children.
Selecting a file tells you which file; you answer with its preview.

## Phase 1: Pick the Root

The root is `$ARGUMENTS`, else the current working directory. List it with
`ls -1Ap -- "<root>"` (folders end in `/`). Sort folders first, then files, each
alphabetically.

Give every node a stable `id`: its path relative to the root (`src/punt_lux`).
Never a position.

**Never paste a root or node id into shell text unquoted.** File and folder
names come from the disk, and a folder named `a b; echo pwned` would run a
command. Every path you pass to `ls` is one argument in double quotes, after
`--`, exactly as shown in this skill. A root or node id that contains a quote
(`"` or `'`), `$`, `` ` `` or `\` must not reach the shell at all: list that
folder with the Glob tool and read its files with the Read tool instead.

## Phase 2: Subscribe, Then Show the Root

Subscribe first so no event is missed. Then show the root listing. Each folder is
an **unloaded** node: `"children_state": "unloaded"`, with no `children`. Its
contents are not listed until the user opens it.

```python
topic_subscribe(topic="files.toggle")
topic_subscribe(topic="files.pick")

scene_show(
    scene_id="files",
    title="Files: <root>",
    elements=[
        {
            "kind": "group",
            "id": "browser",
            "layout": "columns",
            "children": [
                {
                    "kind": "tree",
                    "id": "tree",
                    "selection_mode": "single",
                    "handlers": [
                        {"event": "node_toggled", "publish": ["files.toggle"]},
                        {"event": "node_selected", "publish": ["files.pick"]},
                    ],
                    "nodes": [
                        {"label": "src", "id": "src", "children_state": "unloaded"},
                        {"label": "docs", "id": "docs", "children_state": "unloaded"},
                        {"label": "README.md", "id": "README.md"},
                    ],
                },
                {
                    "kind": "group",
                    "id": "preview_pane",
                    "layout": "rows",
                    "children": [
                        {
                            "kind": "text",
                            "id": "preview",
                            "content": "Select a file to preview it.",
                        }
                    ],
                },
            ],
        }
    ],
)
```

The preview sits in its own `rows` group so the two columns share the width
equally. A bare `text` beside the tree is sized to its content, and the divider
would move with every file you preview.

A folder with nothing in it still starts `unloaded`; you find that out when you
list it.

## Phase 3: Answer Events

Call `topic_recv()` to receive events. It returns `event:<topic>:<json>`, or
`none` when nothing is waiting. Each event is one of two kinds.

**A folder opened or closed** (`files.toggle`):

```text
event:files.toggle:{"kind": "node_toggled", "scene_id": "files", "element_id": "tree", "node_id": "src", "open": true}
```

Keep a set of the folders the user has open: add the folder when its event says
`open: true`, remove it when it says `open: false`. When `open` is true and the
folder is still unloaded, list it with `ls -1Ap -- "<root>/<node_id>"` and patch the
tree with that folder's children. A subfolder is again `unloaded`; a file is a
plain node. A patch replaces `nodes`, so send the whole tree. Keep every folder
you have already listed loaded, and keep `"open": true` on exactly the folders in
your open set (the folder you are answering and any other whose last event was
`open: true`), or the patch closes it. A folder whose last event was `open: false`
is sent without `open`, or the patch reopens it:

```python
scene_update(
    scene_id="files",
    patches=[
        {
            "id": "tree",
            "set": {
                "nodes": [
                    {
                        "label": "src",
                        "id": "src",
                        "open": True,
                        "children": [
                            {
                                "label": "util",
                                "id": "src/util",
                                "children_state": "unloaded",
                            },
                            {"label": "main.py", "id": "src/main.py"},
                        ],
                    },
                    {"label": "docs", "id": "docs", "children_state": "unloaded"},
                    {"label": "README.md", "id": "README.md"},
                ]
            },
        }
    ],
)
```

An event with `open: false` only removes the folder from your open set; send no
patch, because the Hub has already recorded the close. If two opens arrive for one folder, answer
both: the second answer replaces the first with the same children. Answer an
opened folder `loaded`, even when it is empty. The Display asks only when a
folder's open state changes, so a folder sent `unloaded` while open is never
asked for again and stays on "loading...". Keep a folder loaded once you have
listed it.

If the listing fails, answer the folder `loaded` with one red child row, for
example `{"label": "cannot list: permission denied", "id": "<node_id>/!", "color":
"#FF5555"}`. If a file cannot be read, put the error text in `preview`.

**A file selected** (`files.pick`):

```text
event:files.pick:{"kind": "node_selected", "scene_id": "files", "element_id": "tree", "node_id": "src/main.py"}
```

If `node_id` is a file, read `<root>/<node_id>` with the Read tool, never
through the shell, and replace the preview:

```python
scene_update(
    scene_id="files",
    patches=[{"id": "preview", "set": {"content": "<first 200 lines of the file>"}}],
)
```

Preview a text file as text, cut at about 200 lines. For a binary or very large
file, say so in the preview (`"binary file, 2.1 MB"`) instead of reading it. A
selection that is a folder needs no answer.

## Phase 4: Large Folders

A folder of thousands of entries is fine: the Display submits only the rows in
view, and a closed folder counts as one row like a file. List it once, send all of its entries as children, and do not page them.

## Phase 5: Keep Listening

Repeat `topic_recv()` for as long as the user is browsing. Stop when they ask, or
when the scene is closed.
