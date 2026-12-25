"""The terminal menu callback ids: one spelling for the daemon and the Display."""

from __future__ import annotations

import pytest

from punt_lux.wire.stream.launcher_callback import LauncherCallback


@pytest.mark.parametrize(
    ("launcher", "callback_id"), [("", "terminal"), ("htop", "launcher:htop")]
)
def test_the_spellings_are_fixed(launcher: str, callback_id: str) -> None:
    assert LauncherCallback(launcher).callback_id == callback_id
    assert LauncherCallback.parse(callback_id) == LauncherCallback(launcher)


def test_a_launcher_named_like_the_shell_keeps_its_own_id() -> None:
    callback_id = LauncherCallback("terminal").callback_id

    assert LauncherCallback.parse(callback_id).launcher == "terminal"


@pytest.mark.parametrize("callback_id", ["terminal-problems", "htop", ""])
def test_another_entrys_id_is_not_owned(callback_id: str) -> None:
    assert not LauncherCallback.owns(callback_id)
    with pytest.raises(ValueError, match="not a terminal callback id"):
        LauncherCallback.parse(callback_id)
