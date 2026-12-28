# /// script
# requires-python = ">=3.13"
# dependencies = ["textual==8.2.8"]
# ///
"""A standalone terminal comparison. Run with uv run --script terminal_game.py."""

from __future__ import annotations

from math import hypot
from typing import TYPE_CHECKING, ClassVar

from game import Match
from textual import events, on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Static

if TYPE_CHECKING:
    from textual.binding import BindingType


def glyph(mark: str, rows: int) -> str:
    """Draw each pair of pixel rows with a single row of terminal half blocks."""
    if mark == "-":
        return " "
    if rows < 3:
        return mark
    if rows == 3:
        return "▀▄ ▄▀\n█\n▄▀ ▀▄" if mark == "X" else "▄▀▀▀▄\n█   █\n▀▄▄▄▀"
    radius = rows - 0.3

    def pixel(x: int, y: int) -> bool:
        dx, dy = abs(x - rows + 1), abs(y - rows + 0.5)
        if mark == "X":
            return abs(dx - dy * (rows - 1) / (rows - 0.5)) <= 0.95
        return radius - max(1.3, rows * 0.36) <= hypot(dx, dy) <= radius

    return "\n".join(
        "".join(
            " ▀▄█"[int(pixel(x, y)) + 2 * int(pixel(x, y + 1))]
            for x in range(rows * 2 - 1)
        )
        for y in range(0, rows * 2, 2)
    )


class Crosses(App[None]):
    """Use a keyboard or click any free square. No Lux installation required."""

    CSS_PATH = "game.tcss"
    BINDINGS: ClassVar[list[BindingType]] = [
        ("q", "quit", "Quit"),
        ("n", "new_game", "New game"),
        ("d", "difficulty", "Difficulty"),
    ]
    game: Match
    cursor_cell = 0
    mark_rows = 3

    def compose(self) -> ComposeResult:
        self.game = Match()
        with Vertical(id="panel"):
            yield Static(id="score")
            for row in range(3):
                with Horizontal(classes="row"):
                    for column in range(3):
                        yield Static(id=f"cell-{3 * row + column}", classes="cell")
                        if column != 2:
                            yield Static(classes="divider")
                if row != 2:
                    yield Static(classes="rule")
            yield Static(id="turn")
            with Horizontal(id="controls"):
                yield Static("N · New game", id="again", classes="action")
                yield Static(id="difficulty", classes="action")
                yield Static("Q · Quit", id="quit", classes="action")

    def on_mount(self) -> None:
        self._layout(self.size.width, self.size.height)
        self._paint()

    def on_resize(self, event: events.Resize) -> None:
        if self.query("#panel"):
            self._layout(event.size.width, event.size.height)
            self._paint()

    def _layout(self, width: int, height: int) -> None:
        rows = max(1, min(9, (height - 8) // 3, (width - 5) // 6))
        self.mark_rows = 5 if rows >= 7 else 3 if rows >= 3 else 1
        columns = 2 * rows + 1
        self.query_one("#panel").styles.width = max(36, columns * 3 + 2)
        for row in self.query(".row"):
            row.styles.height = rows
        for cell in self.query(".cell"):
            cell.styles.width = columns
        for bar in self.query(".divider").results(Static):
            bar.update("\n".join("┃" for _ in range(rows)))
        for bar in self.query(".rule").results(Static):
            bar.update("╋".join(["━" * columns] * 3))
        self.query_one("#turn").styles.height = 3 if height >= 23 else 2

    def _paint(self) -> None:
        score = self.game.score
        pos = self.game.position
        self.query_one("#score", Static).update(
            f"X  YOU     {score['X']}  :  {score['O']}     CPU  O"
        )
        for i, mark in enumerate(pos.cells):
            cell = self.query_one(f"#cell-{i}", Static)
            cell.set_class(mark == "X", "cross")
            cell.set_class(mark == "O", "ring")
            cell.set_class(pos.line is not None and i in pos.line, "won")
            cell.set_class(i in pos.moves, "open")
            cell.set_class(i == self.cursor_cell and not pos.result, "cursor")
            cell.update(glyph(mark, self.mark_rows))
        status = {
            "": "Your turn",
            "X": "You win!",
            "O": "Computer wins",
            "draw": "Draw",
        }[pos.result]
        self.query_one("#turn", Static).update(status)
        self.query_one("#difficulty", Static).update(
            "D · " + ("Hard" if self.game.hard else "Easy")
        )

    def action_new_game(self) -> None:
        self.game.reset()
        self.cursor_cell = 0
        self._paint()

    def action_difficulty(self) -> None:
        self.game.toggle()
        self._paint()

    def _choose(self, cell: int) -> None:
        if cell not in self.game.position.moves:
            return
        self.game.move(cell, self.game.revision)
        moves = self.game.position.moves
        self.cursor_cell = min(moves, key=lambda i: (i - cell) % 9, default=cell)
        self._paint()

    @on(events.Click, ".cell")
    def pick(self, event: events.Click) -> None:
        if event.widget and event.widget.id:
            self._choose(int(event.widget.id.split("-")[1]))

    @on(events.Click, "#again")
    def restart(self) -> None:
        self.action_new_game()

    @on(events.Click, "#difficulty")
    def switch(self) -> None:
        self.action_difficulty()

    @on(events.Click, "#quit")
    def leave(self) -> None:
        self.exit()

    def on_key(self, event: events.Key) -> None:
        key = event.key
        if key in ("enter", "space"):
            self._choose(self.cursor_cell)
        elif len(key) == 1 and key in "123456789":
            self._choose(int(key) - 1)
        elif key in ("left", "right", "up", "down"):
            row, col = divmod(self.cursor_cell, 3)
            self.cursor_cell = ((row + (key == "down") - (key == "up")) % 3) * 3 + (
                col + (key == "right") - (key == "left")
            ) % 3
            self._paint()


if __name__ == "__main__":
    Crosses().run()
