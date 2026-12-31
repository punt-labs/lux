# Set Up Lux on One Host

Use the published installer on the Mac or Linux desktop where you run your
agent and want the Lux window. No SSH tunnel or `lux-trust` is needed.

## Install Lux

```bash
curl -fsSL https://raw.githubusercontent.com/punt-labs/lux/2445fe36/install.sh | sh
```

The installer detects agent hosts on PATH. To choose a host instead, download
the same script using [Manual Install](../README.md#quick-start) and run the
appropriate command below in place of the default invocation. Restart the
selected agent host after installation.

If you only want the CLI, scenes, and terminals, select no agent plugin:

```bash
sh install.sh --plugins none
```

The installer skips automatic Display setup when no agent host is detected
or when you select no plugin. In either case, register the Display separately
in your graphical desktop session:

```bash
lux display install
```

If the window is not open after setup, start it:

```bash
lux display start
```

## Set Up Your Agent

### Claude Code

If you want to select only Claude Code, run:

```bash
sh install.sh --plugins claude
```

Enable Lux from the project directory, then open Claude Code there and ask
it to show a table in Lux.

```bash
lux enable
```

**Optional wake channel — unreleased `main` only.** Normal scene rendering
does not require wake. With a matching source build and Claude plugin that
support wake, a click or form submission can wake the idle session. The
channel needs [mcp-proxy](https://github.com/punt-labs/mcp-proxy) on PATH; check
the source build's installation and doctor output before enabling it. To load
the development channel, launch Claude Code as follows and confirm when
prompted:

```bash
claude --dangerously-load-development-channels plugin:lux@punt-labs
```

If your organization has approved Lux as a channel, use the approved channel
instead:

```bash
claude --channels plugin:lux@punt-labs
```

### OpenCode

If you want to select only OpenCode, run:

```bash
sh install.sh --plugins opencode
```

Restart OpenCode and enable Lux in the project:

```text
/lux/enable
```

Check the Display from the OpenCode conversation:

```text
/lux/ping
```

See the [OpenCode diagnostics](opencode-doctor.md) if the plugin does not load.

### Pi

See [Lux for Pi](../plugins/pi/README.md) for the native extension and
connection steps. The native extension requires a build that contains the Pi
package; the published installer's skills-only path does not provide it.

## Open a Terminal

```bash
lux terminal install
```

In the Lux window, choose **Services ▸ your computer ▸ Terminals ▸ New
terminal**. The shell runs on this computer and stays running if the Display
closes.

## Verify Lux

For Claude Code:

```bash
lux doctor
```

For OpenCode:

```bash
lux doctor --host opencode
```

Without an agent plugin:

```bash
lux doctor --host none
```

Once the Display window opens, check it and show a scene, regardless of your
plugin selection:

```bash
lux ping
```

```bash
lux scene show hello-lux '{"title":"Hello from Lux","elements":[{"kind":"text","id":"hello","content":"The Display is working."}]}'
```

Look for **Hello from Lux** in the window. The CLI's `shown:hello-lux` means
the Hub accepted the scene, not that the Display has drawn it yet.

## Optional: Show Live Test Results

`lux-test` is an optional applet from unreleased `main`; the published
installer does not install it. Use the [matching source workspace](workspace.md)
or a matching build of the `punt-lux-test` wheel on the machine where the
tests run. In a source setup, sync the checkout to make the applet available:

```bash
uv sync --locked --extra display
```

From a Lux terminal with the applet and `pytest` on PATH, run this in a test
project that has a `tests/` directory:

```bash
lux-test -- tests/
```

After a run finishes, the results frame offers **Rerun All**. If tests failed,
it also offers **Rerun Failed** and **Rerun** for individual failures. Press
Ctrl+C in the terminal to stop accepting reruns.
