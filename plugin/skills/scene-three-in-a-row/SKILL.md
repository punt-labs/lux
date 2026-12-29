---
name: scene-three-in-a-row
description: >
  Play three in a row (tic-tac-toe, noughts and crosses) against the user on a
  Lux board. Use when the user says "let's play three in a row", "play
  tic-tac-toe with me" or "noughts and crosses". The user clicks a square, you
  choose your own move by thinking and update the board; they type nothing
  between moves.
allowed-tools:
  - mcp__plugin_lux_lux__topic_subscribe
  - mcp__plugin_lux_lux__scene_show
  - mcp__plugin_lux_lux__scene_update
  - mcp__plugin_lux_lux__topic_recv
  - mcp__plugin_lux_lux__topic_unsubscribe
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__plugin_lux-dev_lux__topic_unsubscribe
  - mcp__lux__topic_subscribe
  - mcp__lux__scene_show
  - mcp__lux__scene_update
  - mcp__lux__topic_recv
  - mcp__lux__topic_unsubscribe
---

# /lux:scene-three-in-a-row — Play the User on a Lux Board

The user is X and moves first. You are O. You hold the game (nine squares and the
score) and pick every move yourself by thinking. Write no program and no move
finder. Play to win.

In everything below, `<name>` is your own name (Claude, Pi, ...) and `<random>`
is 8 hex characters you make up for this game.

The board is one drawing. Its squares are numbered from the top left:

```text
0 1 2
3 4 5
6 7 8
```

A click puts the user's X on the board at once, without you, and the board takes
no more clicks until you answer.

## Open the board

First `topic_subscribe(topic="three.<random>")`. Then call `scene_show` with
exactly these arguments:

```json
{
  "scene_id": "three-in-a-row",
  "title": "Three in a Row",
  "frame_flags": {"floating": true, "auto_resize": true},
  "frame_lifetime": "owned",
  "frame_end_action": "owner",
  "elements": [
    {"kind": "group", "id": "header", "layout": "columns", "children": [
      {"kind": "draw", "id": "you", "width": 120, "height": 24, "align": "center", "commands": [
        {"cmd": "line", "p1": [35, 5], "p2": [49, 19], "color": "#3B82F6", "thickness": 3},
        {"cmd": "line", "p1": [35, 19], "p2": [49, 5], "color": "#3B82F6", "thickness": 3},
        {"cmd": "text", "pos": [62, 5], "text": "YOU", "color": "#3B82F6"}
      ]},
      {"kind": "draw", "id": "score", "width": 120, "height": 24, "align": "center", "commands": [
        {"cmd": "text", "pos": [42, 5], "text": "0   :   0", "color": "#808080"}
      ]},
      {"kind": "draw", "id": "them", "width": 120, "height": 24, "align": "center", "commands": [
        {"cmd": "circle", "center": [36, 12], "radius": 7, "color": "#B87800", "thickness": 3},
        {"cmd": "text", "pos": [52, 5], "text": "<name>", "color": "#B87800"}
      ]}
    ]},
    {"kind": "draw", "id": "board", "width": 396, "height": 396, "align": "center",
       "commands": [
         {"cmd": "rect", "min": [3, 3], "max": [129, 129], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [135, 3], "max": [261, 129], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [267, 3], "max": [393, 129], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [3, 135], "max": [129, 261], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [135, 135], "max": [261, 261], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [267, 135], "max": [393, 261], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [3, 267], "max": [129, 393], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [135, 267], "max": [261, 393], "color": "#80808030", "filled": true},
         {"cmd": "rect", "min": [267, 267], "max": [393, 393], "color": "#80808030", "filled": true}
       ],
       "regions": [
         {"id": "0", "min": [0, 0], "max": [132, 132]},
         {"id": "1", "min": [132, 0], "max": [264, 132]},
         {"id": "2", "min": [264, 0], "max": [396, 132]},
         {"id": "3", "min": [0, 132], "max": [132, 264]},
         {"id": "4", "min": [132, 132], "max": [264, 264]},
         {"id": "5", "min": [264, 132], "max": [396, 264]},
         {"id": "6", "min": [0, 264], "max": [132, 396]},
         {"id": "7", "min": [132, 264], "max": [264, 396]},
         {"id": "8", "min": [264, 264], "max": [396, 396]}
       ],
       "marks": {
         "x": [
           {"cmd": "line", "p1": [37, 37], "p2": [95, 95], "color": "#3B82F6", "thickness": 12},
           {"cmd": "line", "p1": [37, 95], "p2": [95, 37], "color": "#3B82F6", "thickness": 12}
         ],
         "o": [
           {"cmd": "circle", "center": [66, 66], "radius": 33, "color": "#B87800", "thickness": 10}
         ],
         "X": [
           {"cmd": "rect", "min": [3, 3], "max": [129, 129], "color": "#2EA04370", "filled": true},
           {"cmd": "line", "p1": [37, 37], "p2": [95, 95], "color": "#3B82F6", "thickness": 12},
           {"cmd": "line", "p1": [37, 95], "p2": [95, 37], "color": "#3B82F6", "thickness": 12}
         ],
         "O": [
           {"cmd": "rect", "min": [3, 3], "max": [129, 129], "color": "#2EA04370", "filled": true},
           {"cmd": "circle", "center": [66, 66], "radius": 33, "color": "#B87800", "thickness": 10}
         ]
       },
       "marked": {},
       "pick_mark": "x",
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
    {"kind": "group", "id": "footer", "layout": "columns", "children": [
      {"kind": "group", "id": "note", "layout": "rows", "children": [
        {"kind": "text", "id": "status", "content": "Your turn: click a square"}
      ]},
      {"kind": "draw", "id": "gap", "width": 136, "height": 1},
      {"kind": "button", "id": "new", "label": "New game",
       "publish": {"topic": "three.<random>",
                   "payload": {"scene_id": "three-in-a-row", "element_id": "new"}}}
    ]}
  ]
}
```

Tell the user in one line to click a square, and add, this once: "If I don't
answer a click, say your move." Then [wait](#waiting).

## Play a turn

`topic_recv` gives `event:three.<random>:{... "element_id": "board", "value": "4"}`:
the user took square 4. It is a move when the topic is this game's, the game is
not over and that square is empty. Ignore any other click.

Choose your reply and send **one** `scene_update`. `marked` lists **every** taken
square, `x` for the user and `o` for you; it replaces the whole list and opens the
board for the next click. Here the user took 4 and you took 0:

```json
{
  "scene_id": "three-in-a-row",
  "patches": [
    {"id": "board", "set": {"marked": {"4": "x", "0": "o"}}}
  ]
}
```

### When the game ends

If the user's move ends the game (a win, or the ninth square), make no reply. If
your reply wins, include it. Either way send one `scene_update` with every taken
square, the three winning ones in capitals (`X` or `O`), which lights them, and
`"pick_mark": null`, so that a click leaves no mark. Here the user won with 2, 4
and 6:

```json
{
  "scene_id": "three-in-a-row",
  "patches": [
    {"id": "board", "set": {"marked": {"0": "o", "1": "o", "2": "X", "4": "X", "6": "X"}, "pick_mark": null}},
    {"id": "score", "set": {"commands": [{"cmd": "text", "pos": [42, 5], "text": "1   :   0", "color": "#808080"}]}},
    {"id": "status", "set": {"content": "You win!"}}
  ]
}
```

`status` is `You win!`, `<name> wins` or `Draw`. The score counts the user first;
leave it out after a draw.

## New game

A `topic_recv` event whose `element_id` is `new`, even in the middle of a game:
empty the board and send this. The score stays.

```json
{
  "scene_id": "three-in-a-row",
  "patches": [
    {"id": "board", "set": {"marked": {}, "pick_mark": "x"}},
    {"id": "status", "set": {"content": "Your turn: click a square"}}
  ]
}
```

## Waiting

Wait only after a `scene_show` or `scene_update` that succeeded (opening, a move,
the end of a game, New game); never wait on a closed board. Call
`topic_recv(timeout_seconds=15)`, up to four in a row, and end your turn after
the fourth `none`. The calls are short because text the user types reaches you
only between calls. An event you ignore does not use up a call.

When you get a "Lux: input is waiting" notice, or the user types something,
call `topic_recv()` without `timeout_seconds`, which never waits, until it
answers `none`. If the user typed something, answer it straight away. If they
gave a move, play it, even when no event carries it; if that square is taken, say
so.

## Closed board or ended session

- When the user closes the board, `topic_recv` gives
  `event:lux.frame:{"event": "closed", "frame_id": "three-in-a-row", ...}`.
  Tell the user in one line that the game is over, call
  `topic_unsubscribe(topic="three.<random>")` and end your turn; never wait on a
  closed board, and never show it again unless the user asks.
- A `scene_update` that fails with
  `error: scene not updated — scene 'three-in-a-row' is not shown` means the board
  is gone. End the game in the same way, but say only that the board is gone, unless
  the closed event says the user closed it.
- After an error that the session ended, your subscription and any click you had
  not read are gone. `topic_subscribe` to the same topic, then call
  `topic_recv()` until it answers `none`: a closed event with this board's
  `frame_id` means the user closed it, so end the game. In OpenCode a reconnect is a new session that is not told about an earlier
  close, so there ask the user before showing the board again. Otherwise
  `scene_show` the board with the current `marked`, score and status, ask the user
  to click again if it is their turn, then [wait](#waiting).
- When the user says they are done, `topic_unsubscribe(topic="three.<random>")`.
