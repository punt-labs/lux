---
name: markdown
description: >
  Show formatted documents in the Lux window: headings, bold and italic text,
  lists, code blocks and links, and learn which link the user clicked. Use when
  the user asks to "show a document", "render this markdown", "display the
  README", "show the plan as a page", or wants formatted text with clickable
  links rather than a table.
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

# /lux:markdown — Markdown Documents

Show markdown with a `markdown` element in `scene_show`. The Display renders it;
you describe it.

## Phase 1: Show the Document

```json
{"kind": "markdown", "id": "readme",
 "content": "# Title\n\n## Section\n\n### Detail\n\nText with **bold**, *italic* and `code`.\n\n- one\n- two\n\n```python\nprint('hi')\n```"}
```

Headings rank by size: H1 is twice the body text, H2 1.6 times, H3 1.3 times,
H4 1.1 times. Fenced code blocks show line numbers and a copy button.

Put several documents in a `tab_bar`, one `tab` per document, each holding one
`markdown` element with its own `id`.

## Phase 2: Links

A link in the text does one of two things when the user clicks it.

| Link target | What happens |
|---|---|
| `http://`, `https://`, `mailto:` | The user's desktop opens it in its browser. You are not told. |
| Anything else: a relative path (`docs/README.md`), an anchor (`#usage`), `file:` | The click is sent to you as a `link_clicked` event. Nothing opens. |

A relative link has no meaning to the Display: it does not know which directory
the text came from. You decide what it means, for example by reading the file
and showing it.

To receive those clicks, declare a `publish` handler on the element and
subscribe to its topic:

```json
{"kind": "markdown", "id": "readme",
 "content": "See the [usage notes](docs/usage.md).",
 "handlers": [{"event": "link_clicked", "factory": "noop",
               "wrap": [{"decorator": "publish", "topics": ["readme.link"]}]}]}
```

Then call `topic_subscribe("readme.link")` before or after `scene_show`, and
`topic_recv` to read what arrived:

```json
{"kind": "link_clicked", "scene_id": "docs", "element_id": "readme",
 "href": "docs/usage.md"}
```

`href` is the link target exactly as written in the markdown. Without a
`publish` handler a relative link click is dropped.

## Phase 3: Answer the Click

Read the target, then replace the element's text with `scene_update` (or show a
new scene) so the user sees the result of the click. Never leave a clicked
relative link without a visible response.
