---
description: "End a frame as its close button does: run the frame's declared end action"
argument-hint: "<frame_id>"
allowed-tools: ["mcp__plugin_lux_lux__frame_end", "mcp__plugin_lux-dev_lux__frame_end", "mcp__lux__frame_end"]
---

# /lux:frame-end

End a frame the way its close button does. A frame that removes itself on close has its scenes removed. An agent's frame with `frame_end_action: owner` is removed at once, and that agent's next `topic_recv` tells it. A frame whose program ends it (a terminal frame) has its owner asked to end it and clear its scenes; `owner_asked` means the request was handed to the owner, not that the frame has ended yet; if the owner disconnects while the request is still pending, the Hub removes the content (and keeps the end owed only if that showing is still current). A frame declared `end_action: none` is refused as `rejected`. A frame whose owner is busy is refused as `provider_unavailable`; try again.

## Usage

- `/lux:frame-end work` — end your own frame named `work`
- `/lux:frame-end <hub frame id>` — use a Hub management ID. The read-only IDs from `frame_ls` are for `frame_inspect` only.

## Implementation

Parse `$ARGUMENTS` as one frame id. Call the `frame_end` MCP tool and report its `outcome` (`removed` or `owner_asked`) or its refusal code and reason.
