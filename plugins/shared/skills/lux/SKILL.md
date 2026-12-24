---
name: lux
description: Show text, Markdown and interactive scenes in the local Lux window using the Lux CLI.
---

# Lux

Check `lux status` and `lux ping` before showing content. Ask the user before
enabling a checkout. Keep private data off the shared display.

Use a distinct scene ID for each task. For example:

```sh
lux scene show review '{"elements":[{"kind":"markdown","id":"body","content":"# Review"}]}'
lux scene inspect review
lux scene update review '{"patches":[{"id":"body","set":{"content":"# Complete"}}]}'
lux scene clear review
```

Use `lux scene show --help` for input from a file. Keep user input out of
shell syntax. Clear only scenes you created. With the Lux MCP tools available,
use `scene_show`, `scene_inspect`, `scene_update` and `scene_clear` instead.
