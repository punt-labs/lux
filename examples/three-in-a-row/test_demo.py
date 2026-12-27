"""A stale demo state must not direct a game to another Hub."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch

from demo import require_endpoint, require_removed, require_window, run_game


class DemoSafety(TestCase):
    def test_window_must_belong_to_the_demo_display(self) -> None:
        with TemporaryDirectory() as tmp, patch("demo.StackDriver") as driver:
            state = MagicMock()
            state.root = Path(tmp) / "lux-demo-test"
            state.display = ":2"
            state.processes["xvfb"].pid = 42
            driver.return_value.window.return_value = ("1", "Lux")
            require_window(state)
            driver.return_value.window.assert_called_once_with()
            lock = Path(tmp) / ".X2-lock"
            lock.write_text("  999\n")
            with self.assertRaises(RuntimeError):
                require_window(state)
            lock.write_text("  42\n")
            driver.return_value.window.return_value = ("1", "Other")
            with self.assertRaises(RuntimeError):
                require_window(state)

    def test_reject_another_live_port_or_process(self) -> None:
        with TemporaryDirectory() as tmp:
            state = MagicMock()
            state.home = Path(tmp)
            state.hub_port = 44123
            state.processes["hub"].pid = 171
            directory = state.home / ".punt-labs/lux"
            directory.mkdir(parents=True)
            (directory / "hub.pid").write_text("171")
            (directory / "hub.port").write_text("44123")
            require_endpoint(state)
            for file, value in [("hub.port", "8430"), ("hub.pid", "999")]:
                path = directory / file
                original = path.read_text()
                path.write_text(value)
                with self.assertRaises(RuntimeError):
                    require_endpoint(state)
                path.write_text(original)

    def test_close_confirmation_requires_scene_absence(self) -> None:
        driver = MagicMock()
        driver.scenes.return_value = '{"scenes":[{"local_id":"crosses-demo"}]}'
        with self.assertRaises(TimeoutError):
            require_removed(driver, "crosses-demo", timeout=0)
        driver.scenes.return_value = '{"scenes":[]}'
        require_removed(driver, "crosses-demo", timeout=0)


class FailedExercise(IsolatedAsyncioTestCase):
    async def test_failed_exercise_cancels_game_and_clears_owned_scene(self) -> None:
        running = Event()

        def fail(_driver: object, _output: Path) -> None:
            self.assertTrue(running.wait(3))
            raise RuntimeError("failed click")

        with (
            patch("demo.StackDriver") as driver,
            patch("demo.exercise", side_effect=fail),
            patch("native_game.LuxClient") as facade,
        ):
            connect = facade.for_identity
            driver.return_value.scenes.return_value = '{"scenes":[]}'
            client = connect.return_value
            client.listener.return_value.listen = AsyncMock(side_effect=running.set)
            client.scene.clear = AsyncMock()
            with self.assertRaises(ExceptionGroup) as caught:
                await run_game(MagicMock())
            self.assertIn("failed click", str(caught.exception.exceptions[0]))
            client.scene.clear.assert_awaited_once_with(connect.call_args.args[0].name)
