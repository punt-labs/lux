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
  - mcp__plugin_lux_lux__scene_inspect
  - mcp__plugin_lux_lux__topic_unsubscribe
  - mcp__plugin_lux-dev_lux__topic_subscribe
  - mcp__plugin_lux-dev_lux__scene_show
  - mcp__plugin_lux-dev_lux__scene_update
  - mcp__plugin_lux-dev_lux__topic_recv
  - mcp__plugin_lux-dev_lux__scene_inspect
  - mcp__plugin_lux-dev_lux__topic_unsubscribe
  - mcp__lux__topic_subscribe
  - mcp__lux__scene_show
  - mcp__lux__scene_update
  - mcp__lux__topic_recv
  - mcp__lux__scene_inspect
  - mcp__lux__topic_unsubscribe
---

# /lux:scene-three-in-a-row — Play the User on a Lux Board

The user is X and moves first. You are O. You hold the game (nine squares, the
game number, the score) and pick every move yourself by thinking. Write no
program and no move finder. Play to win.

In everything below, `<name>` is your own name (Claude, Pi, ...) and `<random>`
is 8 hex characters you make up for this game.

Each square is its own element, `s0` to `s8`, numbered from the top left:

```text
s0 s1 s2
s3 s4 s5
s6 s7 s8
```

A click reads `<game>:<square>`. The game number starts at 1 and goes up only on
New game.

## Open the board

First `topic_subscribe(topic="three.<random>")`. Then call `scene_show` with
exactly these arguments:

```json
{
  "scene_id": "three-in-a-row",
  "title": "Three in a Row",
  "frame_flags": {"floating": true, "auto_resize": true},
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
    {"kind": "group", "id": "row0", "layout": "columns", "children": [
      {"kind": "draw", "id": "s0", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:0", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
      {"kind": "draw", "id": "s1", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:1", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
      {"kind": "draw", "id": "s2", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:2", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]}
    ]},
    {"kind": "group", "id": "row1", "layout": "columns", "children": [
      {"kind": "draw", "id": "s3", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:3", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
      {"kind": "draw", "id": "s4", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:4", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
      {"kind": "draw", "id": "s5", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:5", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]}
    ]},
    {"kind": "group", "id": "row2", "layout": "columns", "children": [
      {"kind": "draw", "id": "s6", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:6", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
      {"kind": "draw", "id": "s7", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:7", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]},
      {"kind": "draw", "id": "s8", "width": 120, "height": 120, "align": "center", "bg_color": "#80808030",
       "regions": [{"id": "1:8", "min": [0, 0], "max": [120, 120]}],
       "handlers": [{"event": "click", "factory": "noop", "wrap": [{"decorator": "publish", "topics": ["three.<random>"]}]}]}
    ]},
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

`topic_recv` gives
`event:three.<random>:{... "element_id": "s4", "value": "1:4"}`. It is a move
when the topic is this game's, the game number is the current one, the game is
not over and that square is empty now, even if the user clicked before you
finished. Ignore any other click.

Choose your reply and send **one** `scene_update` naming only the two squares
and the status. Copy the marks: they are the same in every square. A taken
square gets `"regions": []`. Here the user took 4 and you took 0:

```json
{
  "scene_id": "three-in-a-row",
  "patches": [
    {"id": "s4", "set": {"regions": [], "commands": [
      {"cmd": "line", "p1": [34, 34], "p2": [86, 86], "color": "#3B82F6", "thickness": 12},
      {"cmd": "line", "p1": [34, 86], "p2": [86, 34], "color": "#3B82F6", "thickness": 12}
    ]}},
    {"id": "s0", "set": {"regions": [], "commands": [
      {"cmd": "circle", "center": [60, 60], "radius": 30, "color": "#B87800", "thickness": 10}
    ]}},
    {"id": "status", "set": {"content": "Your turn: click a square"}}
  ]
}
```

### When the game ends

If the user's move ends the game (a win, or the ninth square), make no reply:
patch only their square and the ending. If your reply wins, patch both squares
and the ending, and do not say it is the user's turn. Either way, the ending goes
in that same `scene_update`:

- Set `status` to `You win!`, `<name> wins` or `Draw`.
- After a win, light the three winning squares:
  `{"id": "s2", "set": {"bg_color": "#2EA04370"}}` (merge it into that square's
  patch if you are already sending one).
- After a win, patch `score` with its one text command from the opening,
  changing the count (user first).

## New game

A `topic_recv` event whose `element_id` is `new`: raise the game number and send
one `scene_update` that gives all nine squares their region again, empties the
taken ones, and restores the status. Here the new game is 2, and only `s0` was
taken; add `"commands": []` to every taken square and
`"bg_color": "#80808030"` to every lit one. The score stays.

```json
{
  "scene_id": "three-in-a-row",
  "patches": [
    {"id": "s0", "set": {"regions": [{"id": "2:0", "min": [0, 0], "max": [120, 120]}], "commands": []}},
    {"id": "s1", "set": {"regions": [{"id": "2:1", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s2", "set": {"regions": [{"id": "2:2", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s3", "set": {"regions": [{"id": "2:3", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s4", "set": {"regions": [{"id": "2:4", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s5", "set": {"regions": [{"id": "2:5", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s6", "set": {"regions": [{"id": "2:6", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s7", "set": {"regions": [{"id": "2:7", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "s8", "set": {"regions": [{"id": "2:8", "min": [0, 0], "max": [120, 120]}]}},
    {"id": "status", "set": {"content": "Your turn: click a square"}}
  ]
}
```

## Waiting

Wait only after a `scene_show` or `scene_update` that succeeded (opening, a move,
the end of a game, New game); never wait on a closed board. Call
`topic_recv(timeout_seconds=15)`, up to four in a row, and end your turn after
the fourth `none`. The calls are short because text the user types reaches you
only between calls. An event you ignore does not use up a call. Before ending
your turn, check the board with `scene_inspect(scene_id="three-in-a-row")`.

When you get a "Lux: input is waiting" notice, or the user types something,
call `topic_recv()` without `timeout_seconds`, which never waits, until it
answers `none`. If the user typed something, answer it straight away: check the
board with `scene_inspect`. If they closed it, say the game is over. If it is
still up and they gave a move, play it, even when no event carries it; if that
square is taken, say so.

## Closed board or ended session

- After an error that the session ended, your subscription and queued clicks are
  gone: `topic_subscribe` to the same topic and check `scene_inspect`. Board still
  up: ask the user to click again, then [wait](#waiting). On `not_found`, Lux
  lost the board: say so, `topic_subscribe` to a new topic, `scene_show` it with
  that topic and the current marks, score and game number (regions on empty
  squares only), then [wait](#waiting).
- With no session error, the user closed the board when `scene_inspect` answers
  `not_found` or `scene_update` fails with
  `error: scene not updated — scene 'three-in-a-row' is not shown`. Then tell the
  user in one line that the game is over, call
  `topic_unsubscribe(topic="three.<random>")` and end your turn; never wait on a
  closed board, and never show it again unless the user asks.
- When the user says they are done, `topic_unsubscribe(topic="three.<random>")`.
