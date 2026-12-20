# Demo stack

The demo stack is a complete Lux Hub and Display on a virtual X screen
(Xvfb). An agent drives clicks in it without touching the operator's desktop,
Hub (port 8430), Display socket or `~/.punt-labs/lux`.

It is where branch code is seen: workers run it while coding, and the leader
runs it at the demo gate (see [WORKFLOW.md](./WORKFLOW.md)). The leader drives
every demo and every interaction on it, reads the screenshots back, and checks
the Hub and Display state with `inspect`, `scenes` and `events`. The operator
does no hands-on checks. `make restart` and `make reload` build and install
the checkout they are run from, then restart the operator's services. The
leader runs them from a `main` checkout after a merge; they are never part of
a demo.

## Isolation

`start` makes one private directory under `/tmp` and points the processes at
it: `HOME`, `XDG_RUNTIME_DIR`, `LUX_SOCKET` and `DISPLAY`. Every `LUX_*`,
`WAYLAND*` and `XAUTH*` variable of the caller is dropped. The Hub binds port 0
and takes a free port; Xvfb picks a free display number. The processes run from
this checkout's virtualenv, so the branch's code is what you demo. Nothing
touches systemd, launchd or any running Lux service.

## Scope

The harness is for a single-user development or CI machine. Its X display
(unix socket only, no TCP) and loopback Hub have the same local-access model as
a normal Lux session: any local process of the same user can reach them.

## Commands

Run from the worktree. `make demo-stack` with no `ARGS` is `start`.

```bash
make demo-stack                                     # start (the default); prints addresses and pids
make demo-stack ARGS="show scene-id elements.json"  # elements.json is a RenderRequest body
make demo-stack ARGS="inspect scene-id --geometry"  # Hub tree plus painted rects
make demo-stack ARGS="click-element scene-id btn"   # click an element's painted center
make demo-stack ARGS="click 600 426"                # window coordinates
make demo-stack ARGS="click-element scene-id btn --expect-event"  # fail if the Display records no event
make demo-stack ARGS="key Escape"                   # focus the window, press via XTEST
make demo-stack ARGS="events"                       # recent interaction events (JSON; --count N, default 20)
make demo-stack ARGS="scenes"                       # live scenes (JSON)
make demo-stack ARGS="screenshot .tmp/shot.png"     # whole Xvfb screen, always PNG
make demo-stack ARGS="status"                       # addresses again
make demo-stack ARGS="stop"                         # kill everything, remove the directory
make demo-stack ARGS="list"                         # every demo stack on the machine, from any checkout
make demo-stack ARGS="stop --root /tmp/lux-demo-x"  # stop one listed stack
make demo-stack ARGS="stop --all"                   # stop and remove every listed stack
```

`list`, `stop --root` and `stop --all` find stacks through
`/tmp/lux-demo-*/state.json`, the copy each stack keeps of its own state. They
work from any checkout, including one that never started the stack, so a stack
left behind by a deleted worktree can be found and stopped. `list` marks a stack
whose processes have all exited as `no live process` and leaves its directory
alone; `stop` removes it. A stack root with no `state.json` is listed as
"started by an older demo-stack, or start crashed before its first save"; its
processes are those of your user that run
from the stack root as Xvfb, `luxd-hub` or `luxd-display` (a shell sitting there
is left alone), and `stop` signals only those, then removes the
directory.

Every click and key prints the window it hit. They fail if the Display has more
or fewer than one visible window. `--expect-event` (on `click`, `click-element`
and `key`) fails if the Display records no new event within three seconds; for
`click-element` the new event must be for that element. `events` reads the
Display's interaction log, so this proves the Display saw the input, not that the
Hub handled it. Check the Hub with `inspect` or `scenes`: for example, a
dismissed dialog is gone from the Hub's scene list. The Display's event record
carries no scene id, so the scene is not matched.

`start` returns only once the Hub reports the Display linked. If any child fails
to start, the others are killed, but the private directory stays so its `*.log`
files can be read; the error shows the last lines of the failing log. `stop`
signals only processes whose start time and executable match what `start`
recorded, and removes only a `/tmp/lux-demo-*` directory. If a process survives
SIGKILL, `stop` fails and keeps the state file.

`start` and `stop` each take an exclusive lock on `<state>.lock`; a second one
while the first runs fails at once. The tool is Linux only (it reads `/proc`),
and it starts the Hub and Display with the stack's directory as their working
directory, so nothing lands in your checkout.

The tool needs `Xvfb`, `xdotool` and ImageMagick's `import`
(`apt-get install xvfb xdotool imagemagick`).

State is in `.tmp/demo-stack.json` (override with `--state`). Paths containing
`$` or spaces do not survive `make demo-stack ARGS=...`; run
`uv run --extra display python -m tools.demo_stack <subcommand> ...` directly. One stack per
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

The operator's own window is never sent clicks or keys, and branch code is
never installed on it. After a merge, the leader runs `make restart` or
`make reload` from a `main` checkout to update it.
