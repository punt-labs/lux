# Lux design system

How a Lux applet looks, reads and behaves. Use it to build an applet or to review
one. The [library guide](library.md) has the client calls, and the
[user guide](user-guide.md) explains Lux to the people who use it.

Lux applets are the window form of every Punt Labs product. punt-panel is the
terminal form. Both show the same state in the same words. Where an applet
differs from this guide, the guide is what to build.

## The style

Lux is **minimal**, **inspired by Hyprland** and **efficient from the keyboard**.

1. **Content first.** Square corners, thin borders, no title bar on a tile. The
   frame's name sits in its top border and takes no row of its own.
2. **Grey, with color for meaning.** Everything that is not content is grey. Color
   marks status, links and chart series. Selection is plain ink, near white on
   dark and near black on light.
3. **Frames tile.** They fill the space side by side. The person decides what
   floats, docks or fills the screen.
4. **Everything has a key.** A person can work without the mouse.
5. **The person is in charge.** An applet never opens, raises, moves or focuses a
   frame by itself. A dot says "worth a look".
6. **Once is enough.** A click takes effect. Nothing asks "are you sure?".

The pictures in this guide are of real applets. Under each one is what to copy and
what to change.

![Files on the Dark theme: a filter and a file tree on the left, a source file on the right](assets/files-dark.png)

![The same view of Files on the Light theme](assets/files-light.png)

Files, on Dark and on Light.

- **Copy:** choose on the left, read on the right. The tree is plain text with
  thin lines, and the code colors follow the theme.
- **Change:** Back and Forward are boxed words with typed `<` and `>`. Use plain
  arrow icons with no box. The selected file is blue, and should be grey. The code
  is smaller than text in a terminal. On Light its grey box looks disabled, and
  should have the frame's own color.

## Words

| Word | Means |
| --- | --- |
| Frame | One box on the screen. It is tiled, floating or docked |
| Applet | A program that adds a menu entry, opens a frame, and answers clicks itself |
| Scene | What a frame shows. A word for developers, never for users |
| Room | A set of frames shown together |
| Hub | The service that holds what frames show |
| Display | The program that draws it |

Use **Tile**, **Float**, **Dock** and **Undock**. Not "minimize" or "restore".

## Color

Every applet supports both Lux themes: Dark, the default, and Light. The person
chooses, and can change it while the applet is open. An applet cannot choose, and is
not told. Colors asked for by meaning follow by themselves.

| Role | Used for | Dark | Light |
| --- | --- | --- | --- |
| desktop | Behind the frames | `#0D0D0D` | `#E9E9E9` |
| frame | A tiled frame | `#161616` | `#FFFFFF` |
| floating | A floating frame, a menu | `#1F1F1F` | `#FFFFFF` |
| text | Main text | `#ECECEC` | `#111111` |
| dim | Secondary text | `#9C9C9C` | `#555555` |
| hairline | Rules inside a frame | `#2C2C2C` | `#E5E5E5` |
| border | A frame that is not selected | `#3A3A3A` | `#C4C4C4` |
| ink | The selected frame, a checked box, progress | `#F2F2F2` | `#111111` |
| ok | Success | `#7FD18C` | `#1A7F37` |
| warning | Warning | `#E0B15A` | `#8A5A00` |
| error | Error | `#FF8A80` | `#B3261E` |
| link | Link, first chart series | `#8AB4F8` | `#0B57D0` |

All text roles reach a contrast of 4.5 on a frame in both themes.

**Ask for a meaning, not a color.** These follow the theme:

| To show | Use |
| --- | --- |
| Secondary text | text with `style: "caption"` |
| Success or error | text with `style: "success"` or `"error"` |
| Lines with a level | a log with `level` debug, info, warning or error |
| Chart series | a plot. It picks the colors in order |
| Links, headings and code | markdown |

Text has no `warning` style. Start the line with `⚠` and use plain text.

A color written as `#RRGGBB` stays the same in both themes. Use one only for data
that has its own color. Check that it reaches 4.5 on `#161616`, `#1F1F1F` and
`#FFFFFF`. In a drawing, always set each color and `bg_color`: the default is
white, which cannot be seen on Light.

**Test both.** Look at every state on Dark and on Light: at rest, selected, disabled,
empty and failed. Then change the theme with the frame open, in
`Lux ▸ Settings ▸ Theme`. Pictures with a background of their own must also look right
on both.

**Say it in words too.** Color alone never carries a state.

## Type and space

- Inter for everything, 10.5 pt on Linux and 13 pt on macOS. JetBrains Mono in
  terminals. The person can change the size, and every gap and border follows.
- Never set a text size. In markdown, leave `sizes.regular_size` out.
- Make levels with markdown headings, `caption` and layout.

| Measure | Value |
| --- | --- |
| Tile border | 2 |
| Floating border | 1 |
| Gap between tiles, side by side | 8 |
| Gap between tiles, stacked | 13, which leaves room for the name |
| Gap to the edge of the screen | 10, and 15 under the menu bar |
| Space inside a tile | 12 across, 8 down |
| Space inside a floating frame | 13 |
| Between items | 6 |
| Menu bar and dock bar | 30 high |
| Corners | 0 |

Lux sets all of these. They are here so that a drawing can match them.

## Frames

- **Tile by default.** A tile ignores the size an applet asks for, so content must
  work at any size and scroll when it does not fit.
- **Float only a small control frame.** Set `floating` and no size. The frame then
  fits its content. The person can tile it with `Mod+T`.
- **One frame for each thing.** Reopening shows the same frame.
- **Only a click opens a frame.** Give the menu entry a `frame_id`. Updates change
  an open frame in place and never open a closed one.
- **Closing acts at once.** `×` ends the frame, with no question.
- **Hold still.** Keep every line in its place in every state. A status line stays
  when it is empty.
- **Ask for attention with a dot.** Set `worth_a_look`.

### Names and menus

Lux decides where an entry goes:

| The applet belongs to | Its entry is under |
| --- | --- |
| One repository | `Projects ▸ <repo> ▸ <name>` |
| The whole computer | `Services ▸ <computer> ▸ <product> ▸ <name>` |

Name the entry and the frame after the thing, in one or two words: `Vox`,
`Files`, `Music`. No ids and no "applet". The entry and its frame have the same
name, except where the frame shows one of many things.

Lux shows the full name as `computer :: owner :: label`. The applet sets only the
label. The owner is the product or the repository, and the computer is left out
while only one is connected. A frame that shows one of many things is named after
the thing: `Files :: lux` shows the `lux` repository.

![Part of a frame's name on Light, enlarged. The desktop's grey ends halfway up the letters](assets/frame-name-light.png)

A tile's name on Light, enlarged.

- **Copy:** the name sits in the border and takes no row of its own.
- **Change:** the desktop's grey meets the frame's white halfway up the letters. One
  color belongs behind the whole name.

## Keyboard

`Mod` is Ctrl+Shift, or Cmd on macOS.

| Keys | Action |
| --- | --- |
| `Mod+arrows` | Select the frame on that side |
| `Mod+Home`, `End`, `PageUp`, `PageDown` | Swap with the frame on that side |
| `Mod+J` | Switch between side by side and stacked |
| `Mod+T` | Float or tile |
| `Mod+F` | Full screen |
| `Mod+W` | Close |
| `Mod+Alt+S`, `Mod+S` | Dock, and bring back |
| `Mod+1` to `Mod+0` | Go to a Room |
| `Alt+Shift+1` to `0` (macOS `Cmd+Option`) | Move the frame to a Room |
| `Mod+Return`, `Mod+Alt+Return` | New terminal, and choose which one |
| `Mod+,`, `Mod+.` | Rename the terminal, name the Room |
| `Mod+C`, `Mod+V` | Copy and paste in a terminal |
| `Mod+Space` | Resume a paused terminal (macOS `Ctrl+Shift+Space`) |
| `Mod+N` | Show or hide names |
| `Mod+K` | Show every key |

### Rules for an applet

- Every control can be used from the keyboard. **Planned:** Lux does not yet send
  Tab, arrows or Space to buttons, choices, tables or trees. Until it does, give
  each action a slash command as well.
- Give the menu entry a shortcut, so that the frame opens from the keyboard.
- An applet can bind one kind of key: a menu entry's `shortcut`. Write it with
  `Mod`, as `"Mod+Y"`. Never write `Ctrl` or `Cmd`.
- The person's own keys win, then Lux's, then the first applet to ask. An applet
  is not told when it loses, so never rely on a shortcut alone.
- Enter commits a text field. Escape closes a dialog and clears a filter.

## Elements

| To | Use | Notes |
| --- | --- | --- |
| Say something | text | One run. `elide` cuts a long line from its start, which suits paths, not titles |
| Show a document | markdown | Headings, links, code |
| Do something | button | Start with a verb. There is no "danger" button, so say what it does |
| Switch on or off | checkbox | |
| Choose one of up to five | radio | Every choice shows |
| Choose one of many | combo | |
| Set an amount | slider, input_number | Slider for about right, number for exact |
| Type | input_text | Give a `hint`. Commits on Enter |
| Show rows | table | Give a `key_column` so that rows can be selected |
| Show levels | tree | Give every node its own id |
| Show live lines | log | Send new lines with `append_lines` |
| Show a trend | plot | Line, bar or scatter |
| Show progress | progress | `spinner` when the total is not known |
| Show a picture | image | Always give `alt` |
| Draw | draw | Last choice. It does not follow the theme or the keyboard |
| Arrange | group, tab_bar, collapsing_header | `split_ratio` makes two panes |

- Give every element a stable id. Never use its position.
- Do not use `heading` text as a title. It draws a line with a label.
- Do not use `window` inside a frame. The frame is the window.

## Patterns

### Control panel

Shows a product's state and changes its settings. Small, floating, fits its
content. Example: Vox.

1. Status line, empty when all is well.
2. Wake, when the product has it.
3. The most used settings, as radios and checkboxes.
4. Less used settings, as combos.

![Vox's control panel on the Dark theme: Notify and Voice as radios, then combos for Provider, Model and Speaker](assets/vox-dark.png)

![The same panel on the Light theme](assets/vox-light.png)

### Browser

Choose on the left, read on the right. Tiled. A filter above the list, with Enter
to open the first match. Example: Files.

### Player

What is going on now, the controls, then the list to choose from. Buttons that do
not apply stay in place, disabled. Example: Vox's Music.

![Music on the Dark theme: cover, track name, progress, three controls, then the tracks of the album](assets/music-dark.png)

![The same view of Music on the Light theme](assets/music-light.png)

Vox's Music, on Dark and on Light, with its Playing tab open.

- **Copy:** the cover has the only color. The controls are plain icons, and the one
  used most is filled with ink. The selected row is grey. Lengths line up on the
  right.
- **Change:** the two tabs look almost the same, so it is hard to see which one is
  open. `1.0x` stands alone, with nothing to say that it is the speed.

### Dashboard

Two to four numbers in a row, each under its label. Then one chart, then one
table. Put the unit in the label.

### Table

Numbers to the right, words to the left. Put a search field above when there are
more rows than fit.

### Form

Fields, then one button that names the result: `Create album`, not `Submit`.

### Log

The newest line is at the bottom. It follows until the person scrolls up. A level
menu and a filter go above.

### Message over a terminal

One row, painted over the terminal under a thin rule: the state on the left, the
key that ends it on the right. Example: a paused terminal.

```text
$ git push orig
────────────────────────────────────────────────────
Typing paused             Ctrl+Shift+Space to resume
```

- It takes no rows from the program, so nothing is resized. Paint the terminal's
  own background behind it.
- It goes on the last row in view, or on the first in view when the cursor is on
  the last. A frame can be smaller than its terminal, so measure what the frame
  shows, not the terminal's own size.
- At rest the rule is `hairline`, the state `warning` and the key `dim`. When the
  person types and the keys are dropped, the rule turns `warning` and the key
  `text`. The words stay the same and nothing moves.
- No fill, icon or button. When it does not fit, drop words, never the key.

## Behavior

- **Answer within 100 ms.** Show what you already hold, then load the rest.
- **Change at once.** If it fails, put it back and say why.
- **Update in place.** Send only what changed, so that focus and scrolling stay.
- **Follow the service.** Another form, or a command, may change the same setting.
  Show it within 30 seconds.

| State | Show |
| --- | --- |
| Loading | What you had, or `Reading the tracks…` |
| Empty | What is missing and what to do: `No albums yet. Ask Vox to create one.` |
| Failed change | `Couldn't save the voice. Put back to Adam.` |
| Service away | `Vox is not answering. Showing the last known settings.` |

Keep trying for as long as the applet runs. Double the delay each time, up to 30
seconds.

## Wake

Wake lets a product start the agent when it is idle. Most applet clicks do not
need it, because the applet answers them itself.

- A product that can start the agent shows its Wake switch in the control panel,
  with the words punt-panel uses: `Wake on` and `Wake off`.
- A control that needs the agent says so in its label: `Ask Claude to fix this`.
- When Wake is off, that control still works. The frame says `Waiting for the
  agent. Wake is off.` The agent reads the input on its next turn.
- Notifications, sounds and hooks that run at the end of a turn are not Wake.

## Writing

- Labels are short, with one capital at the start: `Mic mode`, not `Mic Mode`.
- Buttons start with a verb.
- Status lines are whole sentences and say what happens next.
- Use the word that punt-panel and the slash command use.
- Never show an id, an address or an error code alone.

## One product in both forms: Vox

| | punt-panel section | Lux control panel | Lux player |
| --- | --- | --- | --- |
| For | A glance and quick toggles | All the settings | Choosing and playing music |
| Opens from | Always there | `Projects ▸ <repo> ▸ Vox` | `Services ▸ <computer> ▸ Vox Player ▸ Music` |
| Notify | `Notify on`, press to change | `Off`, `On`, `Continuous` | |
| Voice | `Voice on` with `/vox:mute` | `Off`, `On` | |
| Speaker and engine | `adam` and `ElevenLabs v3`, to read | Provider, model and speaker, to change | |
| Music | `Music on` with `/vox:music` | | Albums, tracks, pause, next, previous |
| Wake | None. Vox never starts an idle agent | None | None |

Each setting comes from Vox and has the same name and values wherever it appears.
`Voice off` still plays chimes. `Notify off` is silent.

## A complete applet

One menu entry that opens one small frame. It runs for one Claude Code session and
stops with it.

```python
"""The smallest complete session applet: one menu entry, one floating window."""

import asyncio
import sys
from typing import Self

from punt_lux.applets import (
    AppletIdentity,
    AppletLeg,
    AppletProgram,
    ClickLatency,
    SessionClaim,
    SessionWatch,
)
from punt_lux.applets.board_ops import BoardOps
from punt_lux.applets.menu_entry import MenuEntry
from punt_lux.wire.operations import FrameFlags, FrameSpec, RenderRequest


class HelloService:
    entry = MenuEntry(callback_id="hello", label="Hello", frame_id="hello")

    _text: str

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._text = "Loading"
        return self

    def prefetch(self) -> None:
        self._text = "Hello from an applet"

    def acknowledge(self, client: BoardOps, latency: ClickLatency) -> None:
        client.render(self._scene())

    def service(self, client: BoardOps, latency: ClickLatency) -> None:
        self.prefetch()
        client.render(self._scene())

    def _scene(self) -> RenderRequest:
        return RenderRequest(
            scene_id="hello",
            title="Hello",
            elements=[{"kind": "text", "id": "hello.text", "content": self._text}],
            frame=FrameSpec(frame_id="hello", flags=FrameFlags(floating=True)),
        )


def main() -> None:
    session_pid = int(sys.argv[1])
    identity = AppletIdentity.for_session("hello", session_pid)
    program = AppletProgram(
        SessionClaim.for_session("hello", session_pid),
        AppletLeg(identity.client, HelloService()),
        SessionWatch(session_pid),
    )
    asyncio.run(program.run())


if __name__ == "__main__":
    main()
```

`acknowledge` runs first and shows what the applet already holds. `service` then
does the slow work. Start the program from a session-start hook with the process
id of Claude Code.

`AppletLeg` answers menu clicks only. An applet with its own controls listens for
their topics with `LuxClient`, as the [library guide](library.md) shows.

## Before you ship an applet

- [ ] Every state reads well on Dark and on Light.
- [ ] Changing the theme with the frame open changes all of it.
- [ ] It works tiled in half the screen, and floating.
- [ ] Every action can be done from the keyboard, with a slash command where Lux
      does not yet send keys to the control.
- [ ] A click answers within 100 ms.
- [ ] Updates do not open a frame, move the content or lose the scroll position.
- [ ] Stopping the service shows a message, and starting it clears the message.
- [ ] Nothing asks for confirmation.
- [ ] Its words and values match the product's punt-panel section.
- [ ] Colors come from styles, not hex values.
