"""Verify legal positions, strategy, and real Textual input."""

from __future__ import annotations

from unittest import IsolatedAsyncioTestCase, TestCase

from game import Match, Position
from terminal_game import Crosses


class Rules(TestCase):
    def test_every_legal_position_and_result(self) -> None:
        seen: set[str] = set()
        totals = {"X": 0, "O": 0, "draw": 0}

        def visit(position: Position) -> None:
            if position.cells in seen:
                return
            seen.add(position.cells)
            if position.result:
                totals[position.result] += 1
                self.assertFalse(position.moves)
                return
            for cell in position.moves:
                visit(position.play(cell))

        visit(Position())
        self.assertEqual(len(seen), 5478)
        self.assertEqual(totals, {"X": 626, "O": 316, "draw": 16})

    def test_only_a_win_has_a_three_square_line(self) -> None:
        self.assertIsNone(Position().line)
        self.assertIsNone(Position("XOXXOOOXX").line)
        self.assertEqual(Position("XXX-O---O").line, (0, 1, 2))

    def test_hard_never_loses(self) -> None:
        def visit(position: Position) -> None:
            self.assertNotEqual(position.result, "X")
            for move in position.moves:
                visit(position.play(move).reply(hard=True))

        visit(Position())

    def test_cpu_win_and_draw_are_each_scored_once(self) -> None:
        game = Match()
        for result, moves in [("O", (4, 0, 6)), ("draw", (4, 0, 5, 6, 7))]:
            for move in moves:
                game.move(move, game.revision)
            self.assertEqual(game.position.result, result)
            game.move(1, game.revision)
            self.assertEqual(game.score[result], 1)
            game.reset()
        self.assertEqual(game.score, {"X": 0, "O": 1, "draw": 1})

    def test_an_old_click_cannot_move_in_a_new_round(self) -> None:
        game = Match()
        token = game.revision
        game.move(4, token)
        self.assertEqual(game.position.cells[4], "X")
        game.reset()
        game.move(4, token)
        self.assertEqual(game.position.cells, "-" * 9)


class Terminal(IsolatedAsyncioTestCase):
    async def test_resize_keeps_controls_and_keyboard_cursor_visible(self) -> None:
        app = Crosses()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("5")
            for width, height in [(36, 14), (80, 23), (120, 40), (45, 18)]:
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                self.assertEqual(app.game.position.cells[4], "X")
                for control in ("#score", "#quit", "#again", "#cell-8"):
                    rect = app.query_one(control).region
                    self.assertGreaterEqual(min(rect.x, rect.y), 0)
                    self.assertLessEqual(rect.right, width)
                    self.assertLessEqual(rect.bottom, height)
                self.assertEqual(len(app.query(".cursor")), 1)
                self.assertEqual(app.mark_rows, {14: 1, 23: 3, 40: 5, 18: 3}[height])

    async def test_hover_and_keyboard_targets_are_distinguishable(self) -> None:
        app = Crosses()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.hover("#cell-8")
            await pilot.press("right")
            await pilot.pause()
            cursor = app.query_one(".cursor")
            hover = app.query_one("#cell-8")
            self.assertEqual(cursor.id, "cell-1")
            self.assertTrue(hover.mouse_hover)
            self.assertNotEqual(cursor.styles.background, hover.styles.background)
            await pilot.press("enter")
            self.assertEqual(app.game.position.cells[1], "X")

    async def test_occupied_square_does_not_move_keyboard_cursor(self) -> None:
        app = Crosses()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.press("5", "right")
            before = app.cursor_cell, app.game.position
            await pilot.press("5")
            self.assertEqual((app.cursor_cell, app.game.position), before)

    async def test_textual_round(self) -> None:
        for size in [(80, 24), (45, 18), (120, 40)]:
            with self.subTest(size=size):
                app = Crosses()
                async with app.run_test(size=size) as pilot:
                    await pilot.press("d")
                    self.assertFalse(app.game.hard)
                    self.assertTrue(await pilot.click("#cell-0"))
                    self.assertEqual(app.game.position.cells, "X---O----")
                    await pilot.press("2", "3")
                    self.assertEqual(app.game.position.result, "X")
                    self.assertEqual(
                        [cell.id for cell in app.query(".won")],
                        ["cell-0", "cell-1", "cell-2"],
                    )
                    self.assertEqual(app.game.score["X"], 1)
                    self.assertTrue(await pilot.click("#again"))
                    self.assertEqual(app.game.position.cells, "-" * 9)
                    self.assertEqual(app.game.score["X"], 1)
                    await pilot.press("right", "down", "enter")
                    self.assertEqual(app.game.position.cells[4], "X")
                    await pilot.press("q")
