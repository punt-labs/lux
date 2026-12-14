# Demo stack

The demo stack is a complete Lux Hub and Display on a virtual X screen
(Xvfb). An agent drives clicks in it without touching the operator's desktop,
Hub (port 8430), Display socket or `~/.punt-labs/lux`.

Use it at the demo gate for any change that `make demo-class` reports as
`interactive` or `rendering` (see [WORKFLOW.md](./WORKFLOW.md)). It replaces
driving the operator's window. The operator still judges interaction feel.

## Isolation

`start` makes one private directory under `/tmp` and points the processes at
it: `HOME`, `XDG_RUNTIME_DIR`, `LUX_SOCKET` and `DISPLAY`. Every `LUX_*`,
`WAYLAND*` and `XAUTH*` variable of the caller is dropped. The Hub binds port 0
and takes a free port; Xvfb picks a free display number. The processes run from
this checkout's virtualenv, so the branch's code is what you demo. Nothing
touches systemd, launchd or any running Lux service.

## Commands

Run from the worktree. `make demo-stack` with no `ARGS` is `start`.

```bash
make demo-stack                                     # start; prints addresses and pids
make demo-stack ARGS="show scene-id elements.json"  # elements.json is a RenderRequest body
make demo-stack ARGS="inspect scene-id --geometry"  # Hub tree plus painted rects
make demo-stack ARGS="click-element scene-id btn"   # click an element's painted center
make demo-stack ARGS="click 600 426"                # window coordinates
make demo-stack ARGS="key Return"                   # xdotool keysym
make demo-stack ARGS="events"                       # recent interaction events (JSON)
make demo-stack ARGS="scenes"                       # live scenes (JSON)
make demo-stack ARGS="screenshot .tmp/shot.png"     # whole Xvfb screen as PNG
make demo-stack ARGS="status"                       # addresses again
make demo-stack ARGS="stop"                         # kill everything, remove the directory
```

State is in `.tmp/demo-stack.json` (override with `--state`). One stack per
worktree at a time. Coordinates are in the Display window's own space, the same
space `inspect --geometry` reports. A click moves the pointer, waits, presses,
waits and releases, because ImGui reads input once per frame.

A button inside a dialog uses `"click": "cancel"` (or `confirm`); see the
`lux:elements` skill for the element forms.

## At the demo gate

1. Write the expected outcome down.
2. `make demo-stack`, then `show` the scene and take a `screenshot`. Read the
   PNG back.
3. `click-element` the control, then read `events` and `scenes` (or `inspect`)
   to see what the Hub received and did. Take a second screenshot.
4. `make demo-stack ARGS="stop"`. Always stop; it leaves nothing running.

Use `make restart` and the real window only for the operator's feel check.
