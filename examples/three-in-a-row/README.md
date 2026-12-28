# Three in a Row

Two interfaces use the same rules and local opponent. Neither starts a model
turn or needs an API key. You play X and move first. Hard uses minimax. Easy
wins when it can but does not always block you. Switch difficulty at any time;
the label names the current level. **New game** clears the board and keeps
your scores until you quit.

## Native Lux

Use a running Hub and Display with support for canvas selections (protocol
0.13). From the repository root:

```sh
lux status
lux ping
uv run --extra display python examples/three-in-a-row/native_game.py
```

Click anywhere in an empty square. The drawing uses the Display palette and
opens in a floating frame. You can tile it yourself. Close the frame to quit.
The board sends a region name with a revision so a delayed click cannot make
a move in a new round.

## Textual

Run from the repository root in a terminal, including a Lux terminal. This
version works without Lux installed. The script declares its own Textual
dependency; keep `game.py` and `game.tcss` beside it.

```sh
uv run --script examples/three-in-a-row/terminal_game.py
```

Click a square, use the arrows and Enter or Space, or press 1 through 9 in
reading order (1 is top left, 5 is center). Press **D** to change difficulty,
**N** for a new game and **Q** to quit. Try resizing from 80×24 down to 36×14
and back. The marks shrink from half-block drawings to single letters.

## Compare the two

Switch to Easy and choose the top three squares from left to right. Both
boards should show an X victory and a 1–0 score. The native view draws a
line through the winning marks. The terminal view highlights their cells.
Start a new game and check that the score stays put.

Run the example tests from the repository root:

```sh
make check-board
```
