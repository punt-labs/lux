"""Quit from the menu is a clean exit, never the recovery stop that SIGTERM marks."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from punt_lux.display.window_chrome import WindowChrome


def test_quit_asks_the_loop_to_stop_without_sending_sigterm() -> None:
    # SIGTERM marks a recovery stop that a supervisor restarts; an operator's Quit
    # must stay a successful exit.
    runner_params = MagicMock()
    runner_params.app_shall_exit = False
    with (
        patch(
            "punt_lux.display.window_chrome.hello_imgui.get_runner_params",
            return_value=runner_params,
        ),
        patch("punt_lux.display.window_chrome.threading.Thread"),
        patch("os.kill") as kill,
    ):
        WindowChrome().quit()

    assert runner_params.app_shall_exit is True
    kill.assert_not_called()
