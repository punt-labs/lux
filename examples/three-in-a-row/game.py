"""The rules and local opponent shared by the Lux and Textual examples."""

from __future__ import annotations

from functools import cache, cached_property
from typing import Self

_LINES = (
    (0, 1, 2),
    (3, 4, 5),
    (6, 7, 8),
    (0, 3, 6),
    (1, 4, 7),
    (2, 5, 8),
    (0, 4, 8),
    (2, 4, 6),
)
_ORDER = (4, 8, 0, 2, 6, 1, 3, 5, 7)


class Position:
    """An immutable board, indexed left to right from the top left."""

    _cells: str

    def __new__(cls, cells: str = "---------") -> Self:
        self = super().__new__(cls)
        self._cells = cells
        return self

    @property
    def cells(self) -> str:
        return self._cells

    @cached_property
    def line(self) -> tuple[int, int, int] | None:
        for a, b, c in _LINES:
            if self.cells[a] != "-" and self.cells[a] == self.cells[b] == self.cells[c]:
                return a, b, c
        return None

    @cached_property
    def result(self) -> str:
        if self.line:
            return self.cells[self.line[0]]
        return "" if "-" in self.cells else "draw"

    @property
    def moves(self) -> tuple[int, ...]:
        if self.result:
            return ()
        return tuple(i for i in _ORDER if self.cells[i] == "-")

    @property
    def turn(self) -> str:
        return "X" if self.cells.count("-") % 2 else "O"

    def play(self, cell: int) -> Position:
        if isinstance(cell, bool) or cell not in self.moves:
            raise ValueError("That square is not available.")
        return Position(self.cells[:cell] + self.turn + self.cells[cell + 1 :])

    @staticmethod
    @cache
    def _value(cells: str) -> int:
        board = Position(cells)
        if board.result:
            return {"X": -1, "O": 1, "draw": 0}[board.result] * (cells.count("-") + 1)
        best = max if board.turn == "O" else min
        return best(Position._value(board.play(cell).cells) for cell in board.moves)

    def reply(self, *, hard: bool) -> Position:
        if self.result or self.turn != "O":
            return self
        choices = [self.play(cell) for cell in self.moves]
        if hard:
            return max(choices, key=lambda board: self._value(board.cells))
        return next((board for board in choices if board.result == "O"), choices[0])


class Match:
    """A score survives a restart, but a queued move does not."""

    _hard: bool
    _position: Position
    _revision: int
    _score: dict[str, int]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._hard = True
        self._position = Position()
        self._score = {"X": 0, "O": 0, "draw": 0}
        self._revision = 0
        return self

    @property
    def hard(self) -> bool:
        return self._hard

    @property
    def position(self) -> Position:
        return self._position

    @property
    def score(self) -> dict[str, int]:
        return self._score.copy()

    @property
    def revision(self) -> int:
        return self._revision

    def toggle(self) -> None:
        self._hard = not self._hard
        self._revision += 1

    def reset(self) -> None:
        self._position = Position()
        self._revision += 1

    def move(self, cell: int, revision: int) -> None:
        if revision != self._revision or cell not in self._position.moves:
            return
        self._position = self._position.play(cell).reply(hard=self._hard)
        self._revision += 1
        if self._position.result:
            self._score[self._position.result] += 1
