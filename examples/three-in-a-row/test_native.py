"""Exercise the native game's scene and its revision-bound controls."""

import asyncio
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from native_board import Board
from native_game import play, show

from punt_lux.client.rest_transport import HubUnavailableError
from punt_lux.wire.operations import OpError, ThemeState


class Redraw(IsolatedAsyncioTestCase):
    async def test_transient_push_and_lost_frame_preserve_match(self) -> None:
        for code in ("timeout", "not_found"):
            board = Board("demo")
            board.game.move(4, 0)
            current = board.game.position
            closed = asyncio.Event()
            client = MagicMock()
            client.display.get_theme = AsyncMock(
                return_value=ThemeState(theme="dark", available=["dark"])
            )
            client.scene.show = AsyncMock(
                side_effect=[
                    OpError(code="timeout", reason="retry", retryable=True)
                    if code == "timeout"
                    else OpError(code="not_found", reason="frame vanished"),
                    object(),
                ]
            )
            with self.assertRaises(HubUnavailableError):
                await show(client, board, closed, opening=False)
            self.assertFalse(closed.is_set())
            await show(client, board, closed, opening=False)
            self.assertIs(board.game.position, current)
            self.assertEqual(client.scene.show.await_count, 2)

    async def test_missing_frame_requires_a_handshake_before_reshow(self) -> None:
        client = MagicMock()
        client.display.get_theme = AsyncMock(
            return_value=ThemeState(theme="dark", available=["dark"])
        )
        client.scene.show = AsyncMock(
            side_effect=[
                OpError(code="not_found", reason="frame ended while offline"),
                RuntimeError("reopened before checking owed ends"),
            ]
        )
        client.scene.clear = AsyncMock()
        connections = 0

        async def listen() -> None:
            nonlocal connections
            connections += 1
            if connections == 2:
                # The handshake delivers a queued owner end before on_connect.
                await ends.call_args.args[0](
                    client.scene.show.await_args.args[0].scene_id, None
                )
            client.listener.call_args.kwargs["on_connect"]()
            await asyncio.Event().wait()

        client.listener.return_value.listen = listen
        with (
            patch("native_game.LuxClient.for_identity", return_value=client),
            patch("native_game.EndServer") as ends,
        ):
            await asyncio.wait_for(play(), 3)
        self.assertEqual(connections, 2)
        self.assertEqual(client.scene.show.await_count, 1)

    async def test_close_during_retry_does_not_start_another_listener(self) -> None:
        client = MagicMock()
        client.display.get_theme = AsyncMock(
            return_value=ThemeState(theme="dark", available=["dark"])
        )
        client.scene.show = AsyncMock(
            return_value=OpError(code="not_found", reason="frame missing")
        )
        client.scene.clear = AsyncMock()

        async def listen() -> None:
            client.listener.call_args.kwargs["on_connect"]()
            await asyncio.Event().wait()

        async def close(_closed: asyncio.Event, _delay: float) -> None:
            await ends.call_args.args[0](
                client.scene.show.await_args.args[0].scene_id, None
            )

        start = AsyncMock(side_effect=listen)
        client.listener.return_value.listen = start
        with (
            patch("native_game.LuxClient.for_identity", return_value=client),
            patch("native_game.EndServer") as ends,
            patch("native_game.wait_to_retry", close),
        ):
            await asyncio.wait_for(play(), 3)
        start.assert_called_once()
        client.scene.clear.assert_awaited_once()

    async def test_permanent_theme_failure_is_reported(self) -> None:
        client = MagicMock()
        client.display.get_theme = AsyncMock(
            return_value=OpError(code="invalid_request", reason="bad request")
        )
        with self.assertRaisesRegex(RuntimeError, "bad request"):
            await show(client, Board("demo"), asyncio.Event(), opening=True)

    async def test_cancel_waits_for_pending_render_before_cleanup(self) -> None:
        client = MagicMock()
        client.display.get_theme = AsyncMock(
            return_value=ThemeState(theme="dark", available=["dark"])
        )
        started, release, completed = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def delayed(_scene: object) -> object:
            started.set()
            await release.wait()
            completed.set()
            return object()

        client.scene.show = delayed
        task = asyncio.create_task(
            show(client, Board("demo"), asyncio.Event(), opening=True)
        )
        await asyncio.wait_for(started.wait(), 2)
        task.cancel()
        await asyncio.sleep(0)
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(completed.is_set())


class NativeBoard(TestCase):
    def test_wrong_control_and_malformed_messages_leave_both_games_alone(self) -> None:
        board, peer = Board("demo"), Board("peer")
        click = {
            "scene_id": "demo",
            "element_id": "board",
            "kind": "value_changed",
            "value": "0:4",
        }
        for key, invalid in [
            ("scene_id", "peer"),
            ("element_id", "reset"),
            ("kind", "click"),
            ("value", "0:9"),
        ]:
            self.assertFalse(board.accept("demo.move", {**click, key: invalid}))
        for token in (False, "0", 0.0, None):
            self.assertFalse(board.accept("demo.easy", {"revision": token}))
        self.assertFalse(peer.accept("demo.move", click))
        self.assertFalse(peer.accept("peer.move", click))
        self.assertTrue(board.accept("demo.move", click))
        self.assertEqual(peer.game.revision, 0)
        self.assertEqual(peer.game.position.cells, "---------")
        self.assertTrue(peer.game.hard)
        self.assertEqual(board.game.revision, 1)

    def test_play_and_restart(self) -> None:
        board = Board("demo")
        first = board.render("dark", opening=True)
        self.assertTrue(
            first.frame and first.frame.flags and first.frame.flags.floating
        )
        regions = first.elements[0]["regions"]
        if not isinstance(regions, list):
            self.fail("Board did not expose selectable regions")
        self.assertEqual(len(regions), 9)
        self.assertEqual(first.elements[0]["width"], 372)
        self.assertIn("Level: Hard", first.model_dump_json())
        self.assertTrue(board.accept("demo.easy", {"revision": 0}))
        for revision, square in enumerate((0, 1, 2), start=1):
            canvas = board.render("dark").elements[0]
            self.assertEqual(
                canvas["handlers"],
                [
                    {
                        "event": "click",
                        "factory": "noop",
                        "wrap": [{"decorator": "publish", "topics": ["demo.move"]}],
                    }
                ],
            )
            targets = canvas["regions"]
            if not isinstance(targets, list):
                self.fail("No move targets")
            self.assertEqual(len(targets), len(board.game.position.moves))
            self.assertIn(
                {
                    "id": f"{revision}:{square}",
                    "min": [2 + 124 * square, 56],
                    "max": [122 + 124 * square, 176],
                },
                targets,
            )
            click = {
                "scene_id": "demo",
                "element_id": "board",
                "kind": "value_changed",
                "value": f"{revision}:{square}",
            }
            self.assertFalse(board.accept("other.move", click))
            self.assertTrue(board.accept("demo.move", click))
            self.assertFalse(board.accept("demo.move", click))
        victory = board.render("light")
        self.assertIn("Level: Easy", victory.model_dump_json())
        self.assertTrue(victory.frame and victory.frame.flags is None)
        for scene in (first, victory):
            self.assertEqual(scene.frame and scene.frame.lifetime, "owned")
            self.assertEqual(scene.frame and scene.frame.end_action, "owner")
        self.assertNotIn("regions", victory.elements[0])
        self.assertEqual(board.game.score["X"], 1)
        self.assertFalse(board.accept("demo.reset", {"revision": 0}))
        self.assertTrue(board.accept("demo.reset", {"revision": 4}))
        self.assertEqual(board.game.score["X"], 1)
        self.assertEqual(board.game.position.cells, "---------")
