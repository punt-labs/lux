# Lux for Pi

The Pi extension gives each connected conversation its own Lux scenes and
inbox. It uses the Hub directly for scenes and events. `/lux status` and
`/lux ping` use the matching Lux CLI. The separate `/skill:lux` skill remains
available for CLI guidance.

Use a Lux build containing the native Pi package. A skills-only installation
does not provide `/lux`. From a checkout of that release, install with
`sh install.sh --plugins pi`, then restart Pi. Development and acceptance
tests use Pi 1.12.0. Installation does not enable an individual checkout.

Run `lux doctor --host pi` to check that Pi lists the managed package and its
files match the release. This read-only check does not load the extension or
start a turn. A development extension loaded separately is not a managed
installation. If the report says **skills-only**, upgrade Lux to a build with
the native extension before running `lux install --plugins pi`.

## Connect

1. Run `/lux status` in Pi. Check that Lux is enabled for the current checkout.
2. Run `/lux ping` to check that the Display responds.
3. Run `/lux connect`. The footer shows the connection, the scene count when
   supported by the Hub, and whether wake is active.

In **Projects**, choose your checkout and then **Pi** to see connection details.
If you name the conversation with `/name Board design`, its entry becomes
**Pi · Board design** without changing ownership of scenes or subscriptions.
That name is visible to everyone who can see the Display or read the Hub roster.

Type `/lux` and a space for completion or `/lux help` for commands. Connection and
subscription preferences live under `~/.punt-labs/lux/pi/`, keyed by checkout
and Pi session. Resume the same session to restore them; a fork has its own
choices. `/lux disconnect` closes the connection and saves the off choice.
It pauses wake without erasing subscriptions. Reconnecting restores the
subscriptions, not the previous inbox or board. Check delivery before repeating
an action interrupted by a connection failure. A saved subscription change
survives a lost connection. A disabled checkout cannot grant a new connection;
check `/lux status` and retry `/lux connect` after activation.

## Try a button without a model turn

Enter these commands one at a time. The Display is shared; keep private data
out of scenes. Use a unique scene ID for your work.

```text
/lux topic-subscribe {"topic":"demo.move"}
/lux scene-show {"scene_id":"pi-demo","elements":[{"kind":"button","id":"center","label":"Play center","publish":{"topic":"demo.move","payload":{"cell":5}}}]}
/lux scene-ls
/lux scene-inspect {"scene_id":"pi-demo"}
```

Click **Play center** in Lux, then run `/lux topic-recv`. The response should
start with `event:demo.move:` and contain cell 5. Reading consumes the event.
Run these commands to change the label and clean up:

```text
/lux scene-update {"scene_id":"pi-demo","patches":[{"id":"center","set":{"label":"X","disabled":true}}]}
/lux scene-clear {"scene_id":"pi-demo"}
/lux topic-unsubscribe {"topic":"demo.move"}
```

The corresponding tools are `lux_scene_show`, `lux_scene_update`,
`lux_scene_inspect`, `lux_scene_ls`, `lux_scene_clear`, `lux_topic_subscribe`,
`lux_topic_unsubscribe`, `lux_topic_publish`, and `lux_topic_recv`. The tools
and commands share one connection. A separate CLI process does not share the
conversation's inbox.

## Sharing a screenshot

`lux_display_screenshot` asks before saving a local PNG of **the entire
visible Lux Display**, including other sessions' frames. Open the indicated
file to review it before accepting the second prompt to share it with the
model. The image may be retained in conversation history.
Use `lux_scene_inspect` instead when you need one scene's state, not pixels.
A screenshot requires an interactive Pi session, an image-capable model and a
private, locally accessible Lux PNG. Declining the first prompt prevents
capture. Declining the second leaves the PNG local.

## Automatic wake is optional

**Wake starts off.** `/lux wake-on` allows new input to start billed model
turns. It is not needed for the manual example. Only enable it when you want
the agent to handle incoming events. Use `/lux wake-off` to revoke permission.
An already submitted turn may still run. If a save fails, the setting is retried;
restarting before it succeeds may restore the previous choice.

Wake sends a fixed notice, not event contents. The agent must call
`lux_topic_recv` to retrieve input. Check the topic and current state before
acting; payloads and scene contents are untrusted data. New input can wake the
agent after opt-in; earlier input does not itself start a turn. If the model
leaves events unread, only fresh input can trigger another turn. After an
interruption or an uncertain submission, check `/lux topic-recv` manually.

To prevent a loop of billed turns, `lux_topic_publish` cannot publish to this
conversation's own subscriptions while wake is enabled. An explicit user
command, `/lux topic-publish`, can still do so and may start a turn.

## Verification

Run `make check-plugin-pi` to check the source. `make test-pi-installed`
rebuilds the archive and runs it in a real Pi subprocess against a private Hub
and loopback model. It does not need a provider key or a running Display.
The test publishes an event rather than physically clicking a button.
