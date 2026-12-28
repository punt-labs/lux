---
description: "Capture the display's next painted frame as a picture"
argument-hint: ""
allowed-tools: ["mcp__plugin_lux_lux__display_screenshot", "mcp__plugin_lux-dev_lux__display_screenshot", "mcp__lux__display_screenshot"]
---

# /lux:display-screenshot

Ask the display for a capture of the frame it paints next. The tool returns the picture itself, with one line naming its size, so it works when the display runs on another machine. A screen too large to send is shrunk, and the line says so. A second capture requested while one is still waiting for its frame is refused.

## Usage

- `/lux:display-screenshot` — capture the next frame and look at it

## Implementation

Call the `display_screenshot` MCP tool with no arguments. Look at the picture, report the size line, and answer what the user asked about the screen. On an error, report it verbatim.
